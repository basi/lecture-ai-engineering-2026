"""第9回 宿題：open-quri に評価用の質問を送ってトレースを集め、チャットに貼れる形に書き出し、手元の Mac で展開する。

使い方:
    python3 runs.py check [--b]                           # 環境を 1 行ずつ確かめる（Codespaces）
    python3 runs.py ask --label step2 --ids q01-q03,q05   # 質問を送り、トレースの写しを集める（Codespaces）
    python3 runs.py export --label step2                  # 写しを、チャットに貼れる短い形に書き出す（Codespaces）
    python3 runs.py summary --label step2                 # 件数・秒数・トークンを数える（Codespaces）
    python3 -I lectures/09/runs.py ingest paste.txt       # 貼った文を検証して、results/ に展開する（手元の Mac）

標準ライブラリだけで動く。open-quri のコードは import も実行もしない。
チャンクの本文（トレースの excerpt、索引の content）は、どのファイルにも標準出力にも書かない。
API キーの値は、長さも含めて出さない。

終了コード:
    0 正常
    1 引数や環境の誤り（知らない id、サーバーに繋がらない、check の NG など）
    2 失敗が続いた（時間をおいて、同じコマンドに --resume を付けて流し直す）
    3 設定の誤り（モデル・プロンプト・パッチが期待と違う）
    4 出力に API キー（AIza）が混ざっている
    5 ingest の検証に失敗した（貼り直す）
    130 Ctrl+C
"""

import argparse
import ast
import hashlib
import http.client
import json
import os
import platform
import re
import sqlite3
import statistics
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
import zipfile
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

EXPECTED_HEAD = "88206147a73e"          # open-quri の固定したコミット（先頭 12 字）
# 固定したコミットと、回答を作る側（demo-api・chat-core・Python の依存）が同じだと確かめたコミット（先頭 12 字 → 説明）
EQUIVALENT_HEADS = {"a5110e8cfdb5": "upstream の 2026-12-20 の main。変わったのは画面だけで、回答を作る側は固定したコミットと同じ"}
EXPECTED_MODEL = "gemini-3.5-flash-lite"
EXPECTED_INDEX_SIZE = 43077632
EXPECTED_INDEX_SHA256 = "1f47004917cad5ce294c1d78cdc2935fd4cb911501c895d1e9c8fe72f1e9ccda"
PROMPT_HASHES = {"e8bc154203bc": "変更前", "657aa0594389": "STEP 3"}            # system_prompt_sha256 → 名前
ENGINE_SHA12 = {"f202075012ce": "変更前", "a4f78d670f5b": "STEP 3"}            # pydantic_ai_engine.py の sha256 先頭 12 字
MAIN_SHA12 = {"3d5d5adf7082": "変更前", "3123ee6fdf20": "top_k=3"}             # apps/demo-api/src/main.py の sha256 先頭 12 字
ENGINE_REL = "packages/chat-core/src/quri_chat_core/infrastructure/pydantic_ai_engine.py"
MAIN_REL = "apps/demo-api/src/main.py"
OPENQURI = Path(os.environ.get("OPENQURI_DIR", "/workspaces/open-quri"))
OPENQURI_B = Path(os.environ.get("OPENQURI_B_DIR", "/workspaces/open-quri-b"))
OUT = Path(os.environ.get("LEC09_OUT", "/workspaces/lec09-out"))

SERVER_NAMES = ("A", "B")
DEFAULT_URLS = {"A": "http://127.0.0.1:8001", "B": "http://127.0.0.1:8002"}
TRACE_REL = "apps/demo-api/data/traces.jsonl"
INDEX_REL = "apps/demo-api/data/index.sqlite"
ENV_REL = "apps/demo-api/.env"
CHAT_TIMEOUT = 300      # POST /v1/chat の待ち時間（秒）
HEALTH_TIMEOUT = 3      # GET /health の待ち時間（秒）
HEALTH_POLL = 5         # 失敗したあと、/health が戻るのを待つ間隔（秒）
TRACE_READS = 6         # トレースを探す回数（1 回目 + 1 秒おきの読み直し 5 回）

HERE = Path(__file__).resolve().parent
ROOT = Path(__file__).resolve().parents[2]
# 環境のプロキシ設定を使わない（宛先は 127.0.0.1 の demo-api。プロキシ経由にすると繋がらないことがある）
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
LABEL_RE = re.compile(r"\w[\w.-]*")


# ---------------------------------------------------------------- 部品
class Stop(Exception):
    """処理を止める。code が終了コード、message が画面に出す文。"""

    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


class UsageError(Stop):
    """引数や環境の誤り（終了コード 1）。"""

    def __init__(self, message: str):
        super().__init__(1, message)


class Clock:
    """待つ・時刻を読む関数をまとめる。テストでは、これを偽物に差し替えて、待たずに流す。"""

    def sleep(self, seconds: float) -> None:
        time.sleep(seconds)

    def monotonic(self) -> float:
        return time.monotonic()

    def now(self) -> datetime:
        return datetime.now().astimezone()  # ローカル時刻（UTC との差つき）


def say(text: str = "") -> None:
    print(text, flush=True)


def sha_short(text: str, length: int) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:length]


def question_hash(question: str) -> str:
    """質問の sha256 の先頭 8 字。送った質問と、貼られた結果が同じ質問のものかを突き合わせるのに使う。"""
    return sha_short(question, 8)


def file_sha12(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:12]


def number(value, default=0):
    """数値ならそのまま、そうでなければ default（jq の add が null を 0 として足すのと同じ扱い）。"""
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else default


