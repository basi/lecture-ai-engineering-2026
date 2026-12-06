"""第7回の測定スクリプト ask.py のテスト（AWS にも Lambda にもつながない）。

    .venv/bin/python -m pytest lectures/07/test_ask.py -q

ログの解析・伏せ字・集計は、文字列を渡して確かめる。AWS CLI（subprocess.run）は偽物に差し替える。
"""

import base64
import json
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

import ask

MASK_SH = Path(__file__).with_name("mask.sh")
REQUEST_ID = "57160b4e-1778-40f1-98aa-b97636998725"

# コールドスタート（Init Duration あり）と、そうでない REPORT の行（項目の区切りはタブ）
REPORT_COLD = (f"REPORT RequestId: {REQUEST_ID}\tDuration: 4583.77 ms\tBilled Duration: 4917 ms"
               "\tMemory Size: 128 MB\tMax Memory Used: 90 MB\tInit Duration: 332.79 ms")
REPORT_WARM = (f"REPORT RequestId: {REQUEST_ID}\tDuration: 2345.60 ms\tBilled Duration: 2346 ms"
               "\tMemory Size: 128 MB\tMax Memory Used: 91 MB")
NOVA_RESPONSE = (
    'Bedrock response: {"output": {"message": {"content": [{"text": "こんにちは！…キャ"}], "role": "assistant"}}, '
    '"stopReason": "max_tokens", "usage": {"inputTokens": 6, "outputTokens": 512, "totalTokens": 518, '
    '"cacheReadInputTokenCount": 0, "cacheWriteInputTokenCount": 0}}')
NOVA_TAIL = "\n".join([
    f"START RequestId: {REQUEST_ID} Version: 1",
    "Processing message: Hello",
    "Using model: us.amazon.nova-lite-v1:0",
    'Calling Bedrock invoke_model API with payload: {"messages": [{"role": "user", "content": [{"text": "Hello"}]}]}',
    NOVA_RESPONSE,
    f"END RequestId: {REQUEST_ID}",
    REPORT_COLD,
]) + "\n"
# 行頭が切れた tail（Bedrock response: の行の途中から始まる。Using model: もない）
CUT_TAIL = (
    'キャ"}], "role": "assistant"}}, "stopReason": "max_tokens", "usage": {"inputTokens": 6, "outputTokens": 512, '
    '"totalTokens": 518}}\n' + f"END RequestId: {REQUEST_ID}\n" + REPORT_WARM + "\n")
GEMINI_TAIL = "\n".join([
    "Processing message: Hello",
    "Using model: gemini-3.5-flash-lite",
    'Gemini response: {"candidates": [{"content": {"parts": [{"text": "…"}], "role": "model"}, '
    '"finishReason": "STOP", "index": 0}], "usageMetadata": {"promptTokenCount": 8, "candidatesTokenCount": 120, '
    '"totalTokenCount": 140, "thoughtsTokenCount": 12}, "modelVersion": "gemini-3.5-flash-lite"}',
    REPORT_WARM,
]) + "\n"
SHARED_ROLE_ARN = "arn:aws:iam::801829805030:role/simplechat-shared-bedrock"
SWITCH_LINES = (
    "This account cannot use Bedrock yet: AccessDeniedException\n"
    f"Switching to the shared Bedrock role (temporary, for lecture 7): {SHARED_ROLE_ARN}\n")


# ---------------------------------------------------------------------------
# 偽の aws
# ---------------------------------------------------------------------------


def lambda_reply(answer="こんにちは！", status=200):
    """Lambda の出力（statusCode と、JSON の文字列の body）。invoke の出力ファイルの中身になる。"""
    if status == 200:
        body = {"success": True, "response": answer, "conversationHistory": []}
    else:
        body = {"success": False, "error": "Internal server error"}
    return json.dumps({"statusCode": status, "headers": {}, "body": json.dumps(body)}).encode()


def invoke_result(answer="こんにちは！", version="1", log=NOVA_TAIL, payload=None, function_error=None):
    """偽の aws lambda invoke が返す内容。log は文字列でもバイト列でもよい。"""
    return {"payload": payload if payload is not None else lambda_reply(answer), "version": version,
            "log": log, "function_error": function_error}


