"""第9回 宿題の道具 runs.py のテスト（標準ライブラリの unittest だけ。API キーも本物の open-quri も使わない）。

    python3 -m unittest lectures/09/test_runs.py -v     # リポジトリの一番上で

通信は、127.0.0.1 の一時ポート（0 番）で動く偽の demo-api だけ。ファイルはすべて一時ディレクトリに作る。
質問ファイル（questions.jsonl）は読まず、テストの中で小さなものを作って --questions で渡す。
待つ・時刻を読む関数は偽の時計に差し替えるので、待たずに流れる。
runs.py が決める OUT（結果の置き場所）は、mock.patch.object で一時ディレクトリに差し替える。
"""

import atexit
import contextlib
import hashlib
import http.server
import importlib.util
import io
import json
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import uuid
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

# lectures/09 はパッケージではないので、ファイルの場所から読み込む。
# 読み込む前に、結果の置き場所と open-quri の場所を、環境変数で一時ディレクトリに向ける
# （各テストは、さらに mock.patch.object で自分用の一時ディレクトリに差し替える。差し替え漏れがあっても /workspaces を触らない）
RUNS_PATH = Path(__file__).resolve().with_name("runs.py")
SANDBOX = Path(tempfile.mkdtemp(prefix="lec09-sandbox-"))
atexit.register(shutil.rmtree, SANDBOX, True)
os.environ.update({"LEC09_OUT": str(SANDBOX / "out"), "OPENQURI_DIR": str(SANDBOX / "open-quri"),
                   "OPENQURI_B_DIR": str(SANDBOX / "open-quri-b")})


def load_runs(name="lec09_runs"):
    """runs.py を、ファイルの場所から読み込む。呼ぶたびに、新しいモジュールができる。"""
    module_spec = importlib.util.spec_from_file_location(name, RUNS_PATH)
    module = importlib.util.module_from_spec(module_spec)
    sys.modules[name] = module
    module_spec.loader.exec_module(module)
    return module


runs = load_runs()

MODEL = "gemini-3.5-flash-lite"
PROMPT_OLD = "e8bc154203bc"
PROMPT_NEW = "657aa0594389"
EXCERPT = "【教材の本文】受講生だけが読める文章 "  # トレースの excerpt。どの出力にも出てはいけない（番号を後ろに付けて使う）
INDEX_CONTENT = "【索引の本文】blocks.content の文章 "  # 索引の content。ingest の出力に出てはいけない

QUESTIONS = {
    "q00": "動作確認です。第1回の資料の題名を教えてください。",
    "q01": "第1回で説明された、AI エンジニアリングの 5 つの工程は？",
    "q02": "宿題の締切はいつまでですか。",
    "q03": "演習用のブランチを作り直したいときのコマンドは？",
    "q04": "第3回と第5回の演習の違いは？",
    "q05": "どの場合に宿題が完了になりますか。",
}
BLOCKS = [f"{n:08x}-0000-4000-8000-{n:012x}" for n in range(1, 9)]
TWIN_1 = "deadbeef-0000-4000-8000-000000000001"  # 先頭 8 字が同じ 2 つの block（候補が複数になる）
TWIN_2 = "deadbeef-1111-4000-8000-000000000002"
GHOST = "feedface-0000-4000-8000-000000000003"   # 索引に無い block


# ---------------------------------------------------------------- 部品
class FakeClock:
    """待たずに流すための偽の時計。sleep は、時間を進めて記録するだけ。"""

    def __init__(self):
        self.t = 1000.0
        self.sleeps = []

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.t += seconds

    def monotonic(self):
        return self.t

    def now(self):
        return datetime(2026, 12, 18, 21, 0, 0, tzinfo=timezone(timedelta(hours=9))) + timedelta(seconds=self.t - 1000)


def run_main(argv, clock=None):
    """runs.main を、標準出力を捕まえて流す。(終了コード, 標準出力) を返す。"""
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = runs.main(argv, clock or FakeClock())
    return code, out.getvalue()


def read_jsonl_file(path):
    """テスト側の JSONL の読み込み（runs.read_jsonl とは別に書く）。ファイルが無ければ空。"""
    path = Path(path)
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").split("\n") if line.strip()]


def all_text(root):
    """root の下のすべてのファイルの中身をつなぐ（教材の本文が混ざっていないかを調べるのに使う）。"""
    return "\n".join(path.read_text(encoding="utf-8") for path in sorted(Path(root).rglob("*")) if path.is_file())


def qhash(question):
    return hashlib.sha256(question.encode("utf-8")).hexdigest()[:8]


def write_questions(path, questions=None):
    questions = QUESTIONS if questions is None else questions
    Path(path).write_text("".join(json.dumps({"id": qid, "question": text}, ensure_ascii=False) + "\n"
                                  for qid, text in questions.items()), encoding="utf-8")


def make_tool_calls(keyword=2, vector=1):
    """トレースの tool_calls。keyword_search と vector_search の結果の件数を指定する。excerpt（教材の本文）つき。"""
    calls = []
    for name, count, source in (("keyword_search", keyword, "keyword"), ("vector_search", vector, "vector")):
        results = [{"block_id": BLOCKS[(i + (0 if source == "keyword" else 2)) % len(BLOCKS)],
                    "title": f"第{i + 1}回 資料", "retrieval_source": source,
                    "score": [1.0, 0.5, 0.25, 0.125][i % 4] if source == "keyword" else 0.8312,
                    "visible": i != 1 or source != "keyword", "excerpt": f"{EXCERPT}{source}{i}"} for i in range(count)]
        calls.append({"name": name, "args": {"query": "検索語" if source == "keyword" else "意味検索"}, "results": results})
    return calls


def make_trace_row(thread_id, question, **override):
    """open-quri のトレースの 1 行（excerpt つき）。override で、トップのキーを差し替える。"""
    answer = override.pop("answer", f"回答です。{question}")
    row = {
        "ts": "2026-12-18T12:00:00+00:00", "thread_id": thread_id, "sequence_id": 1, "question": question,
        "versions": {"model": MODEL, "system_prompt_sha256": PROMPT_OLD, "index": {"embedding_model": "gemini-embedding-001"}},
        "tool_calls": make_tool_calls(),
        "answer_basis": {"declared": True, "answer_type": "grounded", "declared_ids": [BLOCKS[0], BLOCKS[1]],
                         "accepted_ids": [BLOCKS[0]], "rejected": [{"id": BLOCKS[1], "reason": "not_visible"}]},
        "citations": [{"block_id": BLOCKS[0], "title": "第1回 資料"}],
        "answer": answer, "answer_chars": len(answer), "elapsed_s": 5.234,
        "usage": {"input_tokens": 1234, "output_tokens": 56},
    }
    row.update(override)
    return row


def make_snap(label, qid, trial, server, **override):
    """snap の 1 行。本物の snap には excerpt は無いが、書き出しが excerpt を拾わないことを確かめるため、あえて残す。"""
    thread_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{label}/{qid}/{trial}/{server}"))
    snap = {"label": label, "qid": qid, "trial": trial, "server": server, "qh": qhash(QUESTIONS[qid])}
    snap.update(make_trace_row(thread_id, QUESTIONS[qid], **override))
    return snap


def write_snaps(out, label, snaps):
    path = Path(out) / "snap" / f"{label}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(snap, ensure_ascii=False) + "\n" for snap in snaps), encoding="utf-8")


def dead_url():
    """どこも待っていない 127.0.0.1 のポート（繋ぐとすぐ拒否される）。"""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return f"http://127.0.0.1:{sock.getsockname()[1]}"


def part_text(label, index, total, records):
    """export の 1 パート分の文を、テスト側で組み立てる（runs.py の書き出しとは別に書いた、期待する形）。"""
    lines = [json.dumps(record, ensure_ascii=False, separators=(",", ":")) for record in records]
    chars = sum(len(record["a"]) for record in records)
    sha = hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()[:12]
    where = f"label={label} part={index}/{total}"
    return "\n".join([f"# lec09 export {where} records={len(records)}", *lines,
                      f"# END {where} records={len(records)} chars={chars} sha={sha}"]) + "\n"


class FakeQuri:
    """open-quri の demo-api の代わり。/health と POST /v1/chat（SSE）に答える。

    成功したときは、[DONE] を返す前に、トレースファイルへその問の行（excerpt つき）を足す。
    script は、POST が来るたびのふるまいのリスト（足りなくなったら最後の 1 つを使い続ける）。要素は辞書で、
      kind: ok（既定）/ error_event / no_done / http_500 / no_trace / hang（seconds 秒、何も返さない）
      trace: トレースの行に上書きするキー
      linger: chunked=True のとき、[DONE] のあと、ストリームを終えずに待つ秒数（本物の demo-api のように、接続を保つ）
    chunked=True なら、HTTP/1.1 のチャンク転送で SSE を返す。
    """

    def __init__(self, trace_path, script=None, name="A", chunked=False):
        self.trace_path = Path(trace_path)
        self.script = script or [{}]
        self.name = name
        self.chunked = chunked
        self.posts = []           # POST /v1/chat で受け取った本文
        self.health_status = 200
        quri = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1" if chunked else "HTTP/1.0"

            def log_message(self, *args):
                pass

            def do_GET(self):
                body = b'{"status":"ok"}'
                self.send_response(quri.health_status if self.path == "/health" else 404)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
                quri.posts.append(body)
                quri.respond(self, body, quri.script[min(len(quri.posts) - 1, len(quri.script) - 1)])

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        self.thread = threading.Thread(target=self.httpd.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        self.thread.start()

    def respond(self, handler, body, step):
        kind = step.get("kind", "ok")
        if kind == "http_500":
            handler.send_error(500)
            return
        if kind == "hang":
            time.sleep(step.get("seconds", 1.0))
            return
        thread_id = str(uuid.uuid4())
        events = [{"type": "data-thread", "data": {"threadId": thread_id}}, {"type": "unknown-event", "x": 1}]
        if kind == "error_event":
            events += [{"type": "error", "errorCode": "generation_failed"}, {"type": "finish", "finishReason": "error"}]
        else:
            events += [{"type": "text-delta", "delta": "回答の"}, {"type": "text-delta", "delta": "つづき"},
                       {"type": "finish", "finishReason": "stop"}]
            if kind != "no_trace":
                row = make_trace_row(thread_id, body["message"], answer=f"{self.name} の回答: {body['message']}",
                                     **step.get("trace", {}))
                with self.trace_path.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")
        handler.send_response(200)
        handler.send_header("Content-Type", "text/event-stream")
        if self.chunked:
            handler.send_header("Transfer-Encoding", "chunked")
        handler.end_headers()
        pieces = [f"data: {json.dumps(event, ensure_ascii=False)}\n\n".encode("utf-8") for event in events]
        if kind != "no_done":
            pieces.append(b"data: [DONE]\n\n")
        try:
            for piece in pieces:
                handler.wfile.write(f"{len(piece):x}\r\n".encode() + piece + b"\r\n" if self.chunked else piece)
                handler.wfile.flush()
            if self.chunked:
                time.sleep(step.get("linger", 0))
                handler.wfile.write(b"0\r\n\r\n")
                handler.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass  # 読む側が [DONE] で読み終えて、先に閉じた

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=5)