def read_jsonl(path: Path) -> list[dict]:
    """JSONL を辞書のリストにして返す。ファイルが無ければ空。壊れた行（書きかけなど）は飛ばす。

    行の区切りは \\n だけ（str.splitlines は U+2028 などでも切れてしまうので使わない）。
    """
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    rows = []
    for line in text.split("\n"):
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def append_jsonl(path: Path, record: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def display_path(path: Path) -> str:
    """ROOT からの相対パス。ROOT の外にあるときは、そのまま返す。"""
    try:
        return Path(path).resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return str(path)


def strip_excerpts(value):
    """入れ子の辞書・リストから excerpt（教材の本文）を除いた写しを返す。"""
    if isinstance(value, dict):
        return {key: strip_excerpts(item) for key, item in value.items() if key != "excerpt"}
    if isinstance(value, list):
        return [strip_excerpts(item) for item in value]
    return value


def describe_hash(value, names: dict) -> str:
    """ハッシュに名前を添える（例 `e8bc154203bc（変更前）`）。知らない値は「不明」。"""
    return f"{value}（{names.get(value, '不明')}）"


# ---------------------------------------------------------------- プロンプトのハッシュ
def compute_prompt_hash(path):
    """open-quri の pydantic_ai_engine.py から _BASE_SYSTEM_PROMPT を組み立て、SHA-256 の先頭 12 字と字数を返す（コードは実行しない）"""
    tree = ast.parse(Path(path).read_text(encoding="utf-8"))
    env = {"__defs__": {st.name for st in tree.body
                        if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}}
    def evaluate(node):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value
        if isinstance(node, ast.Name):
            return env[node.id]
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            return evaluate(node.left) + evaluate(node.right)
        if isinstance(node, ast.JoinedStr):
            out = []
            for v in node.values:
                if isinstance(v, ast.Constant):
                    out.append(v.value)
                elif isinstance(v, ast.FormattedValue) and v.conversion == -1 and v.format_spec is None:
                    out.append(str(evaluate(v.value)))
                else:
                    raise ValueError("unsupported f-string part")
            return "".join(out)
        if (isinstance(node, ast.Attribute) and node.attr == "__name__"
                and isinstance(node.value, ast.Name) and node.value.id in env["__defs__"]):
            return node.value.id
        raise ValueError(type(node).__name__)
    for st in tree.body:
        if isinstance(st, ast.Assign) and len(st.targets) == 1 and isinstance(st.targets[0], ast.Name):
            try:
                env[st.targets[0].id] = evaluate(st.value)
            except (ValueError, KeyError):
                pass
    s = env["_BASE_SYSTEM_PROMPT"]
    return hashlib.sha256(s.encode("utf-8")).hexdigest()[:12], len(s)


# ---------------------------------------------------------------- 引数の読み取り
def parse_labels(text: str) -> list[str]:
    """`step2` や `step2,step3` を label のリストにする。ファイル名に使うので、使える文字を絞る。"""
    labels = [item.strip() for item in text.split(",") if item.strip()]
    if not labels:
        raise UsageError("--label を指定してください")
    for label in labels:
        if not LABEL_RE.fullmatch(label):
            raise UsageError(f"label に使えない文字があります: {label}（英数字・日本語・_ . - が使えます。先頭は . 以外）")
    return list(dict.fromkeys(labels))


def load_questions(path: Path) -> dict[str, str]:
    """質問ファイル（1 行 1 問の JSON。id と question を使う）を、{id: 質問} にして返す。"""
    try:
        text = Path(path).read_text(encoding="utf-8-sig")  # エディターが BOM を付けていても読める
    except (OSError, UnicodeDecodeError):
        raise UsageError(f"質問ファイル {path} を読めません")
    questions: dict[str, str] = {}
    for number_, line in enumerate(text.split("\n"), 1):
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except ValueError:
            raise UsageError(f"質問ファイル {path} の {number_} 行目が JSON として読めません")
        if not (isinstance(item, dict) and isinstance(item.get("id"), str) and isinstance(item.get("question"), str)):
            raise UsageError(f"質問ファイル {path} の {number_} 行目に、文字列の id と question がありません")
        if item["id"] in questions:
            raise UsageError(f"質問ファイル {path} で id {item['id']} が重なっています")
        questions[item["id"]] = item["question"]
    return questions


def parse_ids(spec: str, questions: dict) -> list[str]:
    """`q01-q03,q05` や `all`（q00 以外の全部）を id のリストにする。知らない id は UsageError。重なりは除く。"""
    wanted: list[str] = []
    for token in (item.strip() for item in spec.split(",")):
        if not token:
            continue
        if token == "all":
            wanted.extend(qid for qid in questions if qid != "q00")
        elif token in questions:
            wanted.append(token)
        elif "-" in token:
            wanted.extend(expand_range(token, questions))
        else:
            raise UsageError(f"知らない id です: {token}")
    return list(dict.fromkeys(wanted))


def expand_range(token: str, questions: dict) -> list[str]:
    """`q01-q03` を q01・q02・q03 にする。間に質問ファイルに無い id があれば UsageError。"""
    start, _, end = token.partition("-")
    first, last = re.fullmatch(r"(\D*)(\d+)", start.strip()), re.fullmatch(r"(\D*)(\d+)", end.strip())
    if not first or not last or first.group(1) != last.group(1):
        raise UsageError(f"範囲の指定が読めません: {token}")
    low, high = int(first.group(2)), int(last.group(2))
    if low > high:
        raise UsageError(f"範囲の始めが終わりより後ろです: {token}")
    if high - low + 1 > len(questions):
        raise UsageError(f"範囲に、質問ファイルに無い id が含まれます: {token}")
    width = len(first.group(2))
    ids = [f"{first.group(1)}{n:0{width}d}" for n in range(low, high + 1)]
    unknown = [qid for qid in ids if qid not in questions]
    if unknown:
        raise UsageError(f"知らない id です: {', '.join(unknown)}")
    return ids


def split_named(text: str, option: str) -> tuple[str, str]:
    """`NAME=値` を (NAME, 値) に分ける。NAME は A か B。"""
    name, sep, value = text.partition("=")
    if not sep or name not in SERVER_NAMES or not value:
        raise UsageError(f"{option} は NAME=値 の形で書いてください。NAME は A か B です（{text}）")
    return name, value


def parse_servers(values: list[str] | None) -> dict[str, str]:
    """--server の NAME=URL を、{名前: URL} にする（名前の順）。指定が無ければ A だけ。"""
    servers: dict[str, str] = {}
    for text in values or [f"A={DEFAULT_URLS['A']}"]:
        name, url = split_named(text, "--server")
        if name in servers:
            raise UsageError(f"--server の {name} が重なっています")
        if not url.startswith(("http://", "https://")):
            raise UsageError(f"--server の URL は http:// か https:// で始めてください（{url}）")
        servers[name] = url.rstrip("/")
    return dict(sorted(servers.items()))


def default_trace_path(name: str) -> Path:
    return (OPENQURI if name == "A" else OPENQURI_B) / TRACE_REL


def parse_traces(values: list[str] | None, servers: dict) -> dict[str, Path]:
    """--traces の NAME=PATH を、{名前: パス} にする。指定の無いサーバーは、open-quri の既定の場所。"""
    traces = {name: default_trace_path(name) for name in servers}
    for text in values or []:
        name, path = split_named(text, "--traces")
        if name not in servers:
            raise UsageError(f"--traces の {name} が --server にありません")
        traces[name] = Path(path)
    return traces


def parse_expect_prompts(values: list[str] | None, servers: dict) -> dict[str, set[str]]:
    """--expect-prompt（NAME=HASH か HASH）を、{名前: {許すハッシュ}} にする。HASH だけのものは全サーバーに適用する。"""
    expected: dict[str, set[str]] = {}
    for text in values or []:
        if not text:
            continue
        if "=" in text:
            name, digest = split_named(text, "--expect-prompt")
            if name not in servers:
                raise UsageError(f"--expect-prompt の {name} が --server にありません")
            targets = [name]
        else:
            digest, targets = text, list(servers)
        for name in targets:
            expected.setdefault(name, set()).add(digest)
    return expected


def parse_max_results(values: list[str] | None, servers: dict) -> dict[str, int]:
    """--max-results の NAME=N を、{名前: N} にする。"""
    limits: dict[str, int] = {}
    for text in values or []:
        name, count = split_named(text, "--max-results")
        if name not in servers:
            raise UsageError(f"--max-results の {name} が --server にありません")
        try:
            limits[name] = int(count)
        except ValueError:
            raise UsageError(f"--max-results の件数が整数ではありません（{text}）")
        if limits[name] < 0:
            raise UsageError(f"--max-results の件数は 0 以上にしてください（{text}）")
    return limits


def build_order(qids: list[str], repeat: int, names: list[str]) -> list[tuple[int, str, str]]:
    """送る順を [(trial, qid, サーバー名), ...] で返す。

    pairs = [(trial, qid) ...] の k 番目（0 始まり）を、サーバーが 1 つならそのまま、2 つなら
    (k + trial - 1) が偶数のとき A→B、奇数のとき B→A の順に送る（ABBA。問ごとの順も、試行で入れ替わる）。
    """
    pairs = [(trial, qid) for trial in range(1, repeat + 1) for qid in qids]
    order = []
    for k, (trial, qid) in enumerate(pairs):
        ordered = names if len(names) == 1 or (k + trial - 1) % 2 == 0 else list(reversed(names))
        order.extend((trial, qid, name) for name in ordered)
    return order


def load_done(label: str) -> set[tuple[int, str, str]]:
    """runs.jsonl で status が ok になっている (trial, qid, server) の集まり。--resume が飛ばす。"""
    return {(row.get("trial"), row.get("qid"), row.get("server"))
            for row in read_jsonl(OUT / "runs.jsonl") if row.get("label") == label and row.get("status") == "ok"}


# ---------------------------------------------------------------- サーバーとの通信
def health_ok(url: str, timeout: float = HEALTH_TIMEOUT) -> bool:
    """GET {url}/health が 200 を返せば True。"""
    try:
        with OPENER.open(f"{url.rstrip('/')}/health", timeout=timeout) as response:
            return response.status == 200
    except urllib.error.HTTPError as exc:  # 200 以外。応答の本体を閉じてから False にする
        exc.close()
        return False
    except (OSError, http.client.HTTPException, ValueError):
        return False


def wait_for_health(url: str, clock, limit: float) -> bool:
    """/health が 200 になるまで HEALTH_POLL 秒おきに確かめる。limit 秒たっても戻らなければ False。"""
    started = clock.monotonic()
    while True:
        if health_ok(url):
            return True
        waited = clock.monotonic() - started
        if waited >= limit:
            return False
        clock.sleep(min(HEALTH_POLL, limit - waited))


def parse_sse(lines) -> dict:
    """SSE の行（bytes か str）を [DONE] まで読み、{thread_id, text, error, finish, done} にして返す。

    見るのは `data: ` の行だけ。JSON として読めない行と、知らない type のイベントは無視する。
    thread_id は data-thread の data.threadId、本文は text-delta の delta のつなぎ、
    error は最初の error イベントの errorCode、finish は finish の finishReason（無ければ reason）。
    """
    result = {"thread_id": None, "text": "", "error": None, "finish": None, "done": False}
    pieces = []
    for raw in lines:
        line = raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else raw
        line = line.rstrip("\r\n")
        if not line.startswith("data:"):
            continue
        payload = line[len("data:"):]
        payload = payload[1:] if payload.startswith(" ") else payload
        if payload.strip() == "[DONE]":
            result["done"] = True
            break
        try:
            event = json.loads(payload)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        kind = event.get("type")
        if kind == "data-thread":
            data = event.get("data")
            thread_id = data.get("threadId") if isinstance(data, dict) else None
            if isinstance(thread_id, str) and thread_id and result["thread_id"] is None:
                result["thread_id"] = thread_id
        elif kind == "text-delta":
            if isinstance(event.get("delta"), str):
                pieces.append(event["delta"])
        elif kind == "error":
            if result["error"] is None:
                result["error"] = str(event.get("errorCode") or "error")
        elif kind == "finish":
            reason = event.get("finishReason") or event.get("reason")
            if isinstance(reason, str):
                result["finish"] = reason
    result["text"] = "".join(pieces)
    return result


def post_chat(url: str, question: str, timeout: float | None = None) -> dict:
    """POST {url}/v1/chat を送り、SSE を [DONE] まで読んで parse_sse の辞書を返す。

    新しいスレッドになるよう thread_id は付けない。request_token は送るたびに作り直す。
    timeout（秒）は、1 回の読み書きの待ち時間。省くと CHAT_TIMEOUT（300 秒）。
    接続の失敗・HTTP のエラー・タイムアウトは、例外のまま上げる。
    """
    body = json.dumps({"message": question, "request_token": str(uuid.uuid4())}).encode("utf-8")
    request = urllib.request.Request(f"{url}/v1/chat", data=body, method="POST",
                                     headers={"Content-Type": "application/json"})
    with OPENER.open(request, timeout=CHAT_TIMEOUT if timeout is None else timeout) as response:
        return parse_sse(response)


def describe_exception(exc: BaseException) -> str:
    """送信の例外を、runs.jsonl の reason に書く短い文字列にする。"""
    if isinstance(exc, urllib.error.HTTPError):
        return f"http_{exc.code}"
    if isinstance(exc, TimeoutError) or (isinstance(exc, urllib.error.URLError) and isinstance(exc.reason, TimeoutError)):
        return "timeout"
    return f"connection:{type(exc).__name__}"


def sse_failure(sse: dict) -> str | None:
    """SSE の結果が失敗なら、その reason。error イベント・finish が error・[DONE] が無い・thread_id が無い、の順に見る。"""
    if sse["error"]:
        return f"error_event:{sse['error']}"
    if sse["finish"] == "error":
        return "finish_error"
    if not sse["done"]:
        return "no_done"
    if not sse["thread_id"]:
        return "no_thread_id"
    return None


# ---------------------------------------------------------------- トレースの確認
def find_trace(path: Path, thread_id: str) -> dict | None:
    """トレースファイルを後ろから読み、thread_id が一致する行を返す。無ければ None。"""
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    for line in reversed(text.split("\n")):
        if thread_id not in line:
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and row.get("thread_id") == thread_id:
            return row
    return None


def fetch_trace(path: Path, thread_id: str, clock) -> dict | None:
    """find_trace を、見つかるまで 1 秒おきに（合計 TRACE_READS 回まで）繰り返す。"""
    for read in range(TRACE_READS):
        if read:
            clock.sleep(1)
        row = find_trace(path, thread_id)
        if row is not None:
            return row
    return None


def check_config(row: dict, expect_model: str, expect_prompts: set | None, max_results: int | None):
    """設定の誤りがあれば (種類, 画面に出す文) を返す。なければ None。リトライしても直らないので、呼び出し側は止める。"""
    versions = row.get("versions") or {}
    model = versions.get("model")
    if expect_model and model != expect_model:
        return "model", f"モデルが期待と違います（got {model} / expected {expect_model}）。.env と secret を確かめてください"
    prompt = versions.get("system_prompt_sha256")
    if expect_prompts and prompt not in expect_prompts:
        wanted = " / ".join(describe_hash(digest, PROMPT_HASHES) for digest in sorted(expect_prompts))
        return "prompt", (f"プロンプトが期待と違います（got {describe_hash(prompt, PROMPT_HASHES)} / expected {wanted}）。"
                          "そのサーバーの pydantic_ai_engine.py と、demo-api の再起動を確かめてください")
    if max_results is not None:
        for call in row.get("tool_calls") or []:
            count = len(call.get("results") or [])
            if count > max_results:
                return "max_results", (f"パッチが効いていません（{call.get('name')} の結果が {count} 件で、"
                                       f"--max-results の {max_results} を超えています）。そのサーバーの main.py と再起動を確かめてください")
    return None


def retry_reason(row: dict) -> str | None:
    """取り直し（discarded）にする理由。vector_search の結果が空（埋め込みのエラー）か、answer_type が search_error。"""
    for call in row.get("tool_calls") or []:
        if call.get("name") == "vector_search" and not call.get("results"):
            return "vector_search_empty"
    if (row.get("answer_basis") or {}).get("answer_type") == "search_error":
        return "search_error"
    return None


def basis_label(row: dict) -> str:
    """根拠の記録を `grounded(3/3)`（採用 / 申告）の形にする。申告なしは `undeclared`。"""
    basis = row.get("answer_basis") or {}
    if not basis.get("declared"):
        return "undeclared"
    return f"{basis.get('answer_type')}({len(basis.get('accepted_ids') or [])}/{len(basis.get('declared_ids') or [])})"


# ---------------------------------------------------------------- 質問を送る（ask）
@dataclass
class Plan:
    """ask の設定一式。"""
    label: str
    questions: dict
    servers: dict
    traces: dict
    interval: float
    retry_wait: float
    max_retries: int
    health_wait: float
    expect_model: str
    expect_prompts: dict
    max_results: dict


@dataclass
class Attempt:
    """1 回の送信の結果。status は ok / error / discarded。stop は設定の誤り（種類, 画面に出す文）。"""
    status: str
    reason: str | None
    thread_id: str | None
    sent_at: str
    client_s: float
    row: dict | None = None
    stop: tuple[str, str] | None = None
    note: str = ""  # 画面の失敗の行にだけ添える補足（runs.jsonl の reason には入れない）


class Asker:
    """質問を順に送り、runs.jsonl と snap に書く。待つ・時刻を読むのは clock を通す。"""

    def __init__(self, plan: Plan, clock):
        self.plan = plan
        self.clock = clock
        self.last_start: float | None = None  # 直前の送信を始めた時刻（サーバーをまたいで数える）
        self.counts: Counter = Counter()

    def wait_interval(self) -> None:
        if self.last_start is None:
            return
        remaining = self.plan.interval - (self.clock.monotonic() - self.last_start)
        if remaining > 0:
            self.clock.sleep(remaining)

    def send_once(self, name: str, question: str) -> Attempt:
        """間隔を守って 1 回送り、SSE とトレースを確かめる。"""
        plan = self.plan
        self.wait_interval()
        sent_at = self.clock.now().isoformat(timespec="seconds")
        started = self.last_start = self.clock.monotonic()
        try:
            sse = post_chat(plan.servers[name], question)
        except (OSError, http.client.HTTPException, ValueError) as exc:
            if isinstance(exc, urllib.error.HTTPError):
                exc.close()
            return Attempt("error", describe_exception(exc), None, sent_at, self.clock.monotonic() - started)
        client_s = self.clock.monotonic() - started
        thread_id = sse["thread_id"]
        reason = sse_failure(sse)
        if reason:
            return Attempt("error", reason, thread_id, sent_at, client_s)
        row = fetch_trace(plan.traces[name], thread_id, self.clock)
        if row is None:
            note = "" if plan.traces[name].exists() else "（トレースファイルがありません。QURI_TRACE と --traces を確かめてください）"
            return Attempt("error", "trace_missing", thread_id, sent_at, client_s, note=note)
        problem = check_config(row, plan.expect_model, plan.expect_prompts.get(name), plan.max_results.get(name))
        if problem:
            return Attempt("error", f"config:{problem[0]}", thread_id, sent_at, client_s, stop=problem)
        retry = retry_reason(row)
        if retry:
            return Attempt("discarded", retry, thread_id, sent_at, client_s)
        return Attempt("ok", None, thread_id, sent_at, client_s, row=row)

    def record(self, seq: int, trial: int, qid: str, name: str, attempt_no: int, attempt: Attempt) -> None:
        plan = self.plan
        append_jsonl(OUT / "runs.jsonl", {
            "label": plan.label, "qid": qid, "trial": trial, "server": name, "url": plan.servers[name],
            "traces": str(plan.traces[name]), "seq": seq, "attempt": attempt_no, "status": attempt.status,
            "reason": attempt.reason, "thread_id": attempt.thread_id, "sent_at": attempt.sent_at,
            "client_s": round(attempt.client_s, 2), "qh": question_hash(plan.questions[qid]),
        })

    def save_snap(self, trial: int, qid: str, name: str, row: dict) -> None:
        """成功した問のトレースの写しを書く。excerpt を除き、label・qid・trial・server・qh を足す。"""
        snap = {"label": self.plan.label, "qid": qid, "trial": trial, "server": name,
                "qh": question_hash(self.plan.questions[qid])}
        snap.update({key: value for key, value in strip_excerpts(row).items() if key not in snap})
        append_jsonl(OUT / "snap" / f"{self.plan.label}.jsonl", snap)

    def ask_one(self, seq: int, total: int, trial: int, qid: str, name: str) -> None:
        """1 問を、成功するまで（max_retries を使い切るまで）送る。設定の誤りは Stop(3)、失敗が続けば Stop(2)。"""
        plan = self.plan
        tag = f"[{seq}/{total}] {qid} t{trial} {name}"
        attempts = plan.max_retries + 1
        for attempt_no in range(1, attempts + 1):
            attempt = self.send_once(name, plan.questions[qid])
            if attempt.row is not None:
                self.save_snap(trial, qid, name, attempt.row)  # snap を先に書く（runs.jsonl の ok があれば、snap もある）
            self.record(seq, trial, qid, name, attempt_no, attempt)
            if attempt.status == "ok":
                row = attempt.row
                usage = row.get("usage") or {}
                say(f"{tag} ok {attempt.client_s:.1f}s in={usage.get('input_tokens', '-')} out={usage.get('output_tokens', '-')} "
                    f"calls={len(row.get('tool_calls') or [])} basis={basis_label(row)} "
                    f"prompt={(row.get('versions') or {}).get('system_prompt_sha256', '-')}")
                self.counts["ok"] += 1
                return
            self.counts[attempt.status] += 1
            if attempt.stop:
                raise Stop(3, f"{tag} NG {attempt.stop[1]}")
            line = f"{tag} {attempt.status} {attempt_no}/{attempts} 回目 reason={attempt.reason}{attempt.note} {attempt.client_s:.1f}s"
            if attempt_no == attempts:
                say(line)
                raise Stop(2, "続けて失敗しました。時間をおいて、同じコマンドに --resume を付けて流し直してください"
                              "（1 日の上限に当たったときは、日本時間 17 時以降）")
            say(f"{line} → {plan.retry_wait:g} 秒待ってやり直します")
            if plan.retry_wait > 0:
                self.clock.sleep(plan.retry_wait)
            if not wait_for_health(plan.servers[name], self.clock, plan.health_wait):
                say(f"  （{name} の /health が {plan.health_wait:g} 秒たっても 200 になりません。そのまま送り直します）")

    def run(self, order: list[tuple[int, str, str]], done: set) -> None:
        total = len(order)
        for seq, (trial, qid, name) in enumerate(order, 1):
            if (trial, qid, name) in done:
                self.counts["skipped"] += 1
                continue
            self.ask_one(seq, total, trial, qid, name)


def print_order(order: list[tuple[int, str, str]], done: set) -> None:
    """--dry-run の一覧。通し番号・qid・trial・サーバー。"""
    total = len(order)
    for seq, (trial, qid, name) in enumerate(order, 1):
        mark = "  済み（--resume で飛ばします）" if (trial, qid, name) in done else ""
        say(f"[{seq}/{total}] {qid} t{trial} {name}{mark}")


def cmd_ask(args, clock) -> int:
    labels = parse_labels(args.label)
    if len(labels) != 1:
        raise UsageError("ask の --label は 1 つだけ指定してください")
    label = labels[0]
    if args.repeat < 1:
        raise UsageError("--repeat は 1 以上にしてください")
    if args.max_retries < 0 or min(args.interval, args.retry_wait, args.health_wait) < 0:
        raise UsageError("--interval・--retry-wait・--health-wait・--max-retries は 0 以上にしてください")
    questions = load_questions(args.questions)
    qids = parse_ids(args.ids, questions)
    if not qids:
        raise UsageError("送る質問がありません")
    servers = parse_servers(args.server)
    plan = Plan(label=label, questions=questions, servers=servers, traces=parse_traces(args.traces, servers),
                interval=args.interval, retry_wait=args.retry_wait, max_retries=args.max_retries,
                health_wait=args.health_wait, expect_model=args.expect_model,
                expect_prompts=parse_expect_prompts(args.expect_prompt, servers),
                max_results=parse_max_results(args.max_results, servers))
    order = build_order(qids, args.repeat, list(servers))
    done = load_done(label) if args.resume else set()
    if args.dry_run:
        print_order(order, done)
        return 0
    pending = sum(1 for trial, qid, name in order if (trial, qid, name) not in done)
    say(f"label={label}: 全 {len(order)} 回（質問 {len(qids)} × repeat {args.repeat} × サーバー {', '.join(servers)}）、"
        f"これから送るのは {pending} 回")
    if not pending:
        say("送るものがありません（すべて ok 済みです）")
        say(f"次: python3 runs.py export --label {label}")
        return 0
    for name, url in servers.items():
        if not health_ok(url):
            raise Stop(1, f"サーバー {name}（{url}）に繋がりません")
    try:
        (OUT / "snap").mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise UsageError(f"出力先 {OUT} を作れません（{exc.strerror or exc}）")
    asker = Asker(plan, clock)
    asker.run(order, done)
    counts = asker.counts
    skipped = f"（--resume で飛ばした {counts['skipped']} 回を除く）" if counts["skipped"] else ""
    say(f"完了: ok {counts['ok']} / error {counts['error']} / discarded {counts['discarded']}{skipped}")
    say(f"次: python3 runs.py export --label {label}")
    return 0


# ---------------------------------------------------------------- 写しを読む
def load_snaps(label: str) -> list[dict]:
    """snap/<label>.jsonl を、送った順に読む。同じ (qid, trial, server) が重なっていたら、後のものだけを残す。"""
    latest: dict = {}
    for snap in read_jsonl(OUT / "snap" / f"{label}.jsonl"):
        key = (snap.get("qid"), snap.get("trial"), snap.get("server"))
        latest.pop(key, None)
        latest[key] = snap
    return list(latest.values())


# ---------------------------------------------------------------- チャットに貼る形に書き出す（export）
def export_record(snap: dict) -> dict:
    """トレースの写し 1 件を、チャットに貼る短いレコードにする。excerpt は入れない。"""
    versions = snap.get("versions") or {}
    calls = []
    for call in snap.get("tool_calls") or []:
        hits = []
        for result in call.get("results") or []:
            score = result.get("score")
            hits.append([(result.get("block_id") or "")[:8], (result.get("retrieval_source") or "?")[:1],
                         round(score, 2) if isinstance(score, (int, float)) and not isinstance(score, bool) else None,
                         1 if result.get("visible", True) else 0])
        calls.append([call.get("name"), (call.get("args") or {}).get("query"), hits])
    basis = snap.get("answer_basis") or {}
    if basis.get("declared"):
        rejected = [[(item.get("id") or "")[:8], item.get("reason")] for item in basis.get("rejected") or []]
        basis_out = [basis.get("answer_type"), len(basis.get("declared_ids") or []), len(basis.get("accepted_ids") or []), rejected]
    else:
        basis_out = None
    usage = snap.get("usage") or {}
    answer = snap.get("answer") or ""
    seconds = snap.get("elapsed_s")
    return {
        "label": snap.get("label"), "id": snap.get("qid"), "t": snap.get("trial"), "srv": snap.get("server"),
        "qh": snap.get("qh") or question_hash(snap.get("question") or ""),
        "th": (snap.get("thread_id") or "")[:8], "m": versions.get("model"), "p": versions.get("system_prompt_sha256"),
        "calls": calls, "basis": basis_out,
        "cites": [(cite.get("block_id") or "")[:8] for cite in snap.get("citations") or []],
        "s": round(seconds, 2) if isinstance(seconds, (int, float)) and not isinstance(seconds, bool) else None,
        "in": usage.get("input_tokens"), "out": usage.get("output_tokens"), "chars": len(answer), "a": answer,
    }


def split_into_parts(entries: list[tuple[dict, str]], max_records: int, max_chars: int) -> list[list[tuple[dict, str]]]:
    """(レコード, その JSON の 1 行) を先頭から詰める。足すと max_records か max_chars を超えるなら、次のファイルにする。

    1 件だけで max_chars を超えるときは、その 1 件だけのファイルにする。
    """
    parts: list[list[tuple[dict, str]]] = []
    current: list[tuple[dict, str]] = []
    used = 0
    for entry in entries:
        if current and (len(current) + 1 > max_records or used + len(entry[1]) > max_chars):
            parts.append(current)
            current, used = [], 0
        current.append(entry)
        used += len(entry[1])
    if current:
        parts.append(current)
    return parts


def cmd_export(args, clock) -> int:
    labels = parse_labels(args.label)
    if args.max_records < 1 or args.max_chars < 1:
        raise UsageError("--max-records と --max-chars は 1 以上にしてください")
    out_dir = Path(args.out_dir) if args.out_dir else OUT
    exports: dict[str, list[tuple[dict, str]]] = {}
    for label in labels:
        snaps = load_snaps(label)
        if not snaps:
            raise UsageError(f"label={label} の写し（{OUT / 'snap' / f'{label}.jsonl'}）がありません。先に ask を流してください")
        entries = []
        for snap in snaps:
            record = export_record(snap)
            entries.append((record, json.dumps(record, ensure_ascii=False, separators=(",", ":"))))
        exports[label] = entries
    # 書く前の安全確認。API キーが 1 つでも混ざっていたら、何も書かない
    for label, entries in exports.items():
        for record, line in entries:
            if "AIza" in line:
                raise Stop(4, f"label={label} の {record['id']}（trial {record['t']}・{record['srv']}）に AIza が含まれています。"
                              "何も書かずに止めます。API キーが混ざっていないか確かめてください")
    out_dir.mkdir(parents=True, exist_ok=True)
    for label, entries in exports.items():
        old = re.compile(rf"{re.escape(label)}_part\d+of\d+\.txt")
        for path in out_dir.iterdir():
            if old.fullmatch(path.name):
                path.unlink()
        parts = split_into_parts(entries, args.max_records, args.max_chars)
        say(f"label={label}: {len(entries)} 件 → {len(parts)} ファイル")
        paths = []
        for index, part in enumerate(parts, 1):
            lines = [line for _, line in part]
            where = f"label={label} part={index}/{len(parts)}"
            chars = sum(len(record["a"]) for record, _ in part)
            text = "\n".join([f"# lec09 export {where} records={len(part)}", *lines,
                              f"# END {where} records={len(part)} chars={chars} sha={sha_short(chr(10).join(lines), 12)}"])
            path = out_dir / f"{label}_part{index}of{len(parts)}.txt"
            path.write_text(text + "\n", encoding="utf-8")
            paths.append(path)
            say(f"  {path}（{len(part)} 件、回答 {chars} 字）")
        say("開くコマンド:")
        for path in paths:
            say(f"  code {path}")
    return 0


# ---------------------------------------------------------------- 数える（summary）
def format_counts(counter: Counter) -> str:
    return "{" + ", ".join(f"{key}: {value}" for key, value in sorted(counter.items())) + "}"


def summary_lines(label: str, server: str, snaps: list[dict], rows: list[dict]) -> list[str]:
    """(label, サーバー) 1 組の集計を 7 行で返す。snaps は成功した問の写し、rows は runs.jsonl の行。"""
    errors = sum(1 for row in rows if row.get("status") == "error")
    discarded = sum(1 for row in rows if row.get("status") == "discarded")
    sent = sorted(row["sent_at"] for row in rows if row.get("sent_at"))
    seconds = [number(snap.get("elapsed_s")) for snap in snaps]
    inputs = [number((snap.get("usage") or {}).get("input_tokens")) for snap in snaps]
    outputs = [number((snap.get("usage") or {}).get("output_tokens")) for snap in snaps]
    calls = [snap.get("tool_calls") or [] for snap in snaps]
    call_counts = Counter(len(per_question) for per_question in calls)
    n_calls = sum(len(per_question) for per_question in calls)
    n_results = sum(len(call.get("results") or []) for per_question in calls for call in per_question)
    types = Counter(((snap.get("answer_basis") or {}).get("answer_type") or "unknown")
                    if (snap.get("answer_basis") or {}).get("declared") else "undeclared" for snap in snaps)
    models = sorted({(snap.get("versions") or {}).get("model") or "-" for snap in snaps})
    prompts = sorted({(snap.get("versions") or {}).get("system_prompt_sha256") or "-" for snap in snaps})

    def fmt(value) -> str:
        """整数はそのまま、小数は 2 桁（:g だと 1234567 が 1.23457e+06 になるので使わない）。"""
        return str(int(value)) if float(value).is_integer() else f"{value:.2f}"

    def stats(values) -> str:
        return f"合計={fmt(sum(values))} 中央値={fmt(statistics.median(values))}" if values else "合計=0 中央値=-"

    jq = {"件数": len(snaps), "秒数": round(sum(seconds), 3), "入力トークン": sum(inputs), "出力トークン": sum(outputs)}
    lines = [
        f"[{label} / {server}] 件数={len(snaps)} error={errors} discarded={discarded} "
        f"sent_at={sent[0] if sent else '-'} 〜 {sent[-1] if sent else '-'}",
        f"  秒数(elapsed_s): {stats(seconds)} 平均={fmt(statistics.mean(seconds)) if seconds else '-'}",
        f"  入力トークン: {stats(inputs)} / 出力トークン: {stats(outputs)}",
    ]
    if snaps and n_calls:
        lines.append(f"  検索: 1 問あたりの呼び出し 平均={n_calls / len(snaps):.2f} 内訳={format_counts(call_counts)} / "
                     f"1 回あたりの結果 平均={n_results / n_calls:.2f} 件")
    else:
        lines.append("  検索: なし")
    lines += [
        "  answer_type: " + (" ".join(f"{key}={value}" for key, value in sorted(types.items())) or "なし"),
        f"  model={','.join(models)} prompt=" + ",".join(describe_hash(digest, PROMPT_HASHES) for digest in prompts),
        f"  jq と同じ合計: {json.dumps(jq, ensure_ascii=False)}",
    ]
    return lines


def cmd_summary(args, clock) -> int:
    labels = parse_labels(args.label)
    runs = read_jsonl(OUT / "runs.jsonl")
    status = 0
    for label in labels:
        snaps = load_snaps(label)
        rows = [row for row in runs if row.get("label") == label]
        servers = sorted(({snap.get("server") for snap in snaps} | {row.get("server") for row in rows}) - {None})
        if not servers:
            say(f"label={label}: 記録がありません")
            status = 1
            continue
        for server in servers:
            for line in summary_lines(label, server, [snap for snap in snaps if snap.get("server") == server],
                                      [row for row in rows if row.get("server") == server]):
                say(line)
    return status


# ---------------------------------------------------------------- 環境を確かめる（check）
class Report:
    """check の出力。1 行ずつ、頭に OK / NG / --（情報だけ）を付けて出す。NG の数を数える。"""

    def __init__(self):
        self.ng = 0

    def add(self, ok: bool | None, text: str) -> None:
        if ok is False:
            self.ng += 1
        say(f"{'--' if ok is None else 'OK' if ok else 'NG'} {text}")


def git(root: Path, *args: str) -> tuple[int, str]:
    """root で git を実行し、(終了コード, 標準出力) を返す。git が使えないときは (127, "")。"""
    try:
        done = subprocess.run(["git", "-C", str(root), *args], capture_output=True, encoding="utf-8", errors="replace", timeout=30)
    except (OSError, subprocess.SubprocessError):
        return 127, ""
    return done.returncode, done.stdout


def git_head(root: Path) -> str | None:
    code, out = git(root, "rev-parse", "HEAD")
    return out.strip()[:12] if code == 0 and out.strip() else None


ENV_ASSIGNMENT = re.compile(r"\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*")
KEY_LIKE = re.compile(r"AIza[0-9A-Za-z_-]{10,}|(?<![A-Za-z0-9])sk-[A-Za-z0-9_-]{16,}")


def parse_env_line(line: str) -> tuple[str, str] | None:
    """.env の `KEY=VALUE` の行を (KEY, VALUE) にする。空行・コメント・代入でない行は None。値の引用符と行末のコメントは外す。"""
    if not line.strip() or line.lstrip().startswith("#"):
        return None
    matched = ENV_ASSIGNMENT.fullmatch(line.rstrip("\r\n"))
    if not matched:
        return None
    key, value = matched.groups()
    if value[:1] in ("'", '"') and value.find(value[0], 1) != -1:
        value = value[1:value.find(value[0], 1)]  # 引用符の中だけ（閉じたあとの行末コメントは捨てる）
    else:
        value = re.split(r"\s+#", value, maxsplit=1)[0].rstrip()
    return key, value


def mask_env_value(key: str, value: str) -> str:
    """KEY・TOKEN・SECRET（と PASSWORD・CREDENTIAL）を含む名前の値と、API キーに見える値は伏せる（長さも出さない）。"""
    if any(word in key.upper() for word in ("KEY", "TOKEN", "SECRET", "PASSWORD", "PASSWD", "CREDENTIAL")) or KEY_LIKE.search(value):
        return "<set>" if value else "<empty>"
    return value


def check_git(rep: Report, root: Path, title: str, expect_head: str | None, same_as: str,
              equivalents: dict | None = None) -> str | None:
    """HEAD・git status・git diff --stat。HEAD が expect_head（same_as は、その呼び名）と同じかを確かめ、HEAD を返す。
    equivalents（先頭 12 字 → 説明）にある HEAD も、回答を作る側が同じなので OK にする。"""
    head = git_head(root)
    if head is None:
        rep.add(False, f"{title}HEAD を読めません（{root} が git のリポジトリか確かめてください）")
    elif head == expect_head:
        rep.add(True, f"{title}HEAD {head}（{same_as}と同じ）")
    elif equivalents and head in equivalents:
        rep.add(True, f"{title}HEAD {head}（{equivalents[head]}）")
    else:
        rep.add(False, f"{title}HEAD {head}（{same_as}は {expect_head}）")
    code, out = git(root, "status", "--short")
    changes = [line for line in out.split("\n") if line.strip()] if code == 0 else []
    if not changes:
        rep.add(code == 0, f"{title}git status: 変更なし" if code == 0 else f"{title}git status を読めません")
    else:
        rep.add(None, f"{title}git status: 変更あり {len(changes)} 件（STEP 3 の間は正常です）")
        for line in changes[:20]:
            rep.add(None, f"  {line}")
    code, out = git(root, "diff", "--stat")
    stat = [line for line in out.split("\n") if line.strip()]
    rep.add(None, f"{title}git diff --stat: {stat[-1].strip() if stat else '差分なし'}")
    return head


def check_fingerprints(rep: Report, root: Path, title: str) -> None:
    """pydantic_ai_engine.py と main.py の指紋（sha256 の先頭 12 字）と、計算したシステムプロンプトのハッシュ。"""
    for rel, names, file_name in ((ENGINE_REL, ENGINE_SHA12, "pydantic_ai_engine.py"), (MAIN_REL, MAIN_SHA12, "main.py")):
        try:
            digest = file_sha12(root / rel)
        except OSError:
            rep.add(False, f"{title}{file_name} がありません（{rel}）")
            continue
        rep.add(digest in names, f"{title}{file_name} の指紋 {describe_hash(digest, names)}")
    try:
        digest, size = compute_prompt_hash(root / ENGINE_REL)
    except (OSError, SyntaxError, ValueError, KeyError) as exc:
        rep.add(False, f"{title}システムプロンプトを計算できません（{type(exc).__name__}）")
    else:
        rep.add(digest in PROMPT_HASHES, f"{title}システムプロンプト {describe_hash(digest, PROMPT_HASHES)}、{size} 字")


def check_health(rep: Report, title: str, url: str) -> None:
    if health_ok(url):
        rep.add(True, f"{title}{url}/health が 200")
    else:
        rep.add(None, f"{title}{url}/health に繋がりません（pnpm dev の起動前ならこのままで構いません）")


def check_env(rep: Report) -> None:
    for key in ("LLM_PROVIDER", "ANSWER_AGENT_MODEL_NAME"):
        value = os.environ.get(key)
        if value is None:
            rep.add(True, f"{key}: 環境変数にありません（.env の値が使われます）")
        else:
            rep.add(False, f"{key}={value}: 環境変数にあります。secret か export が .env より優先されます")
    for key in ("QURI_TRACE", "QURI_TRACE_FILE"):
        value = os.environ.get(key)
        rep.add(None, f"{key}: 環境変数にありません" if value is None else f"{key}={value}")
    gemini = bool(os.environ.get("GEMINI_API_KEY"))
    rep.add(gemini, f"GEMINI_API_KEY: {'set' if gemini else 'missing'}")
    rep.add(None, f"OPENAI_API_KEY: {'set' if os.environ.get('OPENAI_API_KEY') else 'missing'}")


def check_dotenv(rep: Report, root: Path) -> None:
    try:
        text = (root / ENV_REL).read_text(encoding="utf-8")
    except OSError:
        rep.add(False, f"{ENV_REL} がありません")
        return
    settings, shown = {}, []
    for line in text.split("\n"):
        parsed = parse_env_line(line)
        if parsed:
            settings[parsed[0]] = parsed[1]
            shown.append(f"{parsed[0]}={mask_env_value(*parsed)}")
    rep.add(None, f"{ENV_REL}: {len(shown)} 項目（コメントと空行は省略。KEY・TOKEN・SECRET・PASSWORD を含む名前の値は伏せています）")
    for item in shown:
        rep.add(None, f"  {item}")
    for key, want in (("LLM_PROVIDER", "gemini"), ("ANSWER_AGENT_MODEL_NAME", EXPECTED_MODEL)):
        got = settings.get(key)
        rep.add(got == want, f".env の {key}={'（なし）' if got is None else got}" + ("" if got == want else f"（期待 {want}）"))


def check_index(rep: Report, root: Path) -> None:
    path = root / INDEX_REL
    try:
        size = path.stat().st_size
        digest = hashlib.sha256()
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                digest.update(chunk)
    except OSError:
        rep.add(False, f"{INDEX_REL} がありません（aie-index-gemini.zip を apps/demo-api に展開してください）")
        return
    rep.add(size == EXPECTED_INDEX_SIZE, f"index.sqlite の大きさ {size}" + ("" if size == EXPECTED_INDEX_SIZE else f"（期待 {EXPECTED_INDEX_SIZE}）"))
    same = digest.hexdigest() == EXPECTED_INDEX_SHA256
    rep.add(same, f"index.sqlite の sha256 {digest.hexdigest()[:12]}…" + ("（期待どおり）" if same else f"（期待 {EXPECTED_INDEX_SHA256[:12]}…。別の zip ではありませんか）"))
    try:
        con = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
        try:
            found = con.execute("SELECT value FROM index_meta WHERE key = 'embedding_model'").fetchone()
        finally:
            con.close()
        rep.add(None, f"index_meta の embedding_model={found[0] if found else '（なし）'}")
    except sqlite3.Error as exc:
        rep.add(False, f"index.sqlite の index_meta を読めません（{type(exc).__name__}）")


def check_leftovers(rep: Report, root: Path) -> None:
    zips = sorted((root / "apps/demo-api").glob("*.zip"))
    if zips:
        rep.add(False, "apps/demo-api に zip が残っています。消してください: " + " ".join(path.name for path in zips))
    else:
        rep.add(True, "apps/demo-api に zip は残っていません")


def check_traces(rep: Report, root: Path) -> None:
    """トレースファイルの有無と行数（情報だけ。前の実験の行が残っていないかを見るため）。"""
    path = root / TRACE_REL
    if path.exists():
        lines = [line for line in path.read_text(encoding="utf-8", errors="replace").split("\n") if line.strip()]
        rep.add(None, f"{TRACE_REL}: {len(lines)} 行")
    else:
        rep.add(None, f"{TRACE_REL}: まだありません")


def check_b(rep: Report, head_a: str | None) -> None:
    """B（パッチを当てた 2 つ目の作業ツリー）の確認。"""
    root = OPENQURI_B
    if not root.is_dir():
        rep.add(False, f"B: {root} がありません")
    else:
        rep.add(None, f"B: {root}")
        check_git(rep, root, "B ", head_a, "A")
        check_fingerprints(rep, root, "B ")
        index = root / INDEX_REL
        if index.exists():
            rep.add(True, f"B {INDEX_REL} あり" + ("（シンボリックリンク）" if index.is_symlink() else ""))
        elif index.is_symlink():
            rep.add(False, f"B {INDEX_REL} はリンク切れです")
        else:
            rep.add(False, f"B {INDEX_REL} がありません（A の index.sqlite へのシンボリックリンクでも構いません）")
        rep.add((root / ENV_REL).exists(), f"B {ENV_REL} " + ("あり" if (root / ENV_REL).exists() else "がありません"))
    check_health(rep, "B ", DEFAULT_URLS["B"])


def cmd_check(args, clock) -> int:
    rep = Report()
    rep.add(sys.version_info >= (3, 11), f"Python {platform.python_version()}" + ("" if sys.version_info >= (3, 11) else "（3.11 以上が要ります）"))
    head_a = None
    if OPENQURI.is_dir():
        rep.add(None, f"A: {OPENQURI}")
        head_a = check_git(rep, OPENQURI, "", EXPECTED_HEAD, "固定したコミット", EQUIVALENT_HEADS)
    else:
        rep.add(False, f"A: {OPENQURI} がありません（OPENQURI_DIR で場所を指定できます）")
    check_env(rep)
    if OPENQURI.is_dir():
        check_dotenv(rep, OPENQURI)
        check_index(rep, OPENQURI)
        check_leftovers(rep, OPENQURI)
        check_traces(rep, OPENQURI)
        check_fingerprints(rep, OPENQURI, "")
    check_health(rep, "", DEFAULT_URLS["A"])
    if args.b:
        check_b(rep, head_a)
    say(f"-- 結果: NG が {rep.ng} 件あります" if rep.ng else "-- 結果: NG はありません")
    return 1 if rep.ng else 0


# ---------------------------------------------------------------- 手元で展開する（ingest）
HEADER_RE = re.compile(r"\s*(?:#\s*)?lec09 export label=(\S+) part=(\d+)/(\d+) records=(\d+)\s*")
END_RE = re.compile(r"\s*(?:#\s*)?END label=(\S+) part=(\d+)/(\d+) records=(\d+) chars=(\d+) sha=([0-9A-Fa-f]+)\s*")
RECORD_KEYS = ("label", "id", "t", "srv", "qh", "th", "m", "p", "calls", "basis", "cites", "s", "in", "out", "chars", "a")
SOURCES = {"k": "keyword", "v": "vector"}


def split_pasted_parts(text: str) -> list[dict]:
    """貼られた文を、ヘッダの行（# lec09 export …）で区切ったパートにする。前後の空行・空白と、パートの外の文は無視する。

    行の区切りは \\n だけ（回答に U+2028 などが入っていても切れないようにする）。
    """
    parts: list[dict] = []
    current = None
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        header = HEADER_RE.fullmatch(line)
        if header:
            label, part, total, records = header.groups()
            current = {"label": label, "part": int(part), "of": int(total), "records": int(records), "lines": [], "end": None}
            parts.append(current)
            continue
        if current is None:
            continue
        end = END_RE.fullmatch(line)
        if end:
            label, part, total, records, chars, sha = end.groups()
            current["end"] = {"label": label, "part": int(part), "of": int(total), "records": int(records),
                              "chars": int(chars), "sha": sha.lower()}
            current = None  # 末尾の行より後ろは、次のヘッダまで読み飛ばす
        elif line.strip():
            current["lines"].append(line.strip())
    return parts


def check_record(record, part: dict, questions: dict) -> list[str]:
    """レコード 1 件の問題点を、文のリストで返す（問題が無ければ空）。"""
    if not isinstance(record, dict):
        return ["JSON のオブジェクトではありません"]
    missing = [key for key in RECORD_KEYS if key not in record]
    if missing:
        return [f"キー {', '.join(missing)} がありません"]
    problems = []
    if record["label"] != part["label"]:
        problems.append(f"label が {record['label']} です（ヘッダは {part['label']}）")
    answer, chars = record["a"], record["chars"]
    if not isinstance(answer, str) or isinstance(chars, bool) or not isinstance(chars, int):
        problems.append("回答 a か字数 chars の型が違います")
    elif len(answer) != chars:
        problems.append(f"回答の字数が合いません（a は {len(answer)} 字、chars は {chars}）")
    question = questions.get(record["id"]) if isinstance(record["id"], str) else None
    if question is None:
        problems.append(f"id {record['id']} が質問ファイルにありません")
    elif question_hash(question) != record["qh"]:
        problems.append(f"質問が違います（qh {record['qh']} は、質問ファイルの {record['id']} の {question_hash(question)} と合いません）")
    if isinstance(record["t"], bool) or not isinstance(record["t"], int) or record["srv"] not in SERVER_NAMES:
        problems.append("t か srv の値が違います")
    try:
        expand_record(record, "", {})  # 展開できる形か（calls・basis・cites の入れ子）を、空の索引で試す
    except (ValueError, TypeError, KeyError, AttributeError):
        problems.append("calls・basis・cites の形が違います")
    return problems


def verify_part(part: dict, questions: dict) -> tuple[list[str], list[str], list[dict]]:
    """パート 1 つを確かめ、(問題, 警告, レコード) を返す。問題があれば NG。sha の不一致は、警告にとどめる。"""
    problems: list[str] = []
    warnings: list[str] = []
    records: list[dict] = []
    end = part["end"]
    if end is None:
        problems.append("末尾の行（# END …）がありません")
    else:
        if (end["label"], end["part"], end["of"]) != (part["label"], part["part"], part["of"]):
            problems.append("末尾の行の label・part がヘッダと違います")
        if end["records"] != part["records"]:
            problems.append(f"末尾の行の records={end['records']} がヘッダの records={part['records']} と違います")
    if len(part["lines"]) != part["records"]:
        problems.append(f"レコードの行が {len(part['lines'])} 行あります（ヘッダは records={part['records']}）")
    chars_total = 0
    for index, line in enumerate(part["lines"], 1):
        try:
            record = json.loads(line)
        except ValueError:
            problems.append(f"{index} 件目が JSON として読めません（途中で切れていませんか）")
            continue
        found = check_record(record, part, questions)
        problems.extend(f"{index} 件目（{record.get('id') if isinstance(record, dict) else '?'}）: {item}" for item in found)
        if not found:
            records.append(record)
            chars_total += record["chars"]
    if end is not None and not problems and end["chars"] != chars_total:
        problems.append(f"chars の合計が合いません（レコードは {chars_total}、末尾の行は {end['chars']}）")
    computed = sha_short("\n".join(part["lines"]), 12)
    if end is not None and end["sha"] != computed:
        warnings.append(f"sha が合いません（末尾の行 {end['sha']} / 計算 {computed}）。回答以外の項目が変わっているかもしれません")
    return problems, warnings, records


def load_block_index(zip_path: Path) -> dict[str, list[tuple[str, str | None, int | None]]]:
    """索引の zip の data/index.sqlite を、メモリ上だけで読み、block の先頭 8 字 → [(block_id, 資料名, ページ)] を作る。

    ディスクには展開しない。blocks.content（教材の本文）は読まない。
    """
    try:
        with zipfile.ZipFile(zip_path) as archive:
            data = archive.read("data/index.sqlite")
    except (OSError, KeyError, zipfile.BadZipFile):
        raise UsageError(f"索引の zip {zip_path} から data/index.sqlite を読めません（--index-zip で指定できます）")
    con = sqlite3.connect(":memory:")
    try:
        con.deserialize(data)
        index: dict[str, list] = {}
        for block_id, title, page in con.execute(
                "SELECT b.id, m.title, b.page_number FROM blocks b LEFT JOIN materials m ON m.id = b.material_id"):
            index.setdefault(str(block_id)[:8], []).append((block_id, title, page))
    except sqlite3.Error as exc:
        raise UsageError(f"索引の zip {zip_path} の data/index.sqlite を読めません（{type(exc).__name__}）")
    finally:
        con.close()
    return index


def resolve_block(index: dict, prefix: str) -> dict:
    """block の先頭 8 字から、block_id の全桁・資料名・ページを引く。候補が 1 つでなければ candidates に件数を入れる。"""
    found = index.get(prefix, [])
    if len(found) == 1:
        block_id, title, page = found[0]
        return {"block_id": block_id, "title": title, "page": page}
    return {"block_id": None, "title": "?" if found else None, "page": None, "candidates": len(found)}


def expand_record(record: dict, question: str, index: dict) -> dict:
    """export の短いレコードを、資料名・ページを補った 1 問 1 行のレコードにする。"""
    calls = []
    for tool, query, hits in record["calls"]:
        calls.append({"tool": tool, "query": query, "hits": [
            {"block": prefix, **resolve_block(index, prefix), "src": SOURCES.get(src, src), "score": score, "visible": bool(visible)}
            for prefix, src, score, visible in hits]})
    basis = record["basis"]
    if basis is not None:
        kind, declared, accepted, rejected_in = basis
        rejected = []
        for prefix, reason in rejected_in:
            found = resolve_block(index, prefix)
            item = {"id": found["block_id"] or prefix, "reason": reason, "title": found["title"], "page": found["page"]}
            if "candidates" in found:
                item["candidates"] = found["candidates"]
            rejected.append(item)
        basis = {"type": kind, "declared": declared, "accepted": accepted, "rejected": rejected}
    return {
        "label": record["label"], "id": record["id"], "t": record["t"], "srv": record["srv"], "question": question,
        "th": record["th"], "model": record["m"], "prompt": record["p"], "calls": calls, "basis": basis,
        "cites": [{"block": prefix, **resolve_block(index, prefix)} for prefix in record["cites"]],
        "s": record["s"], "in": record["in"], "out": record["out"], "chars": record["chars"], "answer": record["a"],
    }


def result_key(record: dict) -> tuple:
    return record.get("label", ""), record.get("id", ""), record.get("t", 0), record.get("srv", "")


def result_path(label: str, out: Path | None, several: bool) -> Path:
    """label の展開結果を書く先。out が無ければ results/<label>.jsonl、ディレクトリなら <out>/<label>.jsonl、ファイルならそれ。"""
    if out is None:
        return HERE / "results" / f"{label}.jsonl"
    if Path(out).is_dir():
        return Path(out) / f"{label}.jsonl"
    if several:
        raise UsageError("--out がファイルのとき、貼られた label は 1 つだけにしてください（ディレクトリなら label ごとに書きます）")
    return Path(out)


def write_results(path: Path, records: list[dict]) -> int:
    """path に records を書く。既にあれば読み込み、同じ (label, id, t, srv) を置き換えて、その順に並べて書き直す。全体の件数を返す。"""
    merged = {result_key(row): row for row in read_jsonl(path)}
    merged.update({result_key(row): row for row in records})
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text("".join(json.dumps(merged[key], ensure_ascii=False) + "\n" for key in sorted(merged)), encoding="utf-8")
    os.replace(temp, path)
    return len(merged)


def cmd_ingest(args, clock) -> int:
    parts: list[dict] = []
    for paste in args.paste:
        try:
            parts.extend(split_pasted_parts(Path(paste).read_text(encoding="utf-8-sig")))
        except (OSError, UnicodeDecodeError):
            raise UsageError(f"{paste} を読めません")
    if not parts:
        raise UsageError("貼られた文に、パート（# lec09 export … で始まる行）が見つかりません")
    questions = load_questions(args.questions)
    bad, checked = [], []
    for part in parts:
        problems, warnings, records = verify_part(part, questions)
        where = f"part {part['part']}/{part['of']} label={part['label']}"
        if problems:
            bad.append(part)
            say(f"NG {where}: " + " / ".join(problems))
        else:
            say(f"OK {where} records={len(records)} chars={part['end']['chars']}")
        for warning in warnings:
            say(f"-- {where} 警告: {warning}")
        checked.append((part, records))
    if bad:
        for part in bad:
            say(f"part {part['part']}/{part['of']} を貼り直してください（label={part['label']}）")
        say("何も書いていません")
        return 5
    if any("AIza" in line for part in parts for line in part["lines"]):
        raise Stop(4, "貼られた文に AIza が含まれています。何も書かずに止めます。API キーが混ざっていないか確かめてください")
    by_label: dict[str, list[dict]] = {}
    for part in parts:
        by_label.setdefault(part["label"], []).append(part)
    for label, group in by_label.items():
        totals = {part["of"] for part in group}
        if len(totals) > 1:
            say(f"-- label={label} 警告: part の総数が揃っていません（{sorted(totals)}）。別の export のパートが混ざっていませんか")
        else:
            missing = sorted(set(range(1, totals.pop() + 1)) - {part["part"] for part in group})
            if missing:
                say(f"-- label={label} 警告: part {', '.join(map(str, missing))} が、今回の貼り付けにありません")
    index = load_block_index(args.index_zip)
    paths = {label: result_path(label, args.out, len(by_label) > 1) for label in by_label}  # 書く前に、すべて決める
    expanded: dict[str, list[dict]] = {}
    for part, records in checked:
        for record in records:
            expanded.setdefault(part["label"], []).append(expand_record(record, questions[record["id"]], index))
    for label, records in expanded.items():
        path = paths[label]
        total = write_results(path, records)
        say(f"書きました: {display_path(path)}（今回 {len(records)} 件、ファイル全体 {total} 件）")
        for server, count in sorted(Counter(record["srv"] for record in records).items()):
            say(f"label={label} srv={server} {count} 件 OK")
    return 0


# ---------------------------------------------------------------- 実行
class ArgParser(argparse.ArgumentParser):
    """使い方の誤りの終了コードを 1 にする（argparse の既定の 2 は、「失敗が続いた」と紛れるため）。"""

    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(1, f"{self.prog}: error: {message}\n")


def build_parser() -> argparse.ArgumentParser:
    parser = ArgParser(
        description="第9回 宿題：open-quri に質問を送ってトレースを集め、貼れる形に書き出し、手元で展開する",
        epilog=("終了コード: 0 正常 / 1 引数や環境の誤り / 2 失敗が続いた（同じコマンドに --resume を付けて流し直す）/\n"
                "  3 設定の誤り（モデル・プロンプト・パッチが期待と違う）/ 4 出力に API キー（AIza）が混ざっている /\n"
                "  5 ingest の検証に失敗（part を貼り直す）/ 130 Ctrl+C\n"
                f"環境変数: OPENQURI_DIR（いま {OPENQURI}）・OPENQURI_B_DIR（いま {OPENQURI_B}）・LEC09_OUT（いま {OUT}）"),
        formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True, metavar="コマンド")

    check = commands.add_parser("check", help="環境を 1 行ずつ確かめる（頭に OK / NG / -- が付く。NG があれば終了コード 1）")
    check.add_argument("--b", action="store_true", help="B（OPENQURI_B_DIR の作業ツリー）も確かめる")
    check.set_defaults(func=cmd_check)

    ask = commands.add_parser(
        "ask", help="質問を送り、トレースの写しを集める（結果は LEC09_OUT の runs.jsonl と snap/）",
        description=("質問を 1 問ずつ送り、サーバーのトレースファイルから、その問の行を探して写しを取る。\n"
                     "失敗（error イベント・[DONE] なし・トレースなど）と取り直し（vector_search が空・search_error）は、"
                     "待って送り直す。\n"
                     "設定の誤り（モデル・プロンプト・--max-results）は、送り直さずに終了コード 3 で止まる。"
                     "続けて失敗したら終了コード 2。どちらも、同じコマンドに --resume を付けて続きから送れる。"),
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ask.add_argument("--label", required=True, help="この実行の名前（例 step2）。ファイル名に使う")
    ask.add_argument("--ids", required=True, help="送る質問。q01-q03,q05 のような範囲とカンマの指定。all は q00 以外の全部")
    ask.add_argument("--repeat", type=int, default=1, help="全問を繰り返す回数（既定 1）")
    ask.add_argument("--server", action="append", metavar="NAME=URL",
                     help="送り先（NAME は A か B。繰り返し可）。既定は A=http://127.0.0.1:8001 だけ。2 つなら ABBA の順に送る")
    ask.add_argument("--traces", action="append", metavar="NAME=PATH",
                     help="サーバーのトレースファイル（繰り返し可）。既定は、各 open-quri の apps/demo-api/data/traces.jsonl")
    ask.add_argument("--interval", type=float, default=30, help="連続する送信の開始の間隔の最小値（秒。サーバーをまたいで数える。既定 30）")
    ask.add_argument("--retry-wait", type=float, default=60, help="失敗してから、送り直すまでの待ち（秒。既定 60）")
    ask.add_argument("--max-retries", type=int, default=3, help="1 回目に加えて送り直す回数の上限（既定 3）")
    ask.add_argument("--expect-model", default=EXPECTED_MODEL, help=f"トレースの model の期待値（既定 {EXPECTED_MODEL}。空文字なら確かめない）")
    ask.add_argument("--expect-prompt", action="append", metavar="[NAME=]HASH",
                     help="トレースの system_prompt_sha256 の期待値（繰り返し可。NAME= を省くと全サーバー）")
    ask.add_argument("--max-results", action="append", metavar="NAME=N", help="そのサーバーの、1 回の検索で返る件数の上限（繰り返し可）。超えたら止める")
    ask.add_argument("--resume", action="store_true", help="runs.jsonl で ok になっている送信を飛ばす")
    ask.add_argument("--dry-run", action="store_true", help="送る順の一覧だけを出して終わる")
    ask.add_argument("--questions", type=Path, default=HERE / "questions.jsonl", help="質問ファイル（既定は runs.py と同じ場所の questions.jsonl）")
    ask.add_argument("--health-wait", type=float, default=120, help="失敗のあと、/health が戻るのを待つ長さ（秒。既定 120）")
    ask.set_defaults(func=cmd_ask)

    export = commands.add_parser("export", help="写しを、チャットに貼れる短い形（label_partNofM.txt）に書き出す")
    export.add_argument("--label", required=True, help="label（カンマで複数）")
    export.add_argument("--max-records", type=int, default=8, help="1 ファイルに入れる件数の上限（既定 8）")
    export.add_argument("--max-chars", type=int, default=10000, help="1 ファイルに入れるレコードの行の字数の合計の上限（既定 10000）")
    export.add_argument("--out-dir", type=Path, default=None, help="書き出す先のディレクトリ（既定は LEC09_OUT）")
    export.set_defaults(func=cmd_export)

    summary = commands.add_parser("summary", help="件数・秒数・トークン・検索の回数などを数える")
    summary.add_argument("--label", required=True, help="label（カンマで複数）")
    summary.set_defaults(func=cmd_summary)

    ingest = commands.add_parser("ingest", help="チャットに貼られた文（export の出力）を検証し、資料名・ページを補って results/ に書く（手元の Mac 用）")
    ingest.add_argument("paste", nargs="+", type=Path, metavar="PASTE", help="貼られた文を保存したファイル（複数のパートがつながっていてもよい）")
    ingest.add_argument("--questions", type=Path, default=HERE / "questions.jsonl", help="質問ファイル（既定は runs.py と同じ場所の questions.jsonl）")
    ingest.add_argument("--index-zip", type=Path, default=ROOT / "notebooks/aie-index-gemini.zip", help="索引の zip（既定は notebooks/aie-index-gemini.zip）")
    ingest.add_argument("--out", type=Path, default=None,
                        help="書く先のファイル（既定は runs.py と同じ場所の results/<label>.jsonl）。ディレクトリなら <label>.jsonl を書く")
    ingest.set_defaults(func=cmd_ingest)
    return parser


def main(argv: list[str] | None = None, clock=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args, clock or Clock())
    except Stop as stop:
        say(stop.message)
        return stop.code
    except KeyboardInterrupt:
        say("中断しました。同じコマンドに --resume を付けると、続きから送れます" if args.command == "ask" else "中断しました")
        return 130


if __name__ == "__main__":
    sys.exit(main())