class FakeAws:
    """subprocess.run の代わり。aws の呼び出しを記録し、決めておいた結果を順に返す。"""

    def __init__(self, invokes, models=None, config_stderr=None):
        self.invokes = list(invokes)        # invoke の結果（invoke_result か、失敗を表す SimpleNamespace）
        self.models = models or {}          # ExecutedVersion → MODEL_ID
        self.config_stderr = config_stderr  # 設定の取得を失敗させるときの stderr
        self.commands = []
        self.envs = []

    def __call__(self, command, **kwargs):
        self.commands.append(command)
        self.envs.append(kwargs.get("env"))
        if command[2] == "invoke":
            return self.invoke(command)
        return self.get_configuration(command)

    def invoke(self, command):
        result = self.invokes.pop(0)
        if isinstance(result, SimpleNamespace):
            return result
        Path(command[-1]).write_bytes(result["payload"])  # 最後の引数が、応答を書く一時ファイル
        log = result["log"]
        meta = {"StatusCode": 200, "ExecutedVersion": result["version"],
                "LogResult": base64.b64encode(log if isinstance(log, bytes) else log.encode("utf-8")).decode()}
        if result["function_error"]:
            meta["FunctionError"] = result["function_error"]
        return SimpleNamespace(returncode=0, stdout=json.dumps(meta, indent=4), stderr="")

    def get_configuration(self, command):
        if self.config_stderr is not None:
            return SimpleNamespace(returncode=254, stdout="", stderr=self.config_stderr)
        version = command[command.index("--qualifier") + 1]
        return SimpleNamespace(returncode=0, stdout=self.models.get(version, "None") + "\n", stderr="")

    def of(self, kind):
        """kind（invoke か get-function-configuration）の呼び出しだけを返す。"""
        return [command for command in self.commands if command[2] == kind]


def option(command, name):
    """aws のコマンドから、オプションの値を取り出す。"""
    return command[command.index(name) + 1]


def sent_bodies(fake):
    """invoke ごとに、Lambda に送った body（message と conversationHistory）を返す。"""
    return [json.loads(json.loads(option(command, "--payload"))["body"]) for command in fake.of("invoke")]


@pytest.fixture(autouse=True)
def sleeps(monkeypatch):
    """FN は空にする。time.sleep は実際には待たず、待つ秒数だけ記録する。"""
    monkeypatch.delenv("FN", raising=False)
    waited = []
    monkeypatch.setattr(ask.time, "sleep", waited.append)
    return waited


@pytest.fixture
def install(monkeypatch):
    """FakeAws を subprocess.run に差し替える。"""
    def _install(*args, **kwargs):
        fake = FakeAws(*args, **kwargs)
        monkeypatch.setattr(ask.subprocess, "run", fake)
        return fake
    return _install


# ---------------------------------------------------------------------------
# ログの解析
# ---------------------------------------------------------------------------


def test_nova_log_gives_model_tokens_stop_and_report():
    info = ask.parse_log_tail(NOVA_TAIL)
    assert info["model"] == "us.amazon.nova-lite-v1:0"
    assert (info["input_tokens"], info["output_tokens"], info["thoughts_tokens"]) == (6, 512, None)
    assert info["stop"] == "max_tokens"
    assert info["duration_ms"] == 4583.77
    assert info["billed_ms"] == 4917
    assert (info["mem_size_mb"], info["max_mem_mb"]) == (128, 90)
    assert info["init_ms"] == 332.79
    assert info["shared_switch"] is False
    assert info["errors"] == []


def test_tail_cut_at_the_head_still_gives_usage_and_stop():
    info = ask.parse_log_tail(CUT_TAIL)
    assert info["model"] is None
    assert info["stop"] == "max_tokens"
    assert (info["input_tokens"], info["output_tokens"]) == (6, 512)
    assert info["duration_ms"] == 2345.6


def test_report_without_init_duration():
    info = ask.parse_log_tail(NOVA_TAIL.replace(REPORT_COLD, REPORT_WARM))
    assert info["init_ms"] is None
    assert (info["duration_ms"], info["billed_ms"], info["max_mem_mb"]) == (2345.6, 2346, 91)


