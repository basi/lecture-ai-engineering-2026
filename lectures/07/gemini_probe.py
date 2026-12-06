#!/usr/bin/env python3
"""第7回 発展1: Gemini API に 5 通りの要求を送り、返ってくるものを表示する。

標準ライブラリだけで動く。環境変数 GEMINI_API_KEY（Codespaces の secret）が要る。
Lambda を Gemini API につなぐ前に、送る内容と、成功・失敗のときに返る内容を確かめるためのもの。

  ok_default   最小の要求（桃太郎の話を 3 行で）
  ok_minimal   上と同じ要求に、思考の指定（thinkingLevel）を minimal にして足す
  bad_role     会話の役割に assistant を使う（Gemini の役割は user と model）
  bad_model    存在しないモデル名
  bad_key      無効な API キー

bad_ で始まる 3 つは、失敗するのが正しい（何が返るかを見るのが目的）。
そのため、失敗しても終了コードは 0。終了コード 1 は、GEMINI_API_KEY がないときだけ。

使い方（Codespaces の simplechat/terraform で）:
    python3 ../../lectures/07/gemini_probe.py 2>&1 | mask
    python3 ../../lectures/07/gemini_probe.py --model gemini-3.5-flash-lite --sleep 4

表示する文字列は、すべて伏せ字を通す。API キーの値は、どこにも表示しない。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
DEFAULT_MODEL = "gemini-3.5-flash-lite"
MISSING_MODEL = "gemini-0.0-no-such-model"
INVALID_KEY = "AIzaInvalidKeyForTesting0000000000000000"
TIMEOUT_SECONDS = 30
QUESTION = "桃太郎の話を3行で教えて"
ANSWER_CHARS = 60      # 回答の先頭を、何字まで出すか
MESSAGE_CHARS = 200    # error.message を、何字まで出すか
USAGE_KEYS = ("promptTokenCount", "candidatesTokenCount", "thoughtsTokenCount", "totalTokenCount")

# 伏せ字は、ask.py の mask() をそのまま使う（同じディレクトリ）。
# import できないときは、同じ規則を持つ（ask.py の MASK_RULES と同じ。どちらかを直したら、もう一方も直す）
try:
    from ask import mask
except Exception:  # ask.py がない・壊れている、など。ここで止めない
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


# ---------------------------------------------------------------------------
# 送る要求
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Probe:
    """送る要求 1 通り。"""

    name: str
    model: str
    key: str
    body: dict


def build_probes(model: str, key: str) -> list[Probe]:
    """送る 5 通りの要求を、送る順に返す。"""
    plain = {"contents": [{"role": "user", "parts": [{"text": QUESTION}]}]}
    minimal = {**plain, "generationConfig": {"thinkingConfig": {"thinkingLevel": "minimal"}}}
    wrong_role = {
        "contents": [
            {"role": "user", "parts": [{"text": "こんにちは"}]},
            {"role": "assistant", "parts": [{"text": "こんにちは！"}]},  # Gemini の役割は model
            {"role": "user", "parts": [{"text": QUESTION}]},
        ]
    }
    return [
        Probe("ok_default", model, key, plain),
        Probe("ok_minimal", model, key, minimal),
        Probe("bad_role", model, key, wrong_role),
        Probe("bad_model", MISSING_MODEL, key, plain),
        Probe("bad_key", model, INVALID_KEY, plain),
    ]


# ---------------------------------------------------------------------------
# 送信
# ---------------------------------------------------------------------------


@dataclass
class Outcome:
    """1 回の送信の結果。"""

    status: int | None   # HTTP の状態コード。通信できなかったときは None
    elapsed: float       # 経過秒
    data: dict | None    # 本文を JSON のオブジェクトとして読めたとき
    raw: str             # 本文の文字列
    problem: str | None  # 通信できなかった理由


def parse_object(raw: str) -> dict | None:
    """本文を JSON のオブジェクトとして読む。読めなければ None。"""
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return None
    return parsed if isinstance(parsed, dict) else None


def send(model: str, key: str, body: dict) -> Outcome:
    """generateContent に 1 回 POST する。通信エラーでも止まらず、Outcome を返す。"""
    url = f"{API_BASE}/{urllib.parse.quote(model, safe='')}:generateContent"
    request = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"x-goog-api-key": key, "Content-Type": "application/json"},
        method="POST",
    )
    status: int | None = None
    raw = ""
    problem: str | None = None
    started = time.monotonic()
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            status = response.status
            raw = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as error:  # 400・404・429 など。理由は本文に入っている
        status = error.code
        try:
            raw = error.read().decode("utf-8", errors="replace")
        except OSError:
            raw = ""
    except urllib.error.URLError as error:
        problem = f"接続できませんでした（{error.reason}）"
    except OSError as error:  # タイムアウトなど
        problem = f"通信に失敗しました（{error}）"
    elapsed = time.monotonic() - started
    return Outcome(status, elapsed, parse_object(raw), raw, problem)


# ---------------------------------------------------------------------------
# 表示
# ---------------------------------------------------------------------------


def one_line(text: str, limit: int) -> str:
    """改行を ⏎ に置き換え、limit 字までにする（切ったら … を付ける）。"""
    flat = text.replace("\r\n", "⏎").replace("\n", "⏎").replace("\r", "⏎")
    return flat if len(flat) <= limit else flat[:limit] + "…"


def answer_text(candidate: dict) -> str:
    """回答の本文。考え中の部分（thought）は除いて、text をつなぐ。"""
    content = candidate.get("content")
    parts = content.get("parts") if isinstance(content, dict) else None
    if not isinstance(parts, list):
        return ""
    return "".join(
        part["text"]
        for part in parts
        if isinstance(part, dict) and isinstance(part.get("text"), str) and not part.get("thought")
    )


def is_success(outcome: Outcome) -> bool:
    """2xx で、本文が JSON のオブジェクトなら、成功。"""
    return outcome.status is not None and 200 <= outcome.status < 300 and outcome.data is not None


def show_success(data: dict, say) -> None:
    """成功のとき: finishReason・回答の先頭・usageMetadata・modelVersion。"""
    candidates = data.get("candidates")
    first = candidates[0] if isinstance(candidates, list) and candidates else None
    candidate = first if isinstance(first, dict) else {}
    usage = data.get("usageMetadata")
    usage = usage if isinstance(usage, dict) else {}
    text = answer_text(candidate)
    say(f"  finishReason: {candidate.get('finishReason', '-')}")
    say(f"  回答の先頭: {one_line(text, ANSWER_CHARS) if text else '-'}")
    say("  usageMetadata: " + " ".join(f"{key}={usage.get(key, '-')}" for key in USAGE_KEYS))
    say(f"  modelVersion: {data.get('modelVersion', '-')}")


def show_failure(outcome: Outcome, say) -> None:
    """失敗のとき: error.code・error.status・error.message と、details の reason。"""
    error = outcome.data.get("error") if outcome.data else None
    if not isinstance(error, dict):
        body = one_line(outcome.raw.strip(), MESSAGE_CHARS)
        say(f"  本文（先頭 {MESSAGE_CHARS} 字）: {body or '-'}")
        return
    say(f"  error.code: {error.get('code', '-')}")
    say(f"  error.status: {error.get('status', '-')}")
    say(f"  error.message: {one_line(str(error.get('message', '-')), MESSAGE_CHARS)}")
    details = error.get("details")
    reasons = [str(item["reason"]) for item in details if isinstance(item, dict) and item.get("reason")] \
        if isinstance(details, list) else []
    if reasons:
        say("  error.details の reason: " + ", ".join(reasons))


def show(index: int, total: int, name: str, outcome: Outcome, say) -> None:
    """1 件分を表示する（名前・HTTP の状態コード・経過秒、そして成功か失敗かで中身が変わる）。"""
    code = "-" if outcome.status is None else str(outcome.status)
    say(f"[{index}/{total}] {name}  HTTP {code}  {outcome.elapsed:.2f} 秒")
    if outcome.problem:
        say(f"  {outcome.problem}")
    elif is_success(outcome):
        show_success(outcome.data, say)
    else:
        show_failure(outcome, say)


def make_say(secret: str):
    """表示用の関数を作る。必ず mask を通す。API キーの値そのものも、形に関わらず伏せる。"""

    def say(text: str = "") -> None:
        if len(secret) >= 8:
            text = text.replace(secret, "<API_KEY>")
        print(mask(text), flush=True)

    return say


# ---------------------------------------------------------------------------
# 入り口
# ---------------------------------------------------------------------------


def non_negative_float(text: str) -> float:
    value = float(text)
    if value < 0:
        raise argparse.ArgumentTypeError("0 以上の数にしてください")
    return value


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Gemini API に 5 通りの要求を送り、結果を表示する（第7回 発展1）")
    parser.add_argument("--model", default=DEFAULT_MODEL, help=f"使うモデル（既定: {DEFAULT_MODEL}）")
    parser.add_argument("--sleep", type=non_negative_float, default=2.0,
                        help="要求の間に待つ秒数（既定: 2。無料枠の 1 分あたりの上限に当たらないようにする）")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    key = (os.environ.get("GEMINI_API_KEY") or "").strip()
    if not key:
        print("GEMINI_API_KEY がありません。Codespaces の secret に登録し、Codespace を再起動してください。",
              file=sys.stderr)
        return 1
    say = make_say(key)
    probes = build_probes(args.model, key)
    say(f"モデル: {args.model} / 要求 {len(probes)} 通り / 間隔 {args.sleep:g} 秒")
    results: list[tuple[str, Outcome]] = []
    for index, probe in enumerate(probes, start=1):
        if index > 1 and args.sleep > 0:
            time.sleep(args.sleep)
        outcome = send(probe.model, probe.key, probe.body)
        results.append((probe.name, outcome))
        show(index, len(probes), probe.name, outcome, say)
    say("")
    say("状態コード: " + "  ".join(
        f"{name}={'-' if outcome.status is None else outcome.status}" for name, outcome in results))
    return 0


if __name__ == "__main__":
    sys.exit(main())