class TempDirCase(unittest.TestCase):
    """一時ディレクトリを用意し、runs.OUT をその中に差し替える。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="lec09-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.out = self.tmp / "out"
        self.enterContext(mock.patch.object(runs, "OUT", self.out))
        self.enterContext(mock.patch.object(runs, "CHAT_TIMEOUT", 20))  # 偽のサーバーが応答しなくても、5 分ぶら下がらない
        self.questions = self.tmp / "questions.jsonl"
        write_questions(self.questions)
        self.clock = FakeClock()


# ---------------------------------------------------------------- 1. SSE の読み取り
class SseTests(unittest.TestCase):
    def test_normal_stream(self):
        lines = [
            'data: {"type":"data-thread","data":{"threadId":"thr-1"}}', "",
            'data: {"type":"text-delta","delta":"こんにちは"}', "",
            'data: {"type":"text-delta","delta":"、世界"}', "",
            'data: {"type":"finish","finishReason":"stop"}', "",
            "data: [DONE]", "",
        ]
        result = runs.parse_sse(lines)
        self.assertEqual(result, {"thread_id": "thr-1", "text": "こんにちは、世界", "error": None, "finish": "stop", "done": True})

    def test_error_event(self):
        lines = ['data: {"type":"data-thread","data":{"threadId":"thr-2"}}',
                 'data: {"type":"error","errorCode":"generation_failed"}',
                 'data: {"type":"finish","reason":"error"}', "data: [DONE]"]
        result = runs.parse_sse(lines)
        self.assertEqual(result["error"], "generation_failed")
        self.assertEqual(result["finish"], "error")  # finishReason が無ければ reason を読む
        self.assertTrue(result["done"])
        self.assertEqual(runs.sse_failure(result), "error_event:generation_failed")

    def test_missing_done(self):
        result = runs.parse_sse(['data: {"type":"data-thread","data":{"threadId":"thr-3"}}',
                                 'data: {"type":"text-delta","delta":"途中"}'])
        self.assertFalse(result["done"])
        self.assertEqual(runs.sse_failure(result), "no_done")

    def test_missing_thread_id(self):
        result = runs.parse_sse(['data: {"type":"text-delta","delta":"本文"}', "data: [DONE]"])
        self.assertEqual(runs.sse_failure(result), "no_thread_id")

    def test_finish_error_without_error_event(self):
        result = runs.parse_sse(['data: {"type":"data-thread","data":{"threadId":"t"}}',
                                 'data: {"type":"finish","finishReason":"error"}', "data: [DONE]"])
        self.assertEqual(runs.sse_failure(result), "finish_error")

    def test_ignores_unknown_events_and_broken_lines(self):
        lines = [
            ": コメント行", "event: ping", "data: これは JSON ではない", "data: [1, 2, 3]", 'data: {"type":"tool-input-start"}',
            'data: {"type":"data-thread","data":{"threadId":"thr-4"}}',
            'data: {"type":"text-delta","delta":123}',       # delta が文字列でないものは読み飛ばす
            'data:{"type":"text-delta","delta":"空白なし"}',    # data: のあとの空白が無くても読める
            'data: {"type":"text-delta","delta":"つづき"}',
            'data: {broken', "data: [DONE]",
        ]
        result = runs.parse_sse(lines)
        self.assertEqual((result["thread_id"], result["text"], result["done"]), ("thr-4", "空白なしつづき", True))
        self.assertIsNone(runs.sse_failure(result))

    def test_bytes_lines_with_crlf_and_stops_at_done(self):
        lines = [b'data: {"type":"data-thread","data":{"threadId":"thr-5"}}\r\n', b"\r\n", b"data: [DONE]\r\n",
                 'data: {"type":"text-delta","delta":"DONE のあと"}\r\n'.encode("utf-8")]
        result = runs.parse_sse(lines)
        self.assertEqual((result["thread_id"], result["text"], result["done"]), ("thr-5", "", True))


# ---------------------------------------------------------------- 2. ids の解析
class ParseIdsTests(unittest.TestCase):
    def test_range_and_comma(self):
        self.assertEqual(runs.parse_ids("q01-q03,q05", QUESTIONS), ["q01", "q02", "q03", "q05"])

    def test_all_excludes_q00(self):
        self.assertEqual(runs.parse_ids("all", QUESTIONS), ["q01", "q02", "q03", "q04", "q05"])

    def test_q00_when_named(self):
        self.assertEqual(runs.parse_ids("q00-q01", QUESTIONS), ["q00", "q01"])

    def test_duplicates_are_dropped_keeping_order(self):
        self.assertEqual(runs.parse_ids("q03,q01-q03,q01", QUESTIONS), ["q03", "q01", "q02"])

    def test_unknown_id(self):
        with self.assertRaises(runs.UsageError) as caught:
            runs.parse_ids("q01,q99", QUESTIONS)
        self.assertEqual(caught.exception.code, 1)
        self.assertIn("q99", caught.exception.message)

    def test_range_with_unknown_member_or_wrong_order(self):
        for spec_ in ("q04-q07", "q03-q01", "q01-x03", "q1-q99999999"):
            with self.subTest(spec=spec_), self.assertRaises(runs.UsageError):
                runs.parse_ids(spec_, QUESTIONS)

    def test_main_returns_1_for_unknown_id_before_any_network(self):
        code, out = run_main(["ask", "--label", "t1", "--ids", "q01,q42", "--questions", str(self.make_questions())])
        self.assertEqual(code, 1)
        self.assertIn("知らない id", out)

    def make_questions(self):
        tmp = Path(tempfile.mkdtemp(prefix="lec09-test-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        write_questions(tmp / "questions.jsonl")
        return tmp / "questions.jsonl"


# ---------------------------------------------------------------- 3. 送る順
class OrderTests(TempDirCase):
    def test_single_server_keeps_pair_order(self):
        order = runs.build_order(["q01", "q02"], 2, ["A"])
        self.assertEqual(order, [(1, "q01", "A"), (1, "q02", "A"), (2, "q01", "A"), (2, "q02", "A")])

    def test_two_servers_abba(self):
        order = runs.build_order(["q01", "q02", "q03", "q04"], 1, ["A", "B"])
        self.assertEqual([(qid, name) for _, qid, name in order],
                         [("q01", "A"), ("q01", "B"), ("q02", "B"), ("q02", "A"),
                          ("q03", "A"), ("q03", "B"), ("q04", "B"), ("q04", "A")])

    def test_two_servers_repeat_alternates_per_question(self):
        order = runs.build_order(["q01", "q02"], 3, ["A", "B"])
        firsts = {}  # (trial, qid) → 先に送ったサーバー
        for trial, qid, name in order:
            firsts.setdefault((trial, qid), name)
        self.assertEqual(sum(1 for name in firsts.values() if name == "A"), 3)
        self.assertEqual(sum(1 for name in firsts.values() if name == "B"), 3)
        for qid in ("q01", "q02"):  # 同じ問の先頭は、試行ごとに入れ替わる
            self.assertEqual([firsts[(trial, qid)] for trial in (1, 2, 3)].count("A") in (1, 2), True)
            self.assertNotEqual(firsts[(1, qid)], firsts[(2, qid)])
            self.assertNotEqual(firsts[(2, qid)], firsts[(3, qid)])
        self.assertEqual(len(order), 12)

    def test_dry_run_lists_the_order_without_network_or_files(self):
        code, out = run_main(["ask", "--label", "t1", "--ids", "q01-q02", "--questions", str(self.questions),
                              "--server", "B=http://127.0.0.1:1", "--server", "A=http://127.0.0.1:2", "--dry-run"])
        self.assertEqual(code, 0)
        self.assertEqual(out.strip().split("\n"), ["[1/4] q01 t1 A", "[2/4] q01 t1 B", "[3/4] q02 t1 B", "[4/4] q02 t1 A"])
        self.assertFalse(self.out.exists())

    def test_dry_run_marks_done_with_resume(self):
        runs.append_jsonl(self.out / "runs.jsonl", {"label": "t1", "qid": "q01", "trial": 1, "server": "A", "status": "ok"})
        runs.append_jsonl(self.out / "runs.jsonl", {"label": "other", "qid": "q02", "trial": 1, "server": "A", "status": "ok"})
        code, out = run_main(["ask", "--label", "t1", "--ids", "q01-q02", "--questions", str(self.questions), "--dry-run", "--resume"])
        self.assertEqual(code, 0)
        lines = out.strip().split("\n")
        self.assertIn("済み", lines[0])
        self.assertNotIn("済み", lines[1])

    def test_server_options_are_validated(self):
        for argv in (["C=http://x"], ["A=http://127.0.0.1:1", "A=http://127.0.0.1:2"], ["A=ftp://x"], ["A"]):
            with self.subTest(argv=argv), self.assertRaises(runs.UsageError):
                runs.parse_servers(argv)
        self.assertEqual(runs.parse_servers(["B=http://h:2/", "A=http://h:1"]), {"A": "http://h:1", "B": "http://h:2"})
        self.assertEqual(runs.parse_servers(None), {"A": "http://127.0.0.1:8001"})


# ---------------------------------------------------------------- 4. 偽のサーバーに送る
class AskTests(TempDirCase):
    def setUp(self):
        super().setUp()
        self.servers = {}

    def server(self, name="A", script=None):
        quri = FakeQuri(self.tmp / f"traces_{name}.jsonl", script, name)
        self.addCleanup(quri.close)
        self.servers[name] = quri
        return quri

    def ask(self, *extra, ids="q01", label="t1", clock=None):
        argv = ["ask", "--label", label, "--ids", ids, "--questions", str(self.questions),
                "--interval", "0", "--retry-wait", "0", "--health-wait", "1"]
        for name, quri in self.servers.items():
            argv += ["--server", f"{name}={quri.url}", "--traces", f"{name}={quri.trace_path}"]
        return run_main(argv + list(extra), clock or self.clock)

    def rows(self):
        return read_jsonl_file(self.out / "runs.jsonl")

    def snaps(self, label="t1"):
        return read_jsonl_file(self.out / "snap" / f"{label}.jsonl")

    def test_success_writes_runs_and_snap_without_excerpt(self):
        quri = self.server()
        code, out = self.ask()
        self.assertEqual(code, 0, out)
        self.assertEqual(len(quri.posts), 1)
        self.assertEqual(set(quri.posts[0]), {"message", "request_token"})  # thread_id は付けない
        self.assertEqual(quri.posts[0]["message"], QUESTIONS["q01"])
        uuid.UUID(quri.posts[0]["request_token"])
        (row,) = self.rows()
        self.assertEqual(set(row), {"label", "qid", "trial", "server", "url", "traces", "seq", "attempt", "status", "reason",
                                    "thread_id", "sent_at", "client_s", "qh"})
        self.assertEqual((row["label"], row["qid"], row["trial"], row["server"], row["seq"], row["attempt"], row["status"], row["reason"]),
                         ("t1", "q01", 1, "A", 1, 1, "ok", None))
        self.assertEqual((row["url"], row["traces"], row["qh"]), (quri.url, str(quri.trace_path), qhash(QUESTIONS["q01"])))
        self.assertRegex(row["sent_at"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d")
        (snap,) = self.snaps()
        self.assertEqual((snap["label"], snap["qid"], snap["trial"], snap["server"]), ("t1", "q01", 1, "A"))
        self.assertEqual(snap["thread_id"], row["thread_id"])
        self.assertEqual(snap["usage"], {"input_tokens": 1234, "output_tokens": 56})
        self.assertEqual(snap["tool_calls"][0]["results"][0]["title"], "第1回 資料")  # excerpt 以外は残る
        self.assertNotIn("excerpt", json.dumps(snap, ensure_ascii=False))
        self.assertNotIn(EXCERPT, all_text(self.out))
        self.assertNotIn(EXCERPT, out)
        self.assertIn(EXCERPT, quri.trace_path.read_text(encoding="utf-8"))  # 偽のサーバーのトレースには、確かに入っている

    def test_status_line(self):
        self.server()
        _, out = self.ask()
        self.assertRegex(out, r"(?m)^\[1/1\] q01 t1 A ok \d+\.\ds in=1234 out=56 calls=2 basis=grounded\(1/2\) prompt=e8bc154203bc$")
        self.assertIn("完了: ok 1 / error 0 / discarded 0", out)
        self.assertIn("python3 runs.py export --label t1", out)

    def test_error_event_then_success(self):
        quri = self.server(script=[{"kind": "error_event"}, {}])
        code, out = self.ask("--retry-wait", "7")
        self.assertEqual(code, 0, out)
        self.assertEqual(len(quri.posts), 2)
        self.assertEqual([(r["status"], r["reason"], r["attempt"]) for r in self.rows()],
                         [("error", "error_event:generation_failed", 1), ("ok", None, 2)])
        self.assertEqual(len(self.snaps()), 1)
        self.assertIn(7, self.clock.sleeps)
        self.assertRegex(out, r"(?m)^\[1/1\] q01 t1 A error 1/4 回目 reason=error_event:generation_failed .* 7 秒待ってやり直します$")
        self.assertIn("完了: ok 1 / error 1 / discarded 0", out)
        self.assertEqual(len({r["thread_id"] for r in self.rows()}), 2)  # 取り直しは、新しいスレッド

    def test_empty_vector_search_is_discarded_then_success(self):
        empty = {"trace": {"tool_calls": make_tool_calls(keyword=2, vector=0)}}
        self.server(script=[empty, {}])
        code, out = self.ask()
        self.assertEqual(code, 0, out)
        self.assertEqual([(r["status"], r["reason"]) for r in self.rows()], [("discarded", "vector_search_empty"), ("ok", None)])
        self.assertEqual(len(self.snaps()), 1)  # 取り直しの写しは残さない
        self.assertIn("完了: ok 1 / error 0 / discarded 1", out)

    def test_search_error_is_discarded(self):
        bad = {"trace": {"answer_basis": {"declared": True, "answer_type": "search_error", "declared_ids": [], "accepted_ids": []}}}
        self.server(script=[bad, {}])
        self.ask()
        self.assertEqual([(r["status"], r["reason"]) for r in self.rows()], [("discarded", "search_error"), ("ok", None)])

    def test_http_error_and_missing_done_are_errors(self):
        self.server(script=[{"kind": "http_500"}, {"kind": "no_done"}, {}])
        code, _ = self.ask()
        self.assertEqual(code, 0)
        self.assertEqual([(r["status"], r["reason"]) for r in self.rows()], [("error", "http_500"), ("error", "no_done"), ("ok", None)])

    def test_chunked_keep_alive_stream_returns_at_done_without_waiting_for_the_end(self):
        quri = FakeQuri(self.tmp / "traces_A.jsonl", [{"linger": 3.0}], "A", chunked=True)  # 本物の demo-api のように、接続を保つ
        self.addCleanup(quri.close)
        self.servers["A"] = quri
        started = time.monotonic()
        code, out = self.ask()
        self.assertEqual(code, 0, out)
        self.assertLess(time.monotonic() - started, 2.0)  # ストリームの終わり（3 秒後）を待たない
        self.assertEqual(len(self.snaps()), 1)

    def test_timeout_is_an_error(self):
        self.server(script=[{"kind": "hang", "seconds": 1.0}])
        with mock.patch.object(runs, "CHAT_TIMEOUT", 0.3):
            code, out = self.ask("--max-retries", "0")
        self.assertEqual(code, 2)
        self.assertEqual([(r["status"], r["reason"]) for r in self.rows()], [("error", "timeout")])

    def test_missing_trace_row_is_retried_one_second_apart(self):
        quri = self.server(script=[{"kind": "no_trace"}])
        code, out = self.ask("--max-retries", "0")
        self.assertEqual(code, 2)
        self.assertEqual(len(quri.posts), 1)
        self.assertEqual(self.rows()[0]["reason"], "trace_missing")  # reason は固定の文字列。補足は画面だけ
        self.assertEqual(self.clock.sleeps, [1] * 5)  # 1 秒おきに 5 回まで読み直す
        self.assertFalse(quri.trace_path.exists())
        self.assertIn("トレースファイルがありません", out)

    def test_wrong_model_stops_with_3(self):
        versions = {"model": "gemini-other", "system_prompt_sha256": PROMPT_OLD, "index": {}}
        quri = self.server(script=[{"trace": {"versions": versions}}])
        code, out = self.ask()
        self.assertEqual(code, 3)
        self.assertIn("モデルが期待と違います（got gemini-other / expected gemini-3.5-flash-lite）。.env と secret を確かめてください", out)
        self.assertEqual(len(quri.posts), 1)  # リトライしない
        self.assertEqual([(r["status"], r["reason"]) for r in self.rows()], [("error", "config:model")])
        self.assertEqual(self.snaps(), [])

    def test_empty_expect_model_skips_the_check(self):
        versions = {"model": "gemini-other", "system_prompt_sha256": PROMPT_OLD, "index": {}}
        self.server(script=[{"trace": {"versions": versions}}])
        code, _ = self.ask("--expect-model", "")
        self.assertEqual(code, 0)

    def test_wrong_prompt_stops_with_3(self):
        quri = self.server()
        code, out = self.ask("--expect-prompt", PROMPT_NEW)
        self.assertEqual(code, 3)
        self.assertIn(f"got {PROMPT_OLD}（変更前）", out)
        self.assertIn(f"expected {PROMPT_NEW}（STEP 3）", out)
        self.assertEqual(len(quri.posts), 1)
        self.assertEqual(self.rows()[0]["reason"], "config:prompt")

    def test_expect_prompt_per_server_and_bare(self):
        self.server("A")
        self.server("B", [{"trace": {"versions": {"model": MODEL, "system_prompt_sha256": PROMPT_NEW, "index": {}}}}])
        code, out = self.ask("--expect-prompt", f"A={PROMPT_OLD}", "--expect-prompt", f"B={PROMPT_NEW}")
        self.assertEqual(code, 0, out)
        self.assertEqual(len(self.snaps()), 2)
        # HASH だけを書くと全サーバーに適用される（B は STEP 3 のプロンプトなので止まる）
        code, out = self.ask("--expect-prompt", PROMPT_OLD, label="t2")
        self.assertEqual(code, 3)
        self.assertIn(f"got {PROMPT_NEW}（STEP 3）", out)

    def test_max_results_stops_with_3(self):
        self.server("A")
        quri_b = self.server("B", [{"trace": {"tool_calls": make_tool_calls(keyword=4, vector=1)}}])
        code, out = self.ask("--max-results", "B=3")
        self.assertEqual(code, 3)
        self.assertIn("パッチが効いていません", out)
        self.assertEqual(len(quri_b.posts), 1)
        self.assertEqual([(r["server"], r["status"], r["reason"]) for r in self.rows()],
                         [("A", "ok", None), ("B", "error", "config:max_results")])
        # 4 件を許す上限なら止まらない。A には上限が付かないので、A に 4 件返っても止まらない
        self.assertEqual(self.ask("--max-results", "B=4", label="t2")[0], 0)

    def test_retries_exhausted_exits_2(self):
        quri = self.server(script=[{"kind": "error_event"}])
        code, out = self.ask("--max-retries", "2")
        self.assertEqual(code, 2)
        self.assertEqual(len(quri.posts), 3)  # 1 回目 + 2 回
        self.assertEqual([r["status"] for r in self.rows()], ["error"] * 3)
        self.assertIn("続けて失敗しました。時間をおいて、同じコマンドに --resume を付けて流し直してください"
                      "（1 日の上限に当たったときは、日本時間 17 時以降）", out)
        self.assertEqual(self.snaps(), [])

    def test_default_max_retries_is_three(self):
        quri = self.server(script=[{"kind": "error_event"}])
        code, _ = self.ask()
        self.assertEqual(code, 2)
        self.assertEqual(len(quri.posts), 4)  # 1 回目に加えて 3 回まで、計 4 回

    def test_resume_skips_done_and_sends_only_the_rest(self):
        quri = self.server()
        self.assertEqual(self.ask(ids="q01-q02")[0], 0)
        self.assertEqual(len(quri.posts), 2)
        code, out = self.ask("--resume", ids="q01-q02")
        self.assertEqual(code, 0)
        self.assertEqual(len(quri.posts), 2)  # 2 回目の実行では、サーバーが呼ばれない
        self.assertIn("送るものがありません", out)
        code, out = self.ask("--resume", ids="q01-q03")
        self.assertEqual(code, 0)
        self.assertEqual([post["message"] for post in quri.posts][2:], [QUESTIONS["q03"]])
        self.assertIn("[3/3] q03 t1 A ok", out)  # 通し番号は、飛ばした分も数える
        self.assertEqual(len(self.snaps()), 3)

    def test_resume_does_not_skip_failed_or_other_labels(self):
        quri = self.server(script=[{"kind": "error_event"}, {"kind": "error_event"}, {}])
        self.assertEqual(self.ask("--max-retries", "1")[0], 2)  # error が 2 行だけ
        self.assertEqual(self.ask("--resume")[0], 0)            # error は飛ばさず、送り直す
        self.assertEqual(self.ask("--resume", label="other")[0], 0)  # 別の label の ok は飛ばさない
        self.assertEqual(len(quri.posts), 4)

    def test_two_servers_each_read_their_own_trace_file(self):
        a, b = self.server("A"), self.server("B")
        code, out = self.ask(ids="q01-q02")
        self.assertEqual(code, 0, out)
        self.assertEqual((len(a.posts), len(b.posts)), (2, 2))
        rows = self.rows()
        self.assertEqual([(r["qid"], r["server"]) for r in rows], [("q01", "A"), ("q01", "B"), ("q02", "B"), ("q02", "A")])
        self.assertEqual([r["seq"] for r in rows], [1, 2, 3, 4])
        for row in rows:
            quri = self.servers[row["server"]]
            self.assertEqual((row["url"], row["traces"]), (quri.url, str(quri.trace_path)))
        for snap in self.snaps():
            self.assertTrue(snap["answer"].startswith(f"{snap['server']} の回答"), snap["answer"])  # 取り違えがない
        self.assertEqual(len(read_jsonl_file(a.trace_path)), 2)
        self.assertEqual(len(read_jsonl_file(b.trace_path)), 2)

    def test_interval_is_counted_across_servers(self):
        self.server("A")
        self.server("B")
        self.ask("--interval", "30", ids="q01-q02")
        self.assertEqual(self.clock.sleeps, [30, 30, 30])  # 4 回の送信のあいだ。A→B でも間隔を空ける

    def test_unreachable_server_stops_with_1_before_sending(self):
        a = self.server("A")
        url = dead_url()
        argv = ["ask", "--label", "t1", "--ids", "q01", "--questions", str(self.questions), "--interval", "0",
                "--server", f"A={a.url}", "--server", f"B={url}"]
        code, out = run_main(argv, self.clock)
        self.assertEqual(code, 1)
        self.assertIn(f"サーバー B（{url}）に繋がりません", out)
        self.assertEqual(a.posts, [])
        self.assertFalse((self.out / "runs.jsonl").exists())

    def test_ctrl_c_exits_130_with_resume_hint(self):
        self.server()
        with mock.patch.object(runs, "post_chat", side_effect=KeyboardInterrupt):
            code, out = self.ask()
        self.assertEqual(code, 130)
        self.assertIn("中断しました。同じコマンドに --resume を付けると、続きから送れます", out)

    def test_wait_for_health_polls_every_five_seconds(self):
        clock = FakeClock()
        answers = iter([False, False, True])
        with mock.patch.object(runs, "health_ok", lambda url, timeout=3: next(answers)):
            self.assertTrue(runs.wait_for_health("http://x", clock, 120))
        self.assertEqual(clock.sleeps, [5, 5])
        clock = FakeClock()
        with mock.patch.object(runs, "health_ok", lambda url, timeout=3: False):
            self.assertFalse(runs.wait_for_health("http://x", clock, 12))
            self.assertFalse(runs.wait_for_health("http://x", clock, 0))
        self.assertEqual(clock.sleeps, [5, 5, 2])
        clock = FakeClock()
        with mock.patch.object(runs, "health_ok", lambda url, timeout=3: False):
            runs.wait_for_health("http://x", clock, 1)  # --health-wait 1 なら、1 秒だけ待つ
        self.assertEqual(clock.sleeps, [1])

    def test_server_that_is_not_200_is_unreachable_at_start(self):
        quri = self.server()
        quri.health_status = 503
        code, out = self.ask()
        self.assertEqual(code, 1)
        self.assertIn(f"サーバー A（{quri.url}）に繋がりません", out)
        self.assertEqual(quri.posts, [])

    def test_failure_waits_retry_wait_then_for_health_of_the_failed_server(self):
        self.server(script=[{"kind": "error_event"}, {}])
        # 1 回目の確認（最初）は通り、失敗のあとの 2 回の確認は 200 にならず（health-wait 1 秒で諦めて）、そのまま送り直す
        with mock.patch.object(runs, "health_ok", side_effect=[True, False, False]):
            code, out = self.ask("--retry-wait", "3")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.clock.sleeps, [3, 1])  # retry-wait の 3 秒のあと、health-wait 1 秒のあいだに 1 回待つ
        self.assertIn("200 になりません。そのまま送り直します", out)

    def test_repeat_sends_every_trial_and_resume_adds_only_the_new_one(self):
        quri = self.server()
        self.assertEqual(self.ask("--repeat", "2", ids="q01-q02")[0], 0)
        self.assertEqual([(r["trial"], r["qid"], r["seq"]) for r in self.rows()], [(1, "q01", 1), (1, "q02", 2), (2, "q01", 3), (2, "q02", 4)])
        self.assertEqual(self.ask("--repeat", "3", "--resume", ids="q01-q02")[0], 0)
        self.assertEqual([(r["trial"], r["qid"], r["seq"]) for r in self.rows()][4:], [(3, "q01", 5), (3, "q02", 6)])
        self.assertEqual(len(quri.posts), 6)
        self.assertEqual(len(self.snaps()), 6)

    def test_all_output_is_free_of_excerpt(self):
        self.server("A")
        self.server("B", [{"kind": "error_event"}, {}])
        _, out = self.ask(ids="q01-q02")
        self.assertNotIn(EXCERPT, out + all_text(self.out))


# ---------------------------------------------------------------- 5. export
class ExportTests(TempDirCase):
    def export(self, *extra, label="step2"):
        return run_main(["export", "--label", label, "--out-dir", str(self.out / "paste"), *extra], self.clock)

    def parts(self, label="step2"):
        """書き出した各ファイルを (パス, ヘッダ, レコードの行, 末尾の行) にして、パート番号順に返す。"""
        found = sorted((self.out / "paste").glob(f"{label}_part*of*.txt"), key=lambda p: int(re.search(r"part(\d+)of", p.name).group(1)))
        result = []
        for path in found:
            text = path.read_text(encoding="utf-8")
            self.assertTrue(text.endswith("\n"))
            lines = text[:-1].split("\n")
            result.append((path, lines[0], lines[1:-1], lines[-1]))
        return result

    def snaps(self, count=3, label="step2", server="A"):
        return [make_snap(label, f"q0{n}", 1, server) for n in range(1, count + 1)]

    def test_record_shape(self):
        write_snaps(self.out, "step2", self.snaps(1))
        code, out = self.export()
        self.assertEqual(code, 0, out)
        ((path, header, lines, footer),) = self.parts()
        self.assertEqual(path.name, "step2_part1of1.txt")
        record = json.loads(lines[0])
        self.assertEqual(list(record), ["label", "id", "t", "srv", "qh", "th", "m", "p", "calls", "basis", "cites", "s", "in", "out", "chars", "a"])
        snap = make_snap("step2", "q01", 1, "A")
        self.assertEqual(record["label"], "step2")
        self.assertEqual((record["id"], record["t"], record["srv"], record["qh"]), ("q01", 1, "A", qhash(QUESTIONS["q01"])))
        self.assertEqual((record["th"], record["m"], record["p"]), (snap["thread_id"][:8], MODEL, PROMPT_OLD))
        self.assertEqual(record["calls"], [
            ["keyword_search", "検索語", [[BLOCKS[0][:8], "k", 1.0, 1], [BLOCKS[1][:8], "k", 0.5, 0]]],
            ["vector_search", "意味検索", [[BLOCKS[2][:8], "v", 0.83, 1]]]])
        self.assertEqual(record["basis"], ["grounded", 2, 1, [[BLOCKS[1][:8], "not_visible"]]])
        self.assertEqual(record["cites"], [BLOCKS[0][:8]])
        self.assertEqual((record["s"], record["in"], record["out"]), (5.23, 1234, 56))
        self.assertEqual((record["a"], record["chars"]), (snap["answer"], len(snap["answer"])))
        self.assertNotIn(" ", lines[0].replace("第1回で説明された、AI エンジニアリングの 5 つの工程は？", ""))  # 区切りに空白を使わない
        # block は 8 字だけ。全桁の block_id は、どこにも出ない
        self.assertNotIn(BLOCKS[0], "\n".join(lines))
        self.assertIn(BLOCKS[0][:8], lines[0])

    def test_basis_is_null_when_not_declared(self):
        write_snaps(self.out, "step2", [make_snap("step2", "q01", 1, "A", answer_basis={"declared": False})])
        self.export()
        self.assertIsNone(json.loads(self.parts()[0][2][0])["basis"])

    def test_no_excerpt_in_any_file_end_to_end(self):
        quri = FakeQuri(self.tmp / "traces.jsonl")
        self.addCleanup(quri.close)
        code, _ = run_main(["ask", "--label", "step2", "--ids", "q01-q03", "--questions", str(self.questions), "--interval", "0",
                            "--server", f"A={quri.url}", "--traces", f"A={quri.trace_path}"], self.clock)
        self.assertEqual(code, 0)
        code, out = self.export()
        self.assertEqual(code, 0)
        self.assertIn(EXCERPT, quri.trace_path.read_text(encoding="utf-8"))
        self.assertNotIn(EXCERPT, all_text(self.out))
        self.assertNotIn(EXCERPT, out)
        self.assertEqual(len(self.parts()[0][2]), 3)

    def test_split_by_max_records(self):
        write_snaps(self.out, "step2", self.snaps(5))
        code, out = self.export("--max-records", "2")
        self.assertEqual(code, 0)
        parts = self.parts()
        self.assertEqual([len(lines) for _, _, lines, _ in parts], [2, 2, 1])
        self.assertEqual([path.name for path, *_ in parts], ["step2_part1of3.txt", "step2_part2of3.txt", "step2_part3of3.txt"])
        self.assertEqual([json.loads(line)["id"] for _, _, lines, _ in parts for line in lines], ["q01", "q02", "q03", "q04", "q05"])
        for path, *_ in parts:
            self.assertIn(f"code {path}", out)

    def test_split_by_max_chars(self):
        snaps = [make_snap("step2", f"q0{n}", 1, "A", answer="あ" * 500) for n in range(1, 5)]
        write_snaps(self.out, "step2", snaps)
        one = len(runs.json.dumps(runs.export_record(snaps[0]), ensure_ascii=False, separators=(",", ":")))
        self.export("--max-chars", str(one * 2 + 10))      # 2 件ずつ入る
        self.assertEqual([len(lines) for _, _, lines, _ in self.parts()], [2, 2])
        self.export("--max-chars", str(one - 1))           # 1 件でも超える → 1 件ずつのファイル
        self.assertEqual([len(lines) for _, _, lines, _ in self.parts()], [1, 1, 1, 1])
        self.export("--max-chars", str(one * 100))         # 十分に大きければ、1 つ
        self.assertEqual([len(lines) for _, _, lines, _ in self.parts()], [4])

    def test_header_and_footer(self):
        write_snaps(self.out, "step2", self.snaps(3))
        self.export("--max-records", "2")
        for index, (path, header, lines, footer) in enumerate(self.parts(), 1):
            where = f"label=step2 part={index}/2"
            chars = sum(len(json.loads(line)["a"]) for line in lines)
            sha = hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()[:12]
            self.assertEqual(header, f"# lec09 export {where} records={len(lines)}")
            self.assertEqual(footer, f"# END {where} records={len(lines)} chars={chars} sha={sha}")

    def test_aiza_in_answer_stops_with_4_and_writes_nothing(self):
        paste = self.out / "paste"
        paste.mkdir(parents=True)
        (paste / "step2_part1of1.txt").write_text("古いファイル\n", encoding="utf-8")
        snaps = self.snaps(3)
        snaps[1]["answer"] = "キーは AIzaSyDUMMYDUMMYDUMMY です"
        write_snaps(self.out, "step2", snaps)
        write_snaps(self.out, "step3", self.snaps(1, label="step3"))
        code, out = self.export(label="step2,step3")
        self.assertEqual(code, 4)
        self.assertIn("AIza", out)
        self.assertNotIn("AIzaSyDUMMY", out)  # 見つけた文字列そのものは出さない
        self.assertEqual(sorted(path.name for path in paste.iterdir()), ["step2_part1of1.txt"])  # 古いファイルも消さない
        self.assertEqual((paste / "step2_part1of1.txt").read_text(encoding="utf-8"), "古いファイル\n")

    def test_old_parts_of_the_same_label_are_removed(self):
        paste = self.out / "paste"
        paste.mkdir(parents=True)
        for name in ("step2_part1of5.txt", "step2_part2of5.txt", "step3_part1of1.txt", "notes.txt", "step2_part1of5.txt.bak",
                     "xstep2_part1of1.txt"):
            (paste / name).write_text("x", encoding="utf-8")
        write_snaps(self.out, "step2", self.snaps(2))
        self.export("--max-records", "5")
        self.assertEqual(sorted(path.name for path in paste.iterdir()),
                         ["notes.txt", "step2_part1of1.txt", "step2_part1of5.txt.bak", "step3_part1of1.txt", "xstep2_part1of1.txt"])

    def test_several_labels_are_written_separately(self):
        write_snaps(self.out, "step2", self.snaps(2))
        write_snaps(self.out, "step3", self.snaps(3, label="step3"))
        code, out = self.export(label="step2,step3", )
        self.assertEqual(code, 0)
        self.assertEqual(len(self.parts("step2")[0][2]), 2)
        self.assertEqual(len(self.parts("step3")[0][2]), 3)
        self.assertIn("label=step2", out)
        self.assertIn("label=step3", out)

    def test_duplicates_keep_the_last_record(self):
        first = make_snap("step2", "q01", 1, "A", answer="古い回答")
        second = make_snap("step2", "q02", 1, "A")
        third = make_snap("step2", "q01", 1, "A", answer="新しい回答")
        write_snaps(self.out, "step2", [first, second, third])
        self.export()
        records = [json.loads(line) for line in self.parts()[0][2]]
        self.assertEqual([(r["id"], r["a"]) for r in records], [("q02", second["answer"]), ("q01", "新しい回答")])

    def test_missing_snap_and_bad_options(self):
        self.assertEqual(self.export()[0], 1)
        write_snaps(self.out, "step2", self.snaps(1))
        self.assertEqual(self.export("--max-records", "0")[0], 1)
        self.assertEqual(run_main(["export", "--label", "../evil", "--out-dir", str(self.out)])[0], 1)

    def test_default_out_dir_is_out(self):
        write_snaps(self.out, "step2", self.snaps(1))
        self.assertEqual(run_main(["export", "--label", "step2"], self.clock)[0], 0)
        self.assertTrue((self.out / "step2_part1of1.txt").exists())


# ---------------------------------------------------------------- 6. ingest
def make_index_zip(path, with_content=True):
    """小さな索引（materials と blocks だけ。index_meta は無し）を、data/index.sqlite として zip にする。"""
    con = sqlite3.connect(":memory:")
    con.executescript("""
        CREATE TABLE materials (id TEXT PRIMARY KEY, title TEXT NOT NULL, lecture_slug TEXT, visible INTEGER NOT NULL DEFAULT 1);
        CREATE TABLE blocks (id TEXT PRIMARY KEY, material_id TEXT NOT NULL, block_number INTEGER NOT NULL,
                             content TEXT NOT NULL, page_number INTEGER);
    """)
    con.executemany("INSERT INTO materials VALUES (?, ?, ?, ?)", [("m1", "第1回 講義資料", "lec01", 1), ("m2", "第2回 演習資料", "lec02", 0),
                                                                    ("m3", "共通 FAQ", "common", 1)])
    blocks = [(BLOCKS[0], "m1", 1, 12), (BLOCKS[1], "m2", 1, 3), (BLOCKS[2], "m3", 1, None), (TWIN_1, "m1", 2, 20), (TWIN_2, "m2", 2, 21)]
    con.executemany("INSERT INTO blocks VALUES (?, ?, ?, ?, ?)",
                    [(block_id, material, number, f"{INDEX_CONTENT}{block_id}", page) for block_id, material, number, page in blocks])
    data = con.serialize()
    con.close()
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("data/", b"")
        archive.writestr("data/index.sqlite", data)


class IngestTests(TempDirCase):
    def setUp(self):
        super().setUp()
        self.zip = self.tmp / "index.zip"
        make_index_zip(self.zip)
        self.results = self.tmp / "results"
        self.paste_dir = self.out / "paste"

    def export_text(self, snaps, label="step2", **options):
        """snaps を export して、できたパートを順につないだ文を返す（チャットに貼った文のつもり）。"""
        write_snaps(self.out, label, snaps)
        args = ["export", "--label", label, "--out-dir", str(self.paste_dir)]
        for key, value in options.items():
            args += [f"--{key.replace('_', '-')}", str(value)]
        code, _ = run_main(args, self.clock)
        self.assertEqual(code, 0)
        files = sorted(self.paste_dir.glob(f"{label}_part*of*.txt"), key=lambda p: int(re.search(r"part(\d+)of", p.name).group(1)))
        return "\n".join(path.read_text(encoding="utf-8") for path in files)

    def ingest(self, text, *extra, questions=None, name="paste.txt"):
        paste = self.tmp / name
        paste.write_text(text, encoding="utf-8")
        argv = ["ingest", str(paste), "--questions", str(questions or self.questions), "--index-zip", str(self.zip),
                "--out", str(self.results / "step2.jsonl"), *extra]
        return run_main(argv, self.clock)

    def written(self, label="step2"):
        return read_jsonl_file(self.results / f"{label}.jsonl")

    def snaps(self, ids=("q01", "q02", "q03"), server="A", trial=1):
        return [make_snap("step2", qid, trial, server) for qid in ids]

    def test_expands_titles_and_pages_without_content(self):
        snaps = self.snaps(("q01", "q02"))
        snaps[1]["citations"] = [{"block_id": TWIN_1, "title": "x"}, {"block_id": GHOST, "title": "y"}]
        snaps[1]["answer_basis"] = {"declared": True, "answer_type": "mixed", "declared_ids": [BLOCKS[0], TWIN_2],
                                    "accepted_ids": [BLOCKS[0]], "rejected": [{"id": TWIN_2, "reason": "not_returned"},
                                                                              {"id": BLOCKS[1], "reason": "not_visible"}]}
        code, out = self.ingest(self.export_text(snaps))
        self.assertEqual(code, 0, out)
        first, second = self.written()
        self.assertEqual((first["label"], first["id"], first["t"], first["srv"]), ("step2", "q01", 1, "A"))
        self.assertEqual(first["question"], QUESTIONS["q01"])
        self.assertEqual((first["model"], first["prompt"], first["th"]), (MODEL, PROMPT_OLD, snaps[0]["thread_id"][:8]))
        kw, vec = first["calls"]
        self.assertEqual((kw["tool"], kw["query"], vec["tool"], vec["query"]), ("keyword_search", "検索語", "vector_search", "意味検索"))
        self.assertEqual(kw["hits"][0], {"block": BLOCKS[0][:8], "block_id": BLOCKS[0], "title": "第1回 講義資料", "page": 12,
                                         "src": "keyword", "score": 1.0, "visible": True})
        self.assertEqual((kw["hits"][1]["title"], kw["hits"][1]["page"], kw["hits"][1]["visible"]), ("第2回 演習資料", 3, False))
        self.assertEqual((vec["hits"][0]["src"], vec["hits"][0]["page"], vec["hits"][0]["score"]), ("vector", None, 0.83))
        self.assertEqual(first["basis"], {"type": "grounded", "declared": 2, "accepted": 1, "rejected": [
            {"id": BLOCKS[1], "reason": "not_visible", "title": "第2回 演習資料", "page": 3}]})
        self.assertEqual(first["cites"], [{"block": BLOCKS[0][:8], "block_id": BLOCKS[0], "title": "第1回 講義資料", "page": 12}])
        self.assertEqual((first["s"], first["in"], first["out"], first["chars"], first["answer"]),
                         (5.23, 1234, 56, len(snaps[0]["answer"]), snaps[0]["answer"]))
        # 先頭 8 字が同じ block は、資料名を ? にして、候補の数を添える。索引に無い block は資料名なし
        self.assertEqual(second["cites"][0], {"block": "deadbeef", "block_id": None, "title": "?", "page": None, "candidates": 2})
        self.assertEqual(second["cites"][1], {"block": "feedface", "block_id": None, "title": None, "page": None, "candidates": 0})
        self.assertEqual(second["basis"]["rejected"][0], {"id": "deadbeef", "reason": "not_returned", "title": "?", "page": None,
                                                          "candidates": 2})
        # ブロックの本文は、出力のどこにも入らない
        self.assertNotIn("索引の本文", (self.results / "step2.jsonl").read_text(encoding="utf-8") + out)
        self.assertIn("label=step2 srv=A 2 件 OK", out)

    def test_basis_null_and_second_server(self):
        snaps = [make_snap("step2", "q01", 1, "A", answer_basis={"declared": False}), make_snap("step2", "q01", 1, "B")]
        code, out = self.ingest(self.export_text(snaps))
        self.assertEqual(code, 0)
        self.assertEqual([(r["srv"], r["basis"] is None) for r in self.written()], [("A", True), ("B", False)])
        self.assertIn("label=step2 srv=A 1 件 OK", out)
        self.assertIn("label=step2 srv=B 1 件 OK", out)

    def test_several_parts_in_one_file_with_blank_lines_and_noise(self):
        text = self.export_text(self.snaps(("q01", "q02", "q03", "q04", "q05")), max_records=2)
        part1, part2, part3 = (path.read_text(encoding="utf-8") for path in sorted(self.paste_dir.glob("step2_part*of3.txt")))
        pasted = "\n\n  \n" + part1 + "\n\n以下が part 2 です。\n   " + part2.replace("\n", "\n  ", 1) + "\n   \n\n" + part3 + "\n\n"
        self.assertNotEqual(pasted, text)
        code, out = self.ingest(pasted)
        self.assertEqual(code, 0, out)
        self.assertEqual([r["id"] for r in self.written()], ["q01", "q02", "q03", "q04", "q05"])
        self.assertEqual(out.count("OK part"), 3)

    def test_missing_line_in_a_part_is_rejected_with_5(self):
        text = self.export_text(self.snaps(("q01", "q02", "q03")), max_records=2)
        part1, part2 = (path.read_text(encoding="utf-8") for path in sorted(self.paste_dir.glob("step2_part*of2.txt")))
        lines = part1.split("\n")
        del lines[2]  # 2 件目の行を消す
        code, out = self.ingest("\n".join(lines) + part2)
        self.assertEqual(code, 5)
        self.assertIn("part 1/2 を貼り直してください", out)
        self.assertNotIn("part 2/2 を貼り直してください", out)
        self.assertIn("OK part 2/2", out)
        self.assertFalse(self.results.exists())  # 何も書かない
        self.assertNotEqual(text, "")

    def test_header_lines_without_hash_are_accepted(self):
        text = self.export_text(self.snaps(("q01", "q02")))
        plain = "\n".join(line[2:] if line.startswith("# ") else line for line in text.split("\n"))  # チャットを通ると # が落ちた場合
        self.assertNotIn("# lec09", plain)
        code, out = self.ingest(plain)
        self.assertEqual(code, 0, out)
        self.assertEqual([r["id"] for r in self.written()], ["q01", "q02"])

    def test_several_labels_need_a_directory_for_out(self):
        text = self.export_text(self.snaps(("q01",)), label="step2") + self.export_text(
            [make_snap("step3", "q02", 1, "B")], label="step3")
        paste = self.tmp / "two.txt"
        paste.write_text(text, encoding="utf-8")
        base = ["ingest", str(paste), "--questions", str(self.questions), "--index-zip", str(self.zip)]
        code, out = run_main([*base, "--out", str(self.results / "only.jsonl")])
        self.assertEqual(code, 1)
        self.assertIn("label は 1 つだけ", out)
        self.assertFalse(self.results.exists())  # 1 つも書かない
        self.results.mkdir()
        code, out = run_main([*base, "--out", str(self.results)])
        self.assertEqual(code, 0, out)
        self.assertEqual([r["id"] for r in self.written("step2")], ["q01"])
        self.assertEqual([(r["label"], r["id"], r["srv"]) for r in self.written("step3")], [("step3", "q02", "B")])
        self.assertIn("label=step2 srv=A 1 件 OK", out)
        self.assertIn("label=step3 srv=B 1 件 OK", out)

    def test_missing_footer_is_rejected_with_5(self):
        text = self.export_text(self.snaps(("q01",)))
        code, out = self.ingest("\n".join(text.rstrip("\n").split("\n")[:-1]) + "\n")
        self.assertEqual(code, 5)
        self.assertIn("末尾の行", out)
        self.assertFalse(self.results.exists())

    def test_edited_answer_is_rejected_with_5(self):
        text = self.export_text(self.snaps(("q01", "q02")))
        edited = text.replace("回答です。", "回答です！とても長くした。", 1)  # a だけが変わり、chars が合わなくなる
        self.assertNotEqual(edited, text)
        code, out = self.ingest(edited)
        self.assertEqual(code, 5)
        self.assertIn("回答の字数が合いません", out)
        self.assertIn("part 1/1 を貼り直してください", out)
        self.assertFalse(self.results.exists())

    def test_wrong_question_hash_is_rejected_with_5(self):
        text = self.export_text(self.snaps(("q01",)))
        other = self.tmp / "other_questions.jsonl"
        write_questions(other, {**QUESTIONS, "q01": "別の質問に書き換えました"})
        code, out = self.ingest(text, questions=other)
        self.assertEqual(code, 5)
        self.assertIn("質問が違います", out)

    def test_unknown_question_id_is_rejected_with_5(self):
        text = self.export_text(self.snaps(("q01",)))
        other = self.tmp / "other_questions.jsonl"
        write_questions(other, {"q07": "q01 が無い質問ファイル"})
        code, out = self.ingest(text, questions=other)
        self.assertEqual(code, 5)
        self.assertIn("質問ファイルにありません", out)

    def test_sha_mismatch_alone_is_only_a_warning(self):
        text = self.export_text(self.snaps(("q01",)))
        edited = text.replace('"s":5.23', '"s":9.99', 1)  # 回答・質問・件数に関わらない項目
        self.assertNotEqual(edited, text)
        code, out = self.ingest(edited)
        self.assertEqual(code, 0, out)
        self.assertIn("sha が合いません", out)
        self.assertEqual(self.written()[0]["s"], 9.99)

    def test_incomplete_paste_is_a_warning(self):
        self.export_text(self.snaps(("q01", "q02", "q03")), max_records=1)
        parts = [path.read_text(encoding="utf-8") for path in sorted(self.paste_dir.glob("step2_part*of3.txt"))]
        code, out = self.ingest(parts[0] + parts[2])
        self.assertEqual(code, 0)
        self.assertIn("part 2 が、今回の貼り付けにありません", out)
        self.assertEqual([r["id"] for r in self.written()], ["q01", "q03"])

    def test_same_key_is_replaced_and_others_are_kept_sorted(self):
        self.assertEqual(self.ingest(self.export_text(self.snaps(("q03", "q01"))))[0], 0)
        self.assertEqual([r["id"] for r in self.written()], ["q01", "q03"])
        again = [make_snap("step2", "q01", 1, "A", answer="書き直した回答"), make_snap("step2", "q02", 1, "B")]
        code, out = self.ingest(self.export_text(again), name="second.txt")
        self.assertEqual(code, 0, out)
        rows = self.written()
        self.assertEqual([(r["id"], r["srv"]) for r in rows], [("q01", "A"), ("q02", "B"), ("q03", "A")])
        self.assertEqual(rows[0]["answer"], "書き直した回答")
        self.assertIn("ファイル全体 3 件", out)

    def test_sorted_by_label_id_trial_server(self):
        snaps = [make_snap("step2", qid, trial, server) for qid, trial, server in
                 (("q02", 2, "B"), ("q01", 2, "A"), ("q02", 1, "A"), ("q01", 1, "B"), ("q01", 1, "A"), ("q02", 2, "A"))]
        self.assertEqual(self.ingest(self.export_text(snaps))[0], 0)
        self.assertEqual([(r["id"], r["t"], r["srv"]) for r in self.written()],
                         [("q01", 1, "A"), ("q01", 1, "B"), ("q01", 2, "A"), ("q02", 1, "A"), ("q02", 2, "A"), ("q02", 2, "B")])

    def test_unusual_line_separators_in_answers_survive(self):
        answer = "一行目\u2028二行目\u0085三行目\x0b四行目\r\n五行目"
        text = self.export_text([make_snap("step2", "q01", 1, "A", answer=answer), make_snap("step2", "q02", 1, "A")])
        self.assertIn("\u2028", text)  # ensure_ascii=False なので、生のまま入る
        code, out = self.ingest(text)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.written()[0]["answer"], answer)

    def test_aiza_in_paste_stops_with_4_and_writes_nothing(self):
        record = runs.export_record(make_snap("step2", "q01", 1, "A", answer="キー AIzaSyDUMMYDUMMYDUMMY"))
        code, out = self.ingest(part_text("step2", 1, 1, [record]))
        self.assertEqual(code, 4)
        self.assertNotIn("AIzaSyDUMMY", out)
        self.assertFalse(self.results.exists())

    def test_hand_built_part_is_accepted(self):
        """runs.py の書き出しを通さず、テストで組み立てた文（仕様どおりの形）も受け取れる。"""
        record = runs.export_record(make_snap("step2", "q02", 3, "B"))
        code, out = self.ingest(part_text("step2", 1, 1, [record]))
        self.assertEqual(code, 0, out)
        self.assertEqual([(r["id"], r["t"], r["srv"]) for r in self.written()], [("q02", 3, "B")])

    def test_no_part_in_paste_and_missing_files_exit_1(self):
        self.assertEqual(self.ingest("ただの文です\n")[0], 1)
        self.assertEqual(run_main(["ingest", str(self.tmp / "nothing.txt"), "--questions", str(self.questions)])[0], 1)
        text = self.export_text(self.snaps(("q01",)))
        paste = self.tmp / "p.txt"
        paste.write_text(text, encoding="utf-8")
        code, out = run_main(["ingest", str(paste), "--questions", str(self.questions), "--index-zip", str(self.tmp / "no.zip"),
                              "--out", str(self.results / "step2.jsonl")])
        self.assertEqual(code, 1)
        self.assertFalse(self.results.exists())

    def test_default_out_is_results_next_to_runs_py_and_directory_out(self):
        text = self.export_text(self.snaps(("q01",)))
        paste = self.tmp / "p.txt"
        paste.write_text(text, encoding="utf-8")
        with mock.patch.object(runs, "HERE", self.tmp / "lectures09"):
            code, out = run_main(["ingest", str(paste), "--questions", str(self.questions), "--index-zip", str(self.zip)])
        self.assertEqual(code, 0, out)
        self.assertEqual(len(read_jsonl_file(self.tmp / "lectures09" / "results" / "step2.jsonl")), 1)
        folder = self.tmp / "folder"
        folder.mkdir()
        self.assertEqual(run_main(["ingest", str(paste), "--questions", str(self.questions), "--index-zip", str(self.zip),
                                   "--out", str(folder)])[0], 0)
        self.assertEqual(len(read_jsonl_file(folder / "step2.jsonl")), 1)

    def test_runs_in_isolated_mode_without_importing_siblings(self):
        text = self.export_text(self.snaps(("q01", "q02")))
        paste = self.tmp / "p.txt"
        paste.write_text(text, encoding="utf-8")
        work = self.tmp / "work"
        work.mkdir()
        done = subprocess.run([sys.executable, "-I", str(RUNS_PATH), "ingest", str(paste), "--questions", str(self.questions),
                               "--index-zip", str(self.zip), "--out", str(self.results / "step2.jsonl")],
                              capture_output=True, encoding="utf-8", cwd=work, timeout=60)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual([r["id"] for r in self.written()], ["q01", "q02"])
        self.assertNotIn("索引の本文", done.stdout + (self.results / "step2.jsonl").read_text(encoding="utf-8"))

    def test_zip_is_read_in_memory_only(self):
        before = sorted(path.name for path in self.tmp.rglob("*"))
        text = self.export_text(self.snaps(("q01",)))
        self.ingest(text)
        after = sorted(path.name for path in self.tmp.rglob("*") if path.suffix == ".sqlite")
        self.assertEqual(after, [])  # index.sqlite をディスクに展開しない
        self.assertIn("index.zip", before)


# ---------------------------------------------------------------- 7. summary
class SummaryTests(TempDirCase):
    def write_runs(self, rows):
        for row in rows:
            runs.append_jsonl(self.out / "runs.jsonl", row)

    def test_totals_medians_and_breakdowns(self):
        calls = [
            [{"name": "keyword_search", "args": {}, "results": [{}, {}]}],
            [{"name": "keyword_search", "args": {}, "results": [{}, {}, {}]}, {"name": "vector_search", "args": {}, "results": [{}]}],
            [{"name": "keyword_search", "args": {}, "results": [{}, {}]}, {"name": "vector_search", "args": {}, "results": [{}, {}]}],
        ]
        bases = [{"declared": True, "answer_type": "grounded"}, {"declared": False}, {"declared": True, "answer_type": "mixed"}]
        snaps = [make_snap("s1", qid, 1, "A", elapsed_s=sec, usage={"input_tokens": tin, "output_tokens": tout},
                           tool_calls=tool_calls, answer_basis=basis)
                 for qid, sec, tin, tout, tool_calls, basis in zip(("q01", "q02", "q03"), (2.0, 4.0, 9.0), (100, 200, 600), (10, 20, 30), calls, bases)]
        write_snaps(self.out, "s1", snaps)
        self.write_runs([
            {"label": "s1", "server": "A", "status": "ok", "sent_at": "2026-12-18T21:00:00+09:00"},
            {"label": "s1", "server": "A", "status": "error", "sent_at": "2026-12-18T21:01:00+09:00"},
            {"label": "s1", "server": "A", "status": "discarded", "sent_at": "2026-12-18T21:02:00+09:00"},
            {"label": "s1", "server": "A", "status": "discarded", "sent_at": "2026-12-18T21:03:00+09:00"},
            {"label": "s1", "server": "A", "status": "ok", "sent_at": "2026-12-18T21:04:00+09:00"},
            {"label": "other", "server": "A", "status": "error", "sent_at": "2026-12-18T22:00:00+09:00"},
        ])
        code, out = run_main(["summary", "--label", "s1"], self.clock)
        self.assertEqual(code, 0)
        lines = out.strip().split("\n")
        self.assertLessEqual(len(lines), 30)
        self.assertEqual(lines[0], "[s1 / A] 件数=3 error=1 discarded=2 sent_at=2026-12-18T21:00:00+09:00 〜 2026-12-18T21:04:00+09:00")
        self.assertEqual(lines[1], "  秒数(elapsed_s): 合計=15 中央値=4 平均=5")
        self.assertEqual(lines[2], "  入力トークン: 合計=900 中央値=200 / 出力トークン: 合計=60 中央値=20")
        self.assertEqual(lines[3], "  検索: 1 問あたりの呼び出し 平均=1.67 内訳={1: 1, 2: 2} / 1 回あたりの結果 平均=2.00 件")
        self.assertEqual(lines[4], "  answer_type: grounded=1 mixed=1 undeclared=1")
        self.assertEqual(lines[5], f"  model={MODEL} prompt={PROMPT_OLD}（変更前）")
        self.assertEqual(lines[6], '  jq と同じ合計: {"件数": 3, "秒数": 15.0, "入力トークン": 900, "出力トークン": 60}')

    def test_jq_totals_match_the_jq_command_on_the_trace_file(self):
        rows = [make_trace_row(f"th{n}", "q", elapsed_s=sec, usage={"input_tokens": tin, "output_tokens": tout})
                for n, (sec, tin, tout) in enumerate([(1.5, 11, 1), (2.25, 22, 2), (3.0, 33, 3)])]
        write_snaps(self.out, "s1", [{"label": "s1", "qid": f"q0{n + 1}", "trial": 1, "server": "A", **row} for n, row in enumerate(rows)])
        _, out = run_main(["summary", "--label", "s1"], self.clock)
        expected = {"件数": len(rows), "秒数": sum(r["elapsed_s"] for r in rows),
                    "入力トークン": sum(r["usage"]["input_tokens"] for r in rows), "出力トークン": sum(r["usage"]["output_tokens"] for r in rows)}
        self.assertIn(json.dumps(expected, ensure_ascii=False), out)

    def test_large_totals_are_not_in_exponent_form_and_groups_per_label_and_server(self):
        for label in ("s1", "s2"):
            write_snaps(self.out, label, [make_snap(label, "q01", 1, "A", usage={"input_tokens": 1_234_567, "output_tokens": 1}),
                                          make_snap(label, "q01", 1, "B", usage={"input_tokens": 7_654_321, "output_tokens": 2})])
        code, out = run_main(["summary", "--label", "s1,s2"], self.clock)
        self.assertEqual(code, 0)
        self.assertIn("入力トークン: 合計=1234567", out)
        self.assertIn("入力トークン: 合計=7654321", out)
        self.assertNotIn("e+", out)
        self.assertEqual(len(out.strip().split("\n")), 28)  # 2 label × 2 サーバー × 7 行。30 行以内
        self.assertEqual(re.findall(r"(?m)^\[(\S+ / \S+)\]", out), ["s1 / A", "s1 / B", "s2 / A", "s2 / B"])

    def test_only_failures_and_unknown_label(self):
        self.write_runs([{"label": "s1", "server": "B", "status": "error", "sent_at": "2026-12-18T21:00:00+09:00"}])
        code, out = run_main(["summary", "--label", "s1"], self.clock)
        self.assertEqual(code, 0)
        self.assertIn("[s1 / B] 件数=0 error=1 discarded=0", out)
        code, out = run_main(["summary", "--label", "nothing"], self.clock)
        self.assertEqual(code, 1)
        self.assertIn("記録がありません", out)


# ---------------------------------------------------------------- 8. compute_prompt_hash
FAKE_ENGINE = '''\
import this_module_does_not_exist  # import も実行もされない

_SIDE_EFFECT = open("/definitely/not/there/never-run").read()   # 呼び出しは評価できない（読み飛ばされる）


def helper():
    return None


class Engine:
    pass


_PART1 = (
    "You are Quri. "
    "Answer in Japanese.\\n"
)
_PART2 = "Use " + helper.__name__ + " tool.\\n"
_NUMBER = 3
_BASE_SYSTEM_PROMPT = f"{_PART1}{_PART2}Engine={Engine.__name__}. 日本語も含む。"
_AFTER = _BASE_SYSTEM_PROMPT + " (後ろで使われない)"
'''


class PromptHashTests(unittest.TestCase):
    def write(self, text):
        tmp = Path(tempfile.mkdtemp(prefix="lec09-test-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        path = tmp / "engine.py"
        path.write_text(text, encoding="utf-8")
        return path

    def test_builds_the_prompt_from_the_ast(self):
        expected = "You are Quri. Answer in Japanese.\nUse helper tool.\nEngine=Engine. 日本語も含む。"
        digest, size = runs.compute_prompt_hash(self.write(FAKE_ENGINE))
        self.assertEqual(digest, hashlib.sha256(expected.encode("utf-8")).hexdigest()[:12])
        self.assertEqual(size, len(expected))

    def test_missing_prompt_raises(self):
        with self.assertRaises(KeyError):
            runs.compute_prompt_hash(self.write("x = 1\n"))

    def test_unsupported_prompt_raises_instead_of_guessing(self):
        with self.assertRaises(KeyError):  # 評価できない代入は読み飛ばされ、_BASE_SYSTEM_PROMPT が無いのと同じになる
            runs.compute_prompt_hash(self.write('_BASE_SYSTEM_PROMPT = "a".upper()\n'))


# ---------------------------------------------------------------- check と、そのほかの部品
class CheckTests(TempDirCase):
    SECRETS = ("AIzaSyFAKEFAKEFAKE1234567890abc", "sk-commentedoutsecret1234567890", "AIzaSyFROMENVFROMENV1234567890")

    def setUp(self):
        super().setUp()
        self.a = self.tmp / "open-quri"
        self.b = self.tmp / "open-quri-b"
        self.build_tree(self.a)
        self.head = runs.EXPECTED_HEAD + "0" * 28
        self.heads = {}
        self.status = ""
        self.diffstat = " 1 file changed, 1 insertion(+)\n"
        self.digests = {}
        self.enterContext(mock.patch.object(runs, "OPENQURI", self.a))
        self.enterContext(mock.patch.object(runs, "OPENQURI_B", self.b))
        self.enterContext(mock.patch.object(runs, "git", self.fake_git))
        self.enterContext(mock.patch.object(runs, "health_ok", lambda url, timeout=3: False))
        index = self.a / runs.INDEX_REL
        self.enterContext(mock.patch.object(runs, "EXPECTED_INDEX_SIZE", index.stat().st_size))
        self.enterContext(mock.patch.object(runs, "EXPECTED_INDEX_SHA256", hashlib.sha256(index.read_bytes()).hexdigest()))
        self.enterContext(mock.patch.object(runs, "ENGINE_SHA12", {runs.file_sha12(self.a / runs.ENGINE_REL): "変更前"}))
        self.enterContext(mock.patch.object(runs, "MAIN_SHA12", {runs.file_sha12(self.a / runs.MAIN_REL): "変更前"}))
        digest, _ = runs.compute_prompt_hash(self.a / runs.ENGINE_REL)
        self.enterContext(mock.patch.object(runs, "PROMPT_HASHES", {digest: "変更前"}))
        env = {key: value for key, value in os.environ.items() if key not in ("LLM_PROVIDER", "ANSWER_AGENT_MODEL_NAME",
                                                                            "QURI_TRACE", "QURI_TRACE_FILE", "OPENAI_API_KEY")}
        env["GEMINI_API_KEY"] = self.SECRETS[2]
        self.enterContext(mock.patch.dict(os.environ, env, clear=True))

    def build_tree(self, root, link_index=False):
        (root / "apps/demo-api/data").mkdir(parents=True)
        (root / "apps/demo-api/src").mkdir(parents=True)
        engine = root / runs.ENGINE_REL
        engine.parent.mkdir(parents=True)
        engine.write_text('_BASE_SYSTEM_PROMPT = "You are Quri.\\n"\n', encoding="utf-8")
        (root / runs.MAIN_REL).write_text("print('main')\n", encoding="utf-8")
        (root / runs.ENV_REL).write_text(
            f"# OPENAI_API_KEY={self.SECRETS[1]}\nLLM_PROVIDER=gemini\nANSWER_AGENT_MODEL_NAME=\"{runs.EXPECTED_MODEL}\"  # モデル\n"
            f"GEMINI_API_KEY={self.SECRETS[0]}\nOTHER_TOKEN=\n\nQURI_TRACE=1\n", encoding="utf-8")
        index = root / runs.INDEX_REL
        if link_index:
            index.symlink_to(self.a / runs.INDEX_REL)
        else:
            con = sqlite3.connect(index)
            con.execute("CREATE TABLE index_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            con.executemany("INSERT INTO index_meta VALUES (?, ?)", [("schema_version", "2"), ("embedding_model", "gemini-embedding-001")])
            con.commit()
            con.close()

    def fake_git(self, root, *args):
        if args[:2] == ("rev-parse", "HEAD"):
            return 0, self.heads.get(Path(root), self.head) + "\n"
        if args[:2] == ("status", "--short"):
            return 0, self.status
        if args[:2] == ("diff", "--stat"):
            return 0, self.diffstat
        return 1, ""

    def check(self, *extra):
        code, out = run_main(["check", *extra])
        for line in out.strip().split("\n"):
            self.assertRegex(line, r"^(OK|NG|--) ", line)  # すべての行の頭に印が付く
        for secret in self.SECRETS:
            self.assertNotIn(secret, out)
            self.assertNotIn(secret[:12], out)
        return code, out

    def test_all_ok(self):
        code, out = self.check()
        self.assertEqual(code, 0, out)
        self.assertNotIn("\nNG ", "\n" + out)
        self.assertIn("OK HEAD 88206147a73e", out)
        self.assertIn("OK GEMINI_API_KEY: set", out)
        self.assertIn("-- OPENAI_API_KEY: missing", out)
        self.assertIn("GEMINI_API_KEY=<set>", out)
        self.assertIn("OTHER_TOKEN=<empty>", out)
        self.assertIn("ANSWER_AGENT_MODEL_NAME=gemini-3.5-flash-lite", out)  # 引用符と行末のコメントは外す
        self.assertNotIn("OPENAI_API_KEY=", out)  # コメントアウトされた行は出さない
        self.assertIn("git diff --stat: 1 file changed, 1 insertion(+)", out)
        self.assertIn("index_meta の embedding_model=gemini-embedding-001", out)
        self.assertIn("OK index.sqlite の sha256", out)
        self.assertIn("-- http://127.0.0.1:8001/health に繋がりません", out)

    def test_env_overrides_are_ng(self):
        with mock.patch.dict(os.environ, {"LLM_PROVIDER": "openai", "ANSWER_AGENT_MODEL_NAME": "gpt-5.6-luna"}):
            code, out = self.check()
        self.assertEqual(code, 1)
        self.assertIn("NG LLM_PROVIDER=openai", out)
        self.assertIn("secret か export が .env より優先されます", out)
        self.assertIn("NG ANSWER_AGENT_MODEL_NAME=gpt-5.6-luna", out)

    def test_missing_gemini_key_is_ng_without_printing_anything_secret(self):
        with mock.patch.dict(os.environ, {"OPENAI_API_KEY": "sk-from-env-0123456789abcdef0123"}):
            del os.environ["GEMINI_API_KEY"]
            code, out = self.check()
        self.assertEqual(code, 1)
        self.assertIn("NG GEMINI_API_KEY: missing", out)
        self.assertIn("-- OPENAI_API_KEY: set", out)
        self.assertNotIn("sk-from-env", out)

    def test_dotenv_problems_are_ng(self):
        (self.a / runs.ENV_REL).write_text("LLM_PROVIDER=openai\nGEMINI_API_KEY=x\n", encoding="utf-8")
        code, out = self.check()
        self.assertEqual(code, 1)
        self.assertIn("NG .env の LLM_PROVIDER=openai（期待 gemini）", out)
        self.assertIn("NG .env の ANSWER_AGENT_MODEL_NAME=（なし）（期待 gemini-3.5-flash-lite）", out)
        (self.a / runs.ENV_REL).unlink()
        self.assertIn("NG apps/demo-api/.env がありません", self.check()[1])

    def test_index_zip_and_fingerprint_problems(self):
        (self.a / "apps/demo-api/aie-index-gemini.zip").write_bytes(b"zip")
        (self.a / runs.MAIN_REL).write_text("print('patched')\n", encoding="utf-8")
        with contextlib.closing(sqlite3.connect(self.a / runs.INDEX_REL)) as con, con:
            con.execute("INSERT INTO index_meta VALUES ('extra', 'x')")
        with mock.patch.object(runs, "EXPECTED_INDEX_SIZE", 43077632):
            code, out = self.check()
        self.assertEqual(code, 1)
        self.assertIn("NG apps/demo-api に zip が残っています。消してください: aie-index-gemini.zip", out)
        self.assertRegex(out, r"NG main\.py の指紋 [0-9a-f]{12}（不明）")
        self.assertRegex(out, r"NG index\.sqlite の大きさ \d+（期待 \d+）")
        self.assertRegex(out, r"NG index\.sqlite の sha256 [0-9a-f]{12}…（期待 [0-9a-f]{12}…。別の zip ではありませんか）")

    def test_missing_index_is_ng(self):
        (self.a / runs.INDEX_REL).unlink()
        code, out = self.check()
        self.assertEqual(code, 1)
        self.assertIn(f"NG {runs.INDEX_REL} がありません", out)

    def test_unknown_system_prompt_is_ng(self):
        (self.a / runs.ENGINE_REL).write_text('_BASE_SYSTEM_PROMPT = "Changed.\\n"\n', encoding="utf-8")
        code, out = self.check()
        self.assertEqual(code, 1)
        self.assertRegex(out, r"NG システムプロンプト [0-9a-f]{12}（不明）、9 字")

    def test_git_state_is_reported(self):
        self.head = "1234567890ab" + "0" * 28
        self.status = " M packages/x.py\n?? new.txt\n"
        code, out = self.check()
        self.assertEqual(code, 1)
        self.assertIn("NG HEAD 1234567890ab（固定したコミットは 88206147a73e）", out)
        self.assertIn("-- git status: 変更あり 2 件（STEP 3 の間は正常です）", out)
        self.assertIn(" M packages/x.py", out)
        self.assertIn("?? new.txt", out)
        self.head, self.status = runs.EXPECTED_HEAD + "0" * 28, ""
        self.assertIn("OK git status: 変更なし", self.check()[1])

    def test_equivalent_head_is_ok_for_a_only(self):
        # 回答を作る側が同じだと確かめたコミットは、A では OK。B は、A と同じ HEAD かで確かめる
        self.head = "a5110e8cfdb5" + "0" * 28
        code, out = self.check()
        self.assertEqual(code, 0, out)
        self.assertIn("OK HEAD a5110e8cfdb5（upstream の 2026-12-20 の main。", out)
        self.build_tree(self.b, link_index=True)
        self.heads[self.b] = runs.EXPECTED_HEAD + "0" * 28
        code, out = self.check("--b")
        self.assertEqual(code, 1)
        self.assertIn("NG B HEAD 88206147a73e（Aは a5110e8cfdb5）", out)

    def test_trace_file_lines_are_counted(self):
        (self.a / runs.TRACE_REL).write_text('{"a":1}\n{"a":2}\n\n', encoding="utf-8")
        self.assertIn("-- apps/demo-api/data/traces.jsonl: 2 行", self.check()[1])

    def test_missing_open_quri_is_ng(self):
        shutil.rmtree(self.a)
        code, out = self.check()
        self.assertEqual(code, 1)
        self.assertIn("NG A: ", out)

    def test_b_checks(self):
        self.build_tree(self.b, link_index=True)
        # B は、A と同じファイルなので指紋も同じ。パッチを当てたつもりで main.py を変える → 名前を引けず NG
        code, out = self.check("--b")
        self.assertEqual(code, 0, out)
        self.assertIn("OK B HEAD 88206147a73e（Aと同じ）", out)
        self.assertIn(f"OK B {runs.INDEX_REL} あり（シンボリックリンク）", out)
        self.assertIn(f"OK B {runs.ENV_REL} あり", out)
        self.assertIn("-- B http://127.0.0.1:8002/health に繋がりません", out)
        self.heads[self.b] = "ffffffffffff" + "0" * 28
        (self.b / runs.MAIN_REL).write_text("print('top_k=3')\n", encoding="utf-8")
        (self.b / runs.ENV_REL).unlink()
        (self.b / runs.INDEX_REL).unlink()
        code, out = self.check("--b")
        self.assertEqual(code, 1)
        self.assertIn("NG B HEAD ffffffffffff（Aは 88206147a73e）", out)
        self.assertRegex(out, r"NG B main\.py の指紋 [0-9a-f]{12}（不明）")
        self.assertIn(f"NG B {runs.INDEX_REL} がありません", out)
        self.assertIn(f"NG B {runs.ENV_REL} がありません", out)

    def test_b_missing_tree_is_ng(self):
        code, out = self.check("--b")
        self.assertEqual(code, 1)
        self.assertIn(f"NG B: {self.b} がありません", out)

    def test_parse_env_line(self):
        cases = {
            "KEY=value": ("KEY", "value"), "  export KEY = value  ": ("KEY", "value"), 'KEY="a b"': ("KEY", "a b"),
            "KEY='x'  # c": ("KEY", "x"), "KEY=v # c": ("KEY", "v"), "KEY=": ("KEY", ""), "KEY=a#b": ("KEY", "a#b"),
            "# KEY=v": None, "": None, "   ": None, "no assignment": None, "1BAD=x": None,
        }
        for line, expected in cases.items():
            with self.subTest(line=line):
                self.assertEqual(runs.parse_env_line(line), expected)

    def test_mask_env_value(self):
        self.assertEqual(runs.mask_env_value("GEMINI_API_KEY", "AIzaSy123"), "<set>")
        self.assertEqual(runs.mask_env_value("SOME_TOKEN", ""), "<empty>")
        self.assertEqual(runs.mask_env_value("MY_SECRET", "x"), "<set>")
        self.assertEqual(runs.mask_env_value("ADMIN_PASSWORD", "hunter2"), "<set>")
        self.assertEqual(runs.mask_env_value("LLM_PROVIDER", "gemini"), "gemini")
        self.assertEqual(runs.mask_env_value("ODD_NAME", "AIzaSyDUMMYDUMMYDUMMY"), "<set>")  # 名前が普通でも、キーに見える値は伏せる


class MiscTests(unittest.TestCase):
    def test_constants_are_the_agreed_values(self):
        """先頭の定数は、固定した open-quri と配布した索引に合わせた値。うっかり書き換えていないことを確かめる。"""
        self.assertEqual(runs.EXPECTED_HEAD, "88206147a73e")
        self.assertEqual(runs.EXPECTED_MODEL, "gemini-3.5-flash-lite")
        self.assertEqual(runs.EXPECTED_INDEX_SIZE, 43077632)
        self.assertEqual(runs.EXPECTED_INDEX_SHA256, "1f47004917cad5ce294c1d78cdc2935fd4cb911501c895d1e9c8fe72f1e9ccda")
        self.assertEqual(runs.PROMPT_HASHES, {"e8bc154203bc": "変更前", "657aa0594389": "STEP 3"})
        self.assertEqual(runs.ENGINE_SHA12, {"f202075012ce": "変更前", "a4f78d670f5b": "STEP 3"})
        self.assertEqual(runs.MAIN_SHA12, {"3d5d5adf7082": "変更前", "3123ee6fdf20": "top_k=3"})
        self.assertEqual(runs.ENGINE_REL, "packages/chat-core/src/quri_chat_core/infrastructure/pydantic_ai_engine.py")
        self.assertEqual(runs.MAIN_REL, "apps/demo-api/src/main.py")

    def test_locations_come_from_environment_variables_with_defaults(self):
        env = {"OPENQURI_DIR": "/x/a", "OPENQURI_B_DIR": "/x/b", "LEC09_OUT": "/x/out"}
        with mock.patch.dict(os.environ, env):
            fresh = load_runs("lec09_runs_env")
        self.assertEqual((fresh.OPENQURI, fresh.OPENQURI_B, fresh.OUT), (Path("/x/a"), Path("/x/b"), Path("/x/out")))
        with mock.patch.dict(os.environ):
            for key in env:
                del os.environ[key]
            fresh = load_runs("lec09_runs_defaults")
        self.assertEqual((fresh.OPENQURI, fresh.OPENQURI_B, fresh.OUT),
                         (Path("/workspaces/open-quri"), Path("/workspaces/open-quri-b"), Path("/workspaces/lec09-out")))
        self.assertEqual(Path(runs.OUT).parent, SANDBOX)  # このテスト自身は、一時ディレクトリを向いている

    def test_default_trace_paths_follow_each_open_quri(self):
        with mock.patch.object(runs, "OPENQURI", Path("/a")), mock.patch.object(runs, "OPENQURI_B", Path("/b")):
            self.assertEqual(runs.parse_traces(None, {"A": "x", "B": "y"}), {"A": Path("/a/apps/demo-api/data/traces.jsonl"),
                                                                              "B": Path("/b/apps/demo-api/data/traces.jsonl")})
            self.assertEqual(runs.parse_traces(["B=/t/b.jsonl"], {"B": "y"}), {"B": Path("/t/b.jsonl")})
            with self.assertRaises(runs.UsageError):
                runs.parse_traces(["B=/t/b.jsonl"], {"A": "x"})

    def test_real_clock(self):
        clock = runs.Clock()
        before = clock.monotonic()
        clock.sleep(0)
        self.assertGreaterEqual(clock.monotonic(), before)
        now = clock.now()
        self.assertIsNotNone(now.tzinfo)  # ローカル時刻（UTC との差つき）
        self.assertRegex(now.isoformat(timespec="seconds"), r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d\d:\d\d$")

    def test_strip_excerpts_removes_the_key_at_any_depth(self):
        value = {"a": [{"excerpt": "x", "keep": 1, "n": {"excerpt": "y", "z": [{"excerpt": "w"}]}}], "excerpt": "top"}
        self.assertEqual(runs.strip_excerpts(value), {"a": [{"keep": 1, "n": {"z": [{}]}}]})

    def test_describe_exception(self):
        import urllib.error
        error = urllib.error.HTTPError("http://x", 503, "x", {}, None)
        self.addCleanup(error.close)
        self.assertEqual(runs.describe_exception(error), "http_503")
        self.assertEqual(runs.describe_exception(TimeoutError()), "timeout")
        self.assertEqual(runs.describe_exception(urllib.error.URLError(TimeoutError())), "timeout")
        self.assertEqual(runs.describe_exception(ConnectionRefusedError()), "connection:ConnectionRefusedError")

    def test_expect_and_max_results_parsers(self):
        servers = {"A": "http://a", "B": "http://b"}
        self.assertEqual(runs.parse_expect_prompts(["A=x", "B=y", "z", "A=w"], servers),
                         {"A": {"x", "z", "w"}, "B": {"y", "z"}})
        self.assertEqual(runs.parse_max_results(["B=3"], servers), {"B": 3})
        for bad in (["B=x"], ["C=3"], ["3"], ["B=-1"]):
            with self.subTest(bad=bad), self.assertRaises(runs.UsageError):
                runs.parse_max_results(bad, servers)
        with self.assertRaises(runs.UsageError):
            runs.parse_expect_prompts(["B=x"], {"A": "http://a"})

    def test_usage_errors_exit_with_1_not_2(self):
        for argv in (["bogus"], ["ask", "--label", "x"], []):
            with self.subTest(argv=argv), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as caught:
                runs.main(argv)
            self.assertEqual(caught.exception.code, 1)

    def test_help_works_for_every_command(self):
        for argv in ([], ["check"], ["ask"], ["export"], ["summary"], ["ingest"]):
            with self.subTest(argv=argv), contextlib.redirect_stdout(io.StringIO()) as out, self.assertRaises(SystemExit) as caught:
                runs.main([*argv, "--help"])
            self.assertEqual(caught.exception.code, 0)
            self.assertIn("usage:", out.getvalue())

    def test_question_file_errors(self):
        tmp = Path(tempfile.mkdtemp(prefix="lec09-test-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        for name, text in (("dup", '{"id":"q01","question":"a"}\n{"id":"q01","question":"b"}\n'), ("broken", "{oops\n"),
                           ("nokey", '{"id":"q01"}\n')):
            (tmp / name).write_text(text, encoding="utf-8")
            with self.subTest(name=name), self.assertRaises(runs.UsageError):
                runs.load_questions(tmp / name)
        with self.assertRaises(runs.UsageError):
            runs.load_questions(tmp / "missing")
        (tmp / "ok").write_text('\n{"id":"q01","question":"a","extra":1}\n\n{"id":"q02","question":"b"}\n', encoding="utf-8")
        self.assertEqual(runs.load_questions(tmp / "ok"), {"q01": "a", "q02": "b"})
        (tmp / "bom").write_bytes('{"id":"q01","question":"日本語"}\r\n{"id":"q02","question":"b"}\r\n'.encode("utf-8-sig"))  # BOM と CRLF
        self.assertEqual(runs.load_questions(tmp / "bom"), {"q01": "日本語", "q02": "b"})
        (tmp / "binary").write_bytes(b"\xff\xfe\x00broken")
        with self.assertRaises(runs.UsageError):
            runs.load_questions(tmp / "binary")


if __name__ == "__main__":
    unittest.main()