def test_report_fields_do_not_mix_up_the_three_durations():
    # 項目の順が違っても、Duration・Billed Duration・Init Duration を取り違えない
    line = (f"REPORT RequestId: {REQUEST_ID} Init Duration: 10.00 ms Billed Duration: 21 ms "
            "Duration: 20.00 ms Memory Size: 256 MB Max Memory Used: 60 MB")
    info = ask.parse_log_tail(line)
    assert (info["duration_ms"], info["billed_ms"], info["init_ms"]) == (20.0, 21, 10.0)
    assert (info["mem_size_mb"], info["max_mem_mb"]) == (256, 60)


def test_empty_log_gives_none_everywhere():
    info = ask.parse_log_tail("")
    assert info["errors"] == [] and info["shared_switch"] is False
    assert all(info[key] is None for key in (
        "model", "input_tokens", "output_tokens", "thoughts_tokens", "stop",
        "duration_ms", "billed_ms", "mem_size_mb", "max_mem_mb", "init_ms"))


def test_gemini_log_gives_three_token_counts_and_finish_reason():
    info = ask.parse_log_tail(GEMINI_TAIL)
    assert info["model"] == "gemini-3.5-flash-lite"
    assert (info["input_tokens"], info["output_tokens"], info["thoughts_tokens"]) == (8, 120, 12)
    assert info["stop"] == "STOP"


def test_error_and_timeout_lines_are_collected():
    timeout = f"2026-12-07T01:00:00.000Z {REQUEST_ID} Task timed out after 30.00 seconds"
    text = "\n".join([
        "Processing message: Error: これは利用者の文なので、行頭が Error: の行ではない",
        "Error: An error occurred (ThrottlingException) when calling the InvokeModel operation",
        "Gemini API error 429: quota exceeded",
        "[ERROR] KeyError: 'x'",
        timeout,
        "Using model: us.amazon.nova-lite-v1:0",
    ])
    assert ask.parse_log_tail(text)["errors"] == [
        "Error: An error occurred (ThrottlingException) when calling the InvokeModel operation",
        "Gemini API error 429: quota exceeded",
        "[ERROR] KeyError: 'x'",
        timeout,
    ]


def test_log_cut_in_the_middle_of_a_japanese_character():
    data = ("こんにちは" + CUT_TAIL).encode("utf-8")[1:]  # 「こ」の 1 バイト目を落とす（字の途中から始まる）
    text = ask.decode_log_result(base64.b64encode(data).decode())
    assert text.startswith("\ufffd")  # 字の途中から始まる部分は、置換文字（U+FFFD）になる
    info = ask.parse_log_tail(text)
    assert (info["stop"], info["input_tokens"], info["output_tokens"]) == ("max_tokens", 6, 512)
    assert ask.parse_log_tail(data) == info  # 復号する前のバイト列でも同じ
    assert ask.decode_log_result(None) == "" and ask.decode_log_result("***") == ""


# ---------------------------------------------------------------------------
# Lambda の出力
# ---------------------------------------------------------------------------


def test_parse_payload_success_and_failure():
    assert ask.parse_payload(lambda_reply("こんにちは")) == {
        "status_code": 200, "success": True, "response": "こんにちは", "error": None}
    assert ask.parse_payload(lambda_reply(status=500)) == {
        "status_code": 500, "success": False, "response": None, "error": "Internal server error"}


def test_parse_payload_error_message_form():
    raw = json.dumps({"errorMessage": "name 'x' is not defined", "errorType": "NameError",
                      "stackTrace": ['  File "/var/task/index.py", line 1']}).encode()
    assert ask.parse_payload(raw) == {
        "status_code": None, "success": False, "response": None, "error": "NameError: name 'x' is not defined"}
    timeout = json.dumps({"errorMessage": "x Task timed out after 30.00 seconds"}).encode()
    assert ask.parse_payload(timeout)["error"] == "x Task timed out after 30.00 seconds"


@pytest.mark.parametrize("raw", [
    b"", b"null", b"not json", b'"text"', b"[1, 2]", b"\xff\xfe\x00",
    b'{"statusCode": 200, "body": "plain text"}',
    b'{"statusCode": 200, "body": null}',
    b'{"statusCode": 200, "body": [1]}',
    b'{"statusCode": 200, "body": "[1]"}',
    b'{"something": "else"}',
])
def test_parse_payload_survives_odd_shapes(raw):
    got = ask.parse_payload(raw)
    assert set(got) == {"status_code", "success", "response", "error"}
    assert got["response"] is None and got["error"]


