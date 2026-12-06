#!/usr/bin/env python3
"""第7回: Lambda（simplechat-chat）を AWS CLI で呼び、結果とログの要約を表示する。

標準ライブラリだけで動く（boto3 は使わない）。AWS CLI v2 と、その認証が済んでいること。
呼び出しのたびに `aws lambda invoke --log-type Tail` を実行し、応答と、ログの最後の 4 KB から
トークン数・停止理由・実行時間などを取り出す。モデルは、ExecutedVersion ごとに 1 回だけ
`aws lambda get-function-configuration` で MODEL_ID を取り、ログの `Using model:` と照らす
（ログの先頭は 4 KB の外に出やすいので、ログだけには頼らない）。

使い方（Codespaces の simplechat/terraform で）:
    python3 ../../lectures/07/ask.py                                  # basic のセットを 1 回
    python3 ../../lectures/07/ask.py --set hello --repeat 30 --qualifier live
    python3 ../../lectures/07/ask.py --set history --show-answers
    python3 ../../lectures/07/ask.py --repeat 3 --extra "Lambda の料金は？"

終了コード: 0 = 測定が最後まで進んだ（Lambda のエラーがあっても 0）/ 2 = aws の失敗（認証の期限切れなど）。

表示する文字列は、すべて mask() を通す（アカウント ID・メールアドレス・API キー・JWT・公開 URL の ID を伏せる）。
標準入力に同じ置き換えをするのが mask.sh。どちらかを直したら、もう一方も直す。
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import statistics
import subprocess
import sys
import tempfile
import time
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

DEFAULT_FUNCTION = "simplechat-chat"
JST = timezone(timedelta(hours=9))  # zoneinfo には頼らない

HELLO_QUESTIONS = ["Hello"]
BASIC_QUESTIONS = [
    "Hello",
    "桃太郎の話を3行で教えて",
    "Terraform とは何ですか？",
    "AWS Lambda のコールドスタートとは何ですか？",
]
# STEP 5 の回答（「LLM」を法学の修士と取り違えた）から作った質問。basic の最後（--extra の前）に足す。
# STEP 5 で画面から送った文と同じとは限らない。その文は、実装のあとに画面から送って比べる。None なら足さない
STEP5_QUESTION: str | None = "LLM 講座について教えて"
HISTORY_FIRST = "Terraform とは何ですか？"
HISTORY_SECOND = "いまの説明を、もっと短くまとめてください。"

# ---------------------------------------------------------------------------
# 伏せ字
# ---------------------------------------------------------------------------

# 上から順に置き換える。mask.sh の sed と同じ規則・同じ順番にする。
# 12 桁の数字は、ほかの規則の邪魔をしないよう最後に回す（長い数字の一部も伏せる。安全側）
MASK_RULES = [
    (re.compile(r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+"), "<JWT>"),
    (re.compile(r"AIza[0-9A-Za-z_-]{20,}"), "<API_KEY>"),
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+"), "<EMAIL>"),
    (re.compile(r"[a-z0-9]{10}\.execute-api"), "<API_ID>.execute-api"),
    (re.compile(r"[a-z0-9]{12,16}\.cloudfront\.net"), "<CF_DOMAIN>.cloudfront.net"),
    (re.compile(r"[0-9]{12}"), "<ACCOUNT_ID>"),
]


def mask(text: str) -> str:
    """アカウント ID・メールアドレス・API キー・JWT・公開 URL の ID を、記号に置き換える。"""
    for pattern, replacement in MASK_RULES:
        text = pattern.sub(replacement, text)
    return text


def emit(text: str = "") -> None:
    """標準出力に出す（必ず mask を通す）。"""
    print(mask(text), flush=True)


def warn(text: str) -> None:
    """標準エラーに出す（必ず mask を通す）。"""
    print(mask(text), file=sys.stderr, flush=True)


def one_line(text: str, limit: int) -> str:
    """伏せ字にしてから、改行を ⏎ に置き換え、limit 字までにする（切ったら … を付ける）。

    先に mask するのは、切った断片（途中までのアカウント ID など）が伏せ字をすり抜けないようにするため。
    """
    flat = mask(text).replace("\r\n", "⏎").replace("\n", "⏎").replace("\r", "⏎")
    return flat if len(flat) <= limit else flat[:limit] + "…"


# ---------------------------------------------------------------------------
# 解析（純粋な関数）
# ---------------------------------------------------------------------------

# REPORT の行の項目。Duration は、Billed Duration・Init Duration と取り違えないようにする
REPORT_FIELDS = {
    "duration_ms": (r"(?<!Billed )(?<!Init )Duration:\s*(\d+(?:\.\d+)?)\s*ms", float),
    "billed_ms": (r"Billed Duration:\s*(\d+(?:\.\d+)?)\s*ms", float),
    "mem_size_mb": (r"Memory Size:\s*(\d+)\s*MB", int),
    "max_mem_mb": (r"Max Memory Used:\s*(\d+)\s*MB", int),
    "init_ms": (r"Init Duration:\s*(\d+(?:\.\d+)?)\s*ms", float),
}


def last_int(text: str, *keys: str) -> int | None:
    """`"キー": 数` を文字列全体から探し、最後に見つかった数を返す（行頭に頼らない）。"""
    names = "|".join(re.escape(key) for key in keys)
    found = re.findall(rf'"(?:{names})":\s*(\d+)', text)
    return int(found[-1]) if found else None


def last_str(text: str, *keys: str) -> str | None:
    """`"キー": "文字列"` を文字列全体から探し、最後に見つかった文字列を返す。"""
    names = "|".join(re.escape(key) for key in keys)
    found = re.findall(rf'"(?:{names})":\s*"([^"]*)"', text)
    return found[-1] if found else None


def parse_report(text: str) -> dict:
    """REPORT の行（最後の 1 行）から、実行時間とメモリを取り出す。Init Duration がなければ None。"""
    lines = re.findall(r"REPORT RequestId:[^\n]*", text)
    line = lines[-1] if lines else ""
    values = {}
    for key, (pattern, kind) in REPORT_FIELDS.items():
        found = re.search(pattern, line)
        values[key] = kind(found.group(1)) if found else None
    return values


def find_error_lines(text: str) -> list[str]:
    """エラーを表す行を集める（Error: で始まる行、タイムアウト、Gemini API のエラー、[ERROR]）。"""
    errors = []
    for line in text.split("\n"):
        stripped = line.strip()
        if (stripped.startswith("Error:") or "Task timed out" in stripped
                or "Gemini API error" in stripped or "[ERROR]" in stripped):
            errors.append(stripped)
    return errors


def parse_log_tail(text: str) -> dict:
    """LogResult を復号した文字列から、モデル・トークン数・停止理由・実行時間・エラーの行を取り出す。

    LogResult は最後の 4 KB だけなので、`Bedrock response:` の行の頭や `Using model:` の行が
    切れていることがある。トークン数と停止理由は、行頭に頼らず文字列全体から探す。取れなければ None。
    """
    if isinstance(text, bytes):  # 復号する前のバイト列でも受け取る
        text = text.decode("utf-8", errors="replace")
    model = re.search(r"Using model:[ \t]*(\S+)", text)
    info = {
        "model": model.group(1) if model else None,
        "shared_switch": "Switching to the shared Bedrock role" in text,
        "input_tokens": last_int(text, "inputTokens", "promptTokenCount"),
        "output_tokens": last_int(text, "outputTokens", "candidatesTokenCount"),
        "thoughts_tokens": last_int(text, "thoughtsTokenCount"),
        "stop": last_str(text, "stopReason", "finishReason"),
        "errors": find_error_lines(text),
    }
    info.update(parse_report(text))
    return info


def to_int(value) -> int | None:
    """数または数字の文字列を int にする。ほかは None。"""
    if isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def read_body(body, result: dict) -> None:
    """Lambda の出力の body（JSON の文字列のはず）を読み、result に書き込む。"""
    if isinstance(body, str):
        try:
            body = json.loads(body)
        except json.JSONDecodeError:
            result["error"] = f"body が JSON ではありません: {body}"
            return
    if not isinstance(body, dict):
        result["error"] = "body がありません" if body is None else "body が想定外の形です"
        return
    success, response, error = body.get("success"), body.get("response"), body.get("error")
    result["success"] = success if isinstance(success, bool) else None
    result["response"] = response if isinstance(response, str) else None
    result["error"] = None if error is None else str(error)


def parse_payload(raw: bytes) -> dict:
    """Lambda の出力（invoke の出力ファイルの中身）を読む。形が崩れていても止まらない。

    返す dict は status_code・success・response・error。未処理の例外やタイムアウトで
    `{"errorMessage": …, "errorType": …}` の形になったときは、success=False、error に
    「errorType: errorMessage」を入れる。
    """
    result = {"status_code": None, "success": None, "response": None, "error": None}
    if isinstance(raw, str):  # 文字列でも受け取る
        raw = raw.encode("utf-8")
    text = raw.decode("utf-8", errors="replace").strip()
    if not text:
        result["error"] = "出力が空です"
        return result
    try:
        outer = json.loads(text)
    except json.JSONDecodeError:
        result["error"] = f"出力が JSON ではありません: {text}"
        return result
    if not isinstance(outer, dict):
        result["error"] = f"出力が想定外の形です: {text}"
        return result
    if "errorMessage" in outer:
        kind, message = outer.get("errorType"), str(outer["errorMessage"])
        result["success"] = False
        result["error"] = f"{kind}: {message}" if kind else message
        return result
    result["status_code"] = to_int(outer.get("statusCode"))
    read_body(outer.get("body"), result)
    return result


def decode_log_result(log_result) -> str:
    """LogResult（base64）を文字列に戻す。

    ログの最後の 4 KB はバイト単位で切られるので、日本語の字の途中から始まることがある。
    そのため errors="replace" で復号する。
    """
    if not isinstance(log_result, str) or not log_result:
        return ""
    try:
        data = base64.b64decode(log_result)
    except ValueError:
        return ""
    return data.decode("utf-8", errors="replace")


# ---------------------------------------------------------------------------
# AWS CLI の呼び出し
# ---------------------------------------------------------------------------


class AwsError(Exception):
    """aws コマンドが実行できない、または 0 以外で終わった。"""

    def __init__(self, summary: str, detail: str = "", hint: str = ""):
        super().__init__(summary)
        self.summary = summary
        self.detail = detail
        self.hint = hint

    def report(self) -> str:
        """画面に出す文。aws の出力（stderr）は字下げして、長いときは先頭だけにする。"""
        lines = [self.summary]
        if self.hint:
            lines.append(self.hint)
        if self.detail:
            shown = self.detail.splitlines()
            lines.append("aws の出力:")
            lines += [f"  {one_line(line, 300)}" for line in shown[:15]]
            if len(shown) > 15:
                lines.append("  …")
        return "\n".join(lines)


def run_aws(command: list[str]):
    """aws コマンドを実行する（ページャーは使わない）。失敗したら AwsError。"""
    env = dict(os.environ, AWS_PAGER="")
    try:
        proc = subprocess.run(command, capture_output=True, encoding="utf-8", errors="replace", env=env)
    except FileNotFoundError:
        raise AwsError("aws コマンドが見つかりません。AWS CLI v2 を入れてから、もう一度実行してください。") from None
    if proc.returncode != 0:
        raise AwsError(
            f"{' '.join(command[:3])} が失敗しました（終了コード {proc.returncode}）。",
            (proc.stderr or "").strip(),
            "認証の期限切れ（SSO など）かもしれません。認証をやり直してから、もう一度実行してください。",
        )
    return proc


def parse_invoke_stdout(stdout: str) -> dict:
    """aws lambda invoke の標準出力（JSON）を読む。"""
    try:
        meta = json.loads(stdout)
    except (TypeError, json.JSONDecodeError):
        meta = None
    if not isinstance(meta, dict):
        raise AwsError("aws lambda invoke の出力が JSON ではありません。", (stdout or "").strip())
    return meta


def invoke_lambda(function: str, qualifier: str | None, payload: str) -> dict:
    """aws lambda invoke を 1 回実行して、結果を dict で返す（応答は一時ファイルに書かせる）。"""
    target = f"{function}:{qualifier}" if qualifier else function
    with tempfile.TemporaryDirectory() as tmp:
        out_path = Path(tmp) / "response.json"
        command = [
            "aws", "lambda", "invoke", "--function-name", target,
            "--cli-binary-format", "raw-in-base64-out", "--payload", payload,
            "--log-type", "Tail", "--output", "json", str(out_path),
        ]
        meta = parse_invoke_stdout(run_aws(command).stdout)
        try:
            raw = out_path.read_bytes()
        except OSError:
            raw = b""
    return {
        "status": to_int(meta.get("StatusCode")),
        "version": str(meta.get("ExecutedVersion") or "-"),
        "function_error": meta.get("FunctionError") or None,
        "log": decode_log_result(meta.get("LogResult")),
        "payload": raw,
    }


def get_model_id(function: str, version: str) -> str | None:
    """そのバージョンの環境変数 MODEL_ID を、Lambda の設定から取る（なければ None）。失敗は AwsError。"""
    command = [
        "aws", "lambda", "get-function-configuration", "--function-name", function,
        "--qualifier", version, "--query", "Environment.Variables.MODEL_ID", "--output", "text",
    ]
    value = (run_aws(command).stdout or "").strip()
    return None if value in ("", "None") else value


def build_payload(question: str, history: list[dict]) -> str:
    """Lambda に渡す event（API Gateway と同じ形）を JSON の文字列にする。"""
    body = json.dumps({"message": question, "conversationHistory": history})
    return json.dumps({"body": body})


# ---------------------------------------------------------------------------
# 1 回の結果
# ---------------------------------------------------------------------------


@dataclass
class Record:
    """1 回の呼び出しの結果。"""

    number: int
    question: str
    version: str                # ExecutedVersion（実際に動いたバージョン）
    invoke_status: int | None   # aws lambda invoke の StatusCode
    function_error: str | None  # FunctionError（"Unhandled" など）
    payload: dict               # parse_payload の結果
    log: dict                   # parse_log_tail の結果
    elapsed: float              # クライアント側の経過秒
    model_config: str | None    # Lambda の設定の MODEL_ID（取れなければ None）

    @property
    def answer(self) -> str | None:
        return self.payload["response"]

    @property
    def status_text(self) -> str:
        """FunctionError があればそれ、なければ statusCode。"""
        if self.function_error:
            return str(self.function_error)
        if self.payload["status_code"] is not None:
            return str(self.payload["status_code"])
        return "?" if self.invoke_status is None else f"invoke={self.invoke_status}"

    @property
    def is_error(self) -> bool:
        """FunctionError がある、statusCode が 200 以外、ログにエラーの行がある、のどれか。"""
        return (bool(self.function_error) or self.payload["status_code"] != 200
                or bool(self.log["errors"]))

    @property
    def model_text(self) -> str:
        """設定の MODEL_ID を使う。ログの Using model: と食い違えば ! を付ける。どちらもなければ ?。"""
        logged = self.log["model"]
        if self.model_config and logged and self.model_config != logged:
            return f"{self.model_config}!（ログは {logged}）"
        return self.model_config or logged or "?"


class Runner:
    """質問を 1 つずつ Lambda に送り、結果を Record にためて、1 件ごとに表示する。"""

    def __init__(self, function: str, qualifier: str | None, sleep: float):
        self.function = function
        self.qualifier = qualifier
        self.sleep = sleep
        self.records: list[Record] = []
        self.models: dict[str, str | None] = {}  # ExecutedVersion → 設定の MODEL_ID

    def model_of(self, version: str) -> str | None:
        """バージョンごとに 1 回だけ設定から MODEL_ID を取る。失敗しても止めない。"""
        if version not in self.models:
            self.models[version] = None
            if version != "-":
                try:
                    self.models[version] = get_model_id(self.function, version)
                except AwsError as error:
                    detail = one_line(" ".join(error.detail.split()), 200)
                    warn(f"注: v={version} のモデルを設定から取れませんでした。ログの値を使います。{detail}")
        return self.models[version]

    def ask(self, question: str, history: list[dict] | None = None) -> Record:
        """質問を 1 回送り、結果を表示して返す。"""
        if self.records and self.sleep > 0:
            time.sleep(self.sleep)
        started = time.perf_counter()
        outcome = invoke_lambda(self.function, self.qualifier, build_payload(question, history or []))
        elapsed = time.perf_counter() - started
        record = Record(
            number=len(self.records) + 1, question=question, version=outcome["version"],
            invoke_status=outcome["status"], function_error=outcome["function_error"],
            payload=parse_payload(outcome["payload"]), log=parse_log_tail(outcome["log"]),
            elapsed=elapsed, model_config=self.model_of(outcome["version"]),
        )
        self.records.append(record)
        emit("\n".join(record_lines(record)))
        return record


def build_questions(question_set: str, extras: list[str]) -> list[str]:
    """セットの質問の一覧（history は 1 回目と 2 回目の質問）。"""
    if question_set == "hello":
        return list(HELLO_QUESTIONS)
    if question_set == "basic":
        questions = list(BASIC_QUESTIONS)
        if STEP5_QUESTION is not None:
            questions.append(STEP5_QUESTION)
        return questions + list(extras)
    return [HISTORY_FIRST, HISTORY_SECOND]


def run_history(runner: Runner) -> None:
    """履歴なしで質問し、その回答を履歴にして、続きを質問する（1 回目が失敗したら続きは送らない）。"""
    first = runner.ask(HISTORY_FIRST)
    if not first.answer:
        emit("  （1 回目の回答がないので、続きの質問は送りません）")
        return
    history = [
        {"role": "user", "content": HISTORY_FIRST},
        {"role": "assistant", "content": first.answer},
    ]
    runner.ask(HISTORY_SECOND, history)


def run_set(runner: Runner, question_set: str, questions: list[str], repeat: int) -> None:
    """セットを repeat 回くり返して送る。"""
    for _ in range(repeat):
        if question_set == "history":
            run_history(runner)
        else:
            for question in questions:
                runner.ask(question)


# ---------------------------------------------------------------------------
# 表示
# ---------------------------------------------------------------------------


def fmt_num(value) -> str:
    """数を短く表す（整数ならそのまま、そうでなければ小数 1 桁）。None は「-」。"""
    if value is None:
        return "-"
    return str(int(value)) if float(value).is_integer() else f"{value:.1f}"


def fmt_ms(value) -> str:
    return "-" if value is None else f"{value:.1f}ms"


def fmt_mb(value) -> str:
    return "-" if value is None else f"{value}MB"


def header_lines(args: argparse.Namespace, questions: list[str], started: datetime) -> list[str]:
    """見出し（開始時刻・関数名と qualifier・セット・回数）。"""
    target = args.function + (f":{args.qualifier}" if args.qualifier else "")
    return [
        f"開始: {started:%Y-%m-%d %H:%M:%S} JST",
        f"関数: {target}",
        f"セット: {args.question_set}（質問 {len(questions)} 件）× {args.repeat} 回",
        "列: 番号 | 質問の先頭 | ExecutedVersion | 状態 | モデル | トークン | stop | Duration | Init"
        " | 最大メモリ | 共有ロール | 経過 | 回答の先頭",
    ]


def call_line(rec: Record) -> str:
    """呼び出しごとの 1 行。"""
    log = rec.log
    tokens = f"in={fmt_num(log['input_tokens'])} out={fmt_num(log['output_tokens'])}"
    if log["thoughts_tokens"] is not None:
        tokens += f" think={log['thoughts_tokens']}"
    parts = [
        f"#{rec.number:02d}",
        one_line(rec.question, 12),
        f"v={rec.version}",
        rec.status_text,
        rec.model_text,
        tokens,
        f"stop={log['stop'] or '-'}",
        f"dur={fmt_ms(log['duration_ms'])}",
        f"init={fmt_ms(log['init_ms'])}",
        f"mem={fmt_mb(log['max_mem_mb'])}",
        f"共有={'あり' if log['shared_switch'] else 'なし'}",
        f"{rec.elapsed:.2f}s",
        one_line(rec.answer, 40) if rec.answer else "-",
    ]
    return " | ".join(parts)


def error_lines(rec: Record) -> list[str]:
    """ログのエラーの行と、応答のエラーを、字下げして並べる（同じ内容は重ねて出さない）。"""
    shown = [one_line(line, 300) for line in rec.log["errors"]]
    lines = [f"    ! {text}" for text in shown]
    error = rec.payload["error"]
    if error and not any(one_line(error, 300) in text for text in shown):
        lines.append(f"    ! 応答のエラー: {one_line(error, 300)}")
    return lines


def record_lines(rec: Record) -> list[str]:
    return [call_line(rec)] + error_lines(rec)


def group_by(records: list[Record], key, order=None) -> list[tuple]:
    """key の値ごとに行を分ける（order がなければ、初めて出た順）。"""
    groups: dict = {}
    for rec in records:
        groups.setdefault(key(rec), []).append(rec)
    keys = sorted(groups, key=order) if order else list(groups)
    return [(name, groups[name]) for name in keys]


def version_order(version: str):
    """数字のバージョンを小さい順に、そのあとに $LATEST などを並べる。"""
    return (0, int(version), version) if version.isdigit() else (1, 0, version)


def numbers(rows: list[Record], key: str) -> list:
    """各行のログの値（None を除く）。"""
    return [rec.log[key] for rec in rows if rec.log[key] is not None]


def median_of(values: list):
    return statistics.median(values) if values else None


def duration_stats(rows: list[Record]) -> tuple:
    """(コールドスタートの行を除いた Duration の中央値, Duration の最大)。なければ None。"""
    warm = [rec.log["duration_ms"] for rec in rows
            if rec.log["init_ms"] is None and rec.log["duration_ms"] is not None]
    return median_of(warm), max(numbers(rows, "duration_ms"), default=None)


def stop_breakdown(rows: list[Record]) -> str:
    """stop の内訳（多い順）。取れなかった行は「-」。"""
    counts = Counter(rec.log["stop"] or "-" for rec in rows)
    ordered = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    return " ".join(f"{name}={count}" for name, count in ordered)


def version_summary(version: str, rows: list[Record]) -> list[str]:
    """ExecutedVersion ごとのまとめ。"""
    warm_median, longest = duration_stats(rows)
    cold = sum(rec.log["init_ms"] is not None for rec in rows)
    median_in = fmt_num(median_of(numbers(rows, "input_tokens")))
    median_out = fmt_num(median_of(numbers(rows, "output_tokens")))
    return [
        f"v={version}",
        f"  件数 {len(rows)} / エラー {sum(rec.is_error for rec in rows)} / コールドスタート {cold}",
        f"  Duration 中央値 {fmt_ms(warm_median)}（コールドスタートを除く） / 最大 {fmt_ms(longest)}",
        f"  トークン 中央値 入力 {median_in} / 出力 {median_out}",
        f"  stop: {stop_breakdown(rows)}",
        f"  モデル: {', '.join(sorted({rec.model_text for rec in rows}))}",
    ]


def question_summary(question: str, rows: list[Record]) -> str:
    """質問ごとのまとめ（1 行）。"""
    median_out = fmt_num(median_of(numbers(rows, "output_tokens")))
    median_chars = fmt_num(median_of([len(rec.answer) for rec in rows if rec.answer]))
    return " | ".join([
        one_line(question, 30),
        f"件数 {len(rows)}",
        f"出力トークン 中央値 {median_out}",
        f"stop: {stop_breakdown(rows)}",
        f"回答の文字数 中央値 {median_chars}",
    ])


def summary_lines(records: list[Record]) -> list[str]:
    lines = ["", "== まとめ（ExecutedVersion ごと） =="]
    for version, rows in group_by(records, lambda rec: rec.version, version_order):
        lines += version_summary(version, rows)
    lines += ["", "== まとめ（質問ごと） =="]
    for question, rows in group_by(records, lambda rec: rec.question):
        lines.append(question_summary(question, rows))
    return lines


def answer_lines(records: list[Record]) -> list[str]:
    """質問ごとに、回答の全文を並べる。"""
    lines = ["", "== 回答の全文 =="]
    for question, rows in group_by(records, lambda rec: rec.question):
        lines.append(f"--- {question}")
        for rec in rows:
            lines.append(f"[#{rec.number:02d}] {rec.answer if rec.answer is not None else '（回答なし）'}")
    return lines


# ---------------------------------------------------------------------------
# 入り口
# ---------------------------------------------------------------------------


def positive_int(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("1 以上の整数にしてください")
    return value


def non_negative_float(text: str) -> float:
    value = float(text)
    if value < 0:
        raise argparse.ArgumentTypeError("0 以上の数にしてください")
    return value


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Lambda を AWS CLI で呼び、結果とログの要約を表示する（第7回）")
    parser.add_argument("--function", default=os.environ.get("FN") or DEFAULT_FUNCTION,
                        help=f"関数名（既定: 環境変数 FN、なければ {DEFAULT_FUNCTION}）")
    parser.add_argument("--qualifier", default=None,
                        help="エイリアス名またはバージョン番号（例: live, 1, 2）。省略すると $LATEST")
    parser.add_argument("--set", dest="question_set", choices=["hello", "basic", "history"], default="basic",
                        help="質問のセット（既定: basic）")
    parser.add_argument("--repeat", type=positive_int, default=1, help="セットをくり返す回数（既定: 1）")
    parser.add_argument("--sleep", type=non_negative_float, default=0.0, help="呼び出しの間に待つ秒数（既定: 0）")
    parser.add_argument("--show-answers", action="store_true", help="最後に回答の全文を出す")
    parser.add_argument("--extra", action="append", metavar="質問",
                        help="basic の最後に足す質問（くり返し指定できる）")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    extras = args.extra or []
    if extras and args.question_set != "basic":
        warn("注: --extra は --set basic のときだけ使います（今回は使いません）。")
    questions = build_questions(args.question_set, extras)
    emit("\n".join(header_lines(args, questions, datetime.now(JST))))
    runner = Runner(args.function, args.qualifier, args.sleep)
    try:
        run_set(runner, args.question_set, questions, args.repeat)
    except AwsError as error:
        warn(error.report())
        return 2
    emit("\n".join(summary_lines(runner.records)))
    if args.show_answers:
        emit("\n".join(answer_lines(runner.records)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