def test_parse_payload_accepts_a_dict_body_and_a_string_status_code():
    raw = json.dumps({"statusCode": "200", "body": {"success": True, "response": "はい"}}).encode()
    assert ask.parse_payload(raw) == {"status_code": 200, "success": True, "response": "はい", "error": None}
    assert ask.parse_payload(raw.decode()) == ask.parse_payload(raw)  # 文字列でも受け取る


# ---------------------------------------------------------------------------
# 伏せ字
# ---------------------------------------------------------------------------


def test_mask_replaces_the_six_kinds():
    text = ("arn:aws:iam::123456789012:role/x taro.y+x@example.co.jp key=AIzaSyA1b2C3d4E5f6G7h8I9j0K1l2M3 "
            "jwt=eyJhbGciOiJSUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.c2ln_na-ture "
            "https://abcde12345.execute-api.us-east-1.amazonaws.com/prod "
            "https://d1abcdefghijkl.cloudfront.net/index.html")
    assert ask.mask(text) == (
        "arn:aws:iam::<ACCOUNT_ID>:role/x <EMAIL> key=<API_KEY> jwt=<JWT> "
        "https://<API_ID>.execute-api.us-east-1.amazonaws.com/prod "
        "https://<CF_DOMAIN>.cloudfront.net/index.html")


def test_mask_leaves_ordinary_text_alone():
    text = "Duration: 4583.77 ms / 日本語の文 / us.amazon.nova-lite-v1:0 / 123456789 / x@"
    assert ask.mask(text) == text


def test_mask_puts_the_account_id_last_so_other_rules_still_match():
    # 12 桁の数字を含む API キーやメールアドレスも、まるごと伏せる
    assert ask.mask("AIzaSy123456789012abcdefghijkl") == "<API_KEY>"
    assert ask.mask("u123456789012@example.com") == "<EMAIL>"


def test_emit_and_warn_mask_what_they_print(capsys):
    ask.emit("連絡先 a@b.jp 口座 123456789012")
    ask.warn("key AIzaSyA1b2C3d4E5f6G7h8I9j0K1l2M3")
    captured = capsys.readouterr()
    assert captured.out == "連絡先 <EMAIL> 口座 <ACCOUNT_ID>\n"
    assert captured.err == "key <API_KEY>\n"


def test_one_line_masks_before_cutting_so_a_cut_secret_cannot_slip_through():
    assert ask.one_line("ID は 123456789012 です", 8) == "ID は <AC…"  # 先に切ると、数字が 4 桁以上見えてしまう
    assert ask.one_line("a\r\nb\nc\rd", 20) == "a⏎b⏎c⏎d"
    line = ask.call_line(make_record(1, NOVA_TAIL, question="ID は 123456789012 です"))
    assert "1234" not in line and "ID は <ACCOUN…" in line  # 質問の先頭 12 字


@pytest.mark.skipif(shutil.which("bash") is None or shutil.which("sed") is None, reason="bash と sed が必要")
def test_mask_sh_does_the_same_replacements_as_mask():
    sample = "\n".join([
        "arn:aws:iam::123456789012:role/x a@b.jp 日本語",
        "AIzaSyA1b2C3d4E5f6G7h8I9j0K1l2M3 eyJhbGciOiJSUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.c2ln_na-ture",
        "https://abcde12345.execute-api.us-east-1.amazonaws.com https://d1abcdefghijkl.cloudfront.net",
        "AIzaSy123456789012abcdefghijkl u123456789012@example.com Duration: 4583.77 ms",
    ]) + "\n"
    done = subprocess.run(["bash", str(MASK_SH)], input=sample, capture_output=True, encoding="utf-8", check=True)
    assert done.stdout == ask.mask(sample)
    assert "<ACCOUNT_ID>" in done.stdout and "123456789012" not in done.stdout


# ---------------------------------------------------------------------------
# 集計
# ---------------------------------------------------------------------------


def report(duration, init=None):
    line = (f"REPORT RequestId: {REQUEST_ID}\tDuration: {duration} ms\tBilled Duration: {int(duration) + 1} ms"
            "\tMemory Size: 128 MB\tMax Memory Used: 90 MB")
    return line + (f"\tInit Duration: {init} ms" if init is not None else "")


def make_record(number, log_text, question="Hello", version="1"):
    return ask.Record(
        number=number, question=question, version=version, invoke_status=200, function_error=None,
        payload=ask.parse_payload(lambda_reply()), log=ask.parse_log_tail(log_text), elapsed=1.0,
        model_config=None)


def test_median_duration_leaves_out_cold_start_rows():
    rows = [make_record(1, report(5000, init=300)), make_record(2, report(100)),
            make_record(3, report(200)), make_record(4, report(300))]
    assert ask.duration_stats(rows) == (200, 5000)  # コールドスタートを含めると中央値は 250 になる
    text = "\n".join(ask.version_summary("1", rows))
    assert "コールドスタート 1" in text
    assert "中央値 200.0ms（コールドスタートを除く） / 最大 5000.0ms" in text


def test_median_duration_is_a_dash_when_every_row_is_a_cold_start():
    rows = [make_record(1, report(5000, init=300)), make_record(2, report(4000, init=200))]
    assert ask.duration_stats(rows) == (None, 5000)
    assert "中央値 -（コールドスタートを除く） / 最大 5000.0ms" in "\n".join(ask.version_summary("1", rows))


def test_summaries_group_by_version_and_by_question():
    records = [make_record(1, NOVA_TAIL, "Hello", "2"), make_record(2, CUT_TAIL, "Hello", "1"),
               make_record(3, GEMINI_TAIL, "Terraform とは", "1")]
    lines = ask.summary_lines(records)
    assert lines.index("v=1") < lines.index("v=2")  # バージョンは小さい順
    version_1 = ask.version_summary("1", records[1:])
    assert "  件数 2 / エラー 0 / コールドスタート 0" in version_1
    assert "  トークン 中央値 入力 7 / 出力 316" in version_1  # (6, 8) と (512, 120) の中央値
    assert "  stop: STOP=1 max_tokens=1" in version_1
    by_question = [line for line in lines if line.startswith(("Hello |", "Terraform とは |"))]
    assert by_question[0] == "Hello | 件数 2 | 出力トークン 中央値 512 | stop: max_tokens=2 | 回答の文字数 中央値 6"
    assert by_question[1].startswith("Terraform とは | 件数 1 | 出力トークン 中央値 120 | stop: STOP=1")


def test_error_count_covers_function_error_status_and_log_errors():
    ok = make_record(1, NOVA_TAIL)
    log_error = make_record(2, "Error: boom\n" + NOVA_TAIL)
    bad_status = make_record(3, NOVA_TAIL)
    bad_status.payload = ask.parse_payload(lambda_reply(status=500))
    unhandled = make_record(4, NOVA_TAIL)
    unhandled.function_error = "Unhandled"
    assert [rec.is_error for rec in (ok, log_error, bad_status, unhandled)] == [False, True, True, True]
    assert unhandled.status_text == "Unhandled" and bad_status.status_text == "500" and ok.status_text == "200"


# ---------------------------------------------------------------------------
# 1 回の呼び出しの流れ（subprocess.run を偽物にする）
# ---------------------------------------------------------------------------


def test_one_call_runs_aws_and_prints_one_line_and_the_summary(install, capsys, sleeps):
    fake = install([invoke_result(answer="こんにちは！元気です。", version="1")],
                   models={"1": "us.amazon.nova-lite-v1:0"})
    assert ask.main(["--set", "hello"]) == 0
    out = capsys.readouterr().out

    invoke, config = fake.commands
    assert invoke[:3] == ["aws", "lambda", "invoke"]
    assert option(invoke, "--function-name") == "simplechat-chat"
    assert option(invoke, "--cli-binary-format") == "raw-in-base64-out"
    assert option(invoke, "--log-type") == "Tail"
    assert option(invoke, "--output") == "json"
    assert sent_bodies(fake) == [{"message": "Hello", "conversationHistory": []}]
    assert not Path(invoke[-1]).exists()  # 応答を書いた一時ファイルは、あとで消える
    assert config[:3] == ["aws", "lambda", "get-function-configuration"]
    assert option(config, "--function-name") == "simplechat-chat"
    assert option(config, "--qualifier") == "1"
    assert option(config, "--query") == "Environment.Variables.MODEL_ID"
    assert all(env["AWS_PAGER"] == "" for env in fake.envs)
    assert sleeps == []

    lines = out.splitlines()
    assert lines[0].startswith("開始: 20") and lines[0].endswith(" JST")
    assert lines[1:3] == ["関数: simplechat-chat", "セット: hello（質問 1 件）× 1 回"]
    parts = next(line for line in lines if line.startswith("#01")).split(" | ")
    assert parts[:11] == ["#01", "Hello", "v=1", "200", "us.amazon.nova-lite-v1:0", "in=6 out=512",
                          "stop=max_tokens", "dur=4583.8ms", "init=332.8ms", "mem=90MB", "共有=なし"]
    assert parts[11].endswith("s") and parts[12] == "こんにちは！元気です。"
    assert "== まとめ（ExecutedVersion ごと） ==" in lines and "v=1" in lines
    assert "  モデル: us.amazon.nova-lite-v1:0" in lines


def test_call_line_cuts_question_and_answer_and_marks_newlines(install, capsys):
    install([invoke_result(answer="一行目\n二行目" + "あ" * 60)], models={"1": "m"})
    ask.main(["--set", "hello", "--show-answers"])
    out = capsys.readouterr().out
    parts = next(line for line in out.splitlines() if line.startswith("#01")).split(" | ")
    assert parts[12] == "一行目⏎二行目" + "あ" * 33 + "…"  # 先頭 40 字（⏎ も 1 字に数える）


def test_qualifier_is_a_free_string_and_function_defaults_to_FN(install, monkeypatch):
    monkeypatch.setenv("FN", "my-chat")
    fake = install([invoke_result(version="4")], models={"4": "m"})
    assert ask.main(["--set", "hello", "--qualifier", "live"]) == 0
    invoke, config = fake.commands
    assert option(invoke, "--function-name") == "my-chat:live"
    assert option(config, "--function-name") == "my-chat"
    assert option(config, "--qualifier") == "4"  # 設定を取るのは、実際に動いたバージョン
    fake = install([invoke_result(version="$LATEST")], models={"$LATEST": "m"})
    assert ask.main(["--set", "hello", "--function", "other"]) == 0
    assert option(fake.commands[0], "--function-name") == "other"
    assert option(fake.commands[1], "--qualifier") == "$LATEST"


def test_model_is_looked_up_once_per_version_and_a_mismatch_gets_an_exclamation_mark(install, capsys):
    log_micro = NOVA_TAIL.replace("us.amazon.nova-lite-v1:0", "us.amazon.nova-micro-v1:0")
    fake = install([invoke_result(version="1"), invoke_result(version="1"), invoke_result(version="2", log=log_micro)],
                   models={"1": "us.amazon.nova-lite-v1:0", "2": "us.amazon.nova-lite-v1:0"})
    assert ask.main(["--set", "hello", "--repeat", "3"]) == 0
    out = capsys.readouterr().out
    assert [option(command, "--qualifier") for command in fake.of("get-function-configuration")] == ["1", "2"]
    lines = [line.split(" | ") for line in out.splitlines() if line.startswith("#")]
    assert lines[0][4] == lines[1][4] == "us.amazon.nova-lite-v1:0"
    assert lines[2][4] == "us.amazon.nova-lite-v1:0!（ログは us.amazon.nova-micro-v1:0）"
    assert "  モデル: us.amazon.nova-lite-v1:0!（ログは us.amazon.nova-micro-v1:0）" in out


def test_model_lookup_failure_does_not_stop_and_falls_back_to_the_log(install, capsys):
    denied = ("An error occurred (AccessDeniedException) when calling the GetFunctionConfiguration operation: "
              "User: arn:aws:sts::123456789012:assumed-role/x/taro@example.com is not authorized")
    no_model_line = NOVA_TAIL.replace("Using model: us.amazon.nova-lite-v1:0\n", "")
    fake = install([invoke_result(version="2"), invoke_result(version="2", log=no_model_line)],
                   config_stderr=denied)
    assert ask.main(["--set", "hello", "--repeat", "2"]) == 0
    captured = capsys.readouterr()
    lines = [line.split(" | ") for line in captured.out.splitlines() if line.startswith("#")]
    assert lines[0][4] == "us.amazon.nova-lite-v1:0"  # 設定が取れないので、ログの値
    assert lines[1][4] == "?"                         # ログにもないので「?」
    assert len(fake.of("get-function-configuration")) == 1  # 取れなくても、同じバージョンでは再試行しない
    assert captured.err.count("注:") == 1
    assert "123456789012" not in captured.err and "taro@example.com" not in captured.err


def test_model_lookup_treats_a_missing_model_id_as_unknown(install, capsys):
    install([invoke_result(version="1")], models={})  # 偽の aws は、MODEL_ID がないとき "None" と答える
    assert ask.main(["--set", "hello"]) == 0
    line = next(line for line in capsys.readouterr().out.splitlines() if line.startswith("#01"))
    assert line.split(" | ")[4] == "us.amazon.nova-lite-v1:0"  # ログの値


def test_shared_role_switch_is_detected_and_the_account_id_is_masked(install, capsys):
    log = SWITCH_LINES + f"Error: AssumeRole failed for {SHARED_ROLE_ARN}\n" + NOVA_TAIL
    assert ask.parse_log_tail(log)["shared_switch"] is True
    install([invoke_result(log=log)], models={"1": "us.amazon.nova-lite-v1:0"})
    assert ask.main(["--set", "hello"]) == 0
    captured = capsys.readouterr()
    assert "801829805030" not in captured.out + captured.err
    assert "共有=あり" in captured.out
    assert "    ! Error: AssumeRole failed for arn:aws:iam::<ACCOUNT_ID>:role/simplechat-shared-bedrock" in captured.out


def test_unhandled_error_is_counted_and_shown_once(install, capsys):
    message = f"2026-12-07T01:00:00.000Z {REQUEST_ID} Task timed out after 30.00 seconds"
    log = f"START RequestId: {REQUEST_ID}\n{message}\nEND RequestId: {REQUEST_ID}\n{report(30000.00)}\n"
    install([invoke_result(payload=json.dumps({"errorMessage": message}).encode(), log=log,
                           function_error="Unhandled")], models={"1": "m"})
    assert ask.main(["--set", "hello"]) == 0
    out = capsys.readouterr().out
    assert next(line for line in out.splitlines() if line.startswith("#01")).split(" | ")[3] == "Unhandled"
    assert out.count("Task timed out") == 1  # ログの行と応答のエラーが同じなら、重ねて出さない
    assert "エラー 1" in out


def test_a_500_shows_the_log_error_and_the_response_error(install, capsys):
    log = "Error: An error occurred (ValidationException)\n" + NOVA_TAIL
    install([invoke_result(payload=lambda_reply(status=500), log=log)], models={"1": "m"})
    assert ask.main(["--set", "hello"]) == 0
    out = capsys.readouterr().out
    assert "    ! Error: An error occurred (ValidationException)" in out
    assert "    ! 応答のエラー: Internal server error" in out
    assert next(line for line in out.splitlines() if line.startswith("#01")).split(" | ")[3] == "500"


def test_log_cut_in_the_middle_of_a_character_does_not_stop_the_run(install, capsys):
    data = ("こんにちは" + CUT_TAIL).encode("utf-8")[1:]
    install([invoke_result(log=data)], models={"1": "us.amazon.nova-lite-v1:0"})
    assert ask.main(["--set", "hello"]) == 0
    assert "stop=max_tokens" in capsys.readouterr().out


def test_aws_failure_stops_with_exit_code_2_and_masks_stderr(install, capsys):
    stderr = ("An error occurred (AccessDeniedException) when calling the Invoke operation: User: "
              "arn:aws:sts::123456789012:assumed-role/AWSReservedSSO_Admin_0123456789abcdef/taro@example.com "
              "is not authorized to perform: lambda:InvokeFunction on resource: "
              "arn:aws:lambda:us-east-1:123456789012:function:simplechat-chat")
    install([SimpleNamespace(returncode=255, stdout="", stderr=stderr)])
    assert ask.main(["--set", "hello"]) == 2
    captured = capsys.readouterr()
    assert "123456789012" not in captured.err and "taro@example.com" not in captured.err
    assert "<ACCOUNT_ID>" in captured.err and "<EMAIL>" in captured.err
    assert "AccessDeniedException" in captured.err and "終了コード 255" in captured.err
    assert "== まとめ" not in captured.out  # 止まったので、まとめは出さない


def test_missing_aws_command_stops_with_exit_code_2(monkeypatch, capsys):
    def not_found(command, **kwargs):
        raise FileNotFoundError("aws")
    monkeypatch.setattr(ask.subprocess, "run", not_found)
    assert ask.main(["--set", "hello"]) == 2
    assert "aws コマンドが見つかりません" in capsys.readouterr().err


def test_history_set_sends_the_first_answer_as_history(install):
    answer = "Terraform はインフラをコードで管理する道具です。"
    fake = install([invoke_result(answer=answer), invoke_result(answer="コードでインフラを管理する道具。")],
                   models={"1": "m"})
    assert ask.main(["--set", "history"]) == 0
    assert sent_bodies(fake) == [
        {"message": "Terraform とは何ですか？", "conversationHistory": []},
        {"message": "いまの説明を、もっと短くまとめてください。", "conversationHistory": [
            {"role": "user", "content": "Terraform とは何ですか？"},
            {"role": "assistant", "content": answer}]},
    ]


def test_history_set_skips_the_second_question_when_the_first_fails(install, capsys):
    fake = install([invoke_result(payload=lambda_reply(status=500))], models={"1": "m"})
    assert ask.main(["--set", "history"]) == 0
    assert len(fake.of("invoke")) == 1
    assert "続きの質問は送りません" in capsys.readouterr().out


def test_repeat_runs_the_set_again_and_sleep_goes_between_calls_only(install, sleeps):
    fake = install([invoke_result() for _ in range(6)], models={"1": "m"})
    assert ask.main(["--set", "history", "--repeat", "3", "--sleep", "2"]) == 0
    assert len(sent_bodies(fake)) == 6  # 1 セット 2 回 × 3
    assert sleeps == [2.0] * 5          # 最初の呼び出しの前と、最後の呼び出しのあとには待たない


def test_basic_set_appends_step5_and_extras_at_the_end(monkeypatch):
    monkeypatch.setattr(ask, "STEP5_QUESTION", None)
    assert ask.build_questions("basic", []) == ask.BASIC_QUESTIONS  # None のあいだは足さない
    monkeypatch.setattr(ask, "STEP5_QUESTION", "STEP 5 の質問")
    assert ask.build_questions("basic", ["a", "b"]) == [*ask.BASIC_QUESTIONS, "STEP 5 の質問", "a", "b"]
    assert ask.build_questions("hello", ["a"]) == ["Hello"]
    assert ask.build_questions("history", ["a"]) == [ask.HISTORY_FIRST, ask.HISTORY_SECOND]


def test_basic_run_sends_every_question_in_order_and_summarizes_per_question(install, capsys):
    expected = ask.build_questions("basic", ["追加の質問"])
    fake = install([invoke_result() for _ in expected], models={"1": "m"})
    assert ask.main(["--extra", "追加の質問"]) == 0
    assert [body["message"] for body in sent_bodies(fake)] == expected
    out = capsys.readouterr().out
    assert "== まとめ（質問ごと） ==" in out
    assert any(line.startswith("追加の質問 | 件数 1 |") for line in out.splitlines())


def test_extra_is_ignored_unless_the_set_is_basic(install, capsys):
    fake = install([invoke_result()], models={"1": "m"})
    assert ask.main(["--set", "hello", "--extra", "追加の質問"]) == 0
    assert [body["message"] for body in sent_bodies(fake)] == ["Hello"]
    assert "--extra" in capsys.readouterr().err


def test_show_answers_prints_the_full_masked_answer(install, capsys):
    install([invoke_result(answer="あ" * 100 + " 連絡先 a@b.jp")], models={"1": "m"})
    assert ask.main(["--set", "hello", "--show-answers"]) == 0
    out = capsys.readouterr().out
    assert "== 回答の全文 ==" in out
    assert "[#01] " + "あ" * 100 + " 連絡先 <EMAIL>" in out
    assert "a@b.jp" not in out


@pytest.mark.parametrize("argv", [["--repeat", "0"], ["--sleep", "-1"], ["--set", "nope"]])
def test_bad_options_are_rejected(argv):
    with pytest.raises(SystemExit) as stopped:
        ask.parse_args(argv)
    assert stopped.value.code == 2
