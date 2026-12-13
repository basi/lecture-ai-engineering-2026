"""第8回 宿題の道具 runs.py のテスト（MLflow も API キーも使わない）。

    uv run pytest -q lectures/08/test_runs.py

MLflow の Run は types.SimpleNamespace、mlflow は sys.modules に入れる偽物に差し替える。
rounds の要素は、app/gate.py の run_case が返す辞書と同じキーで作る。
ベースラインと退行ケースは tmp_path の写しに差し替え、data/ の中身が変わってもテストが動かないようにする。
"""

import importlib.util
import json
import re
import sys
import types
from datetime import datetime, timezone
from pathlib import Path

import pytest

# lectures/08 はパッケージではないので、ファイルの場所から読み込む
spec = importlib.util.spec_from_file_location("lec08_runs", Path(__file__).with_name("runs.py"))
runs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runs)

START = datetime(2026, 12, 13, 5, 12, 34, tzinfo=timezone.utc)
START_MS = int(START.timestamp() * 1000)  # MLflow の start_time は、ミリ秒の epoch

# data/eval/lec08_baseline.json の写し（runs.py が読む項目だけ）
BASELINE_DATA = {
    "measured_at": "2026-11-29T12:33:58+00:00",
    "model_version": ["gemini-3.5-flash-lite"],
    "repeat": 3,
    "fingerprint": {"model": "gemini-3.5-flash-lite", "tools_sha": "a56c8c139d05"},
    "metrics": {
        "pass_rate": 1,
        "citation_rate": 1,
        "requests_per_question": 2.3333333333333335,
        "searches_per_question": 1.3333333333333333,
        "latency_sec": 2.5877777777777777,
        "input_tokens": 31980,
        "output_tokens": 1864,
        "cost_usd": 0.014254000000000001,
    },
}
HEADER = ("| run | 時刻（UTC） | モデル | model_version | tools_sha | 判定 | 合格 | 出典 | 応答/問 | 検索/問 | "
          "入力トークン/問 | 出力トークン/問 | 時間 平均/中央値/最大（秒） | 費用/問（USD） |")
BASELINE_ROW = ["ベースライン（講師）", "2026-11-29", "gemini-3.5-flash-lite", "gemini-3.5-flash-lite", "a56c8c139d05", "—",
                "9/9", "9/9", "2.33", "1.33", "3553", "207", "2.6 / — / —", "0.00158"]


# ---------------------------------------------------------------- 部品
def make_run(name="abc1234", run_id="run-1", start_time=START_MS, status="FINISHED", tags=None, params=None, metrics=None):
    """MLflow の Run の代わり。run_to_record が読む項目（info と data）だけを持つ。"""
    return types.SimpleNamespace(
        info=types.SimpleNamespace(run_name=name, run_id=run_id, start_time=start_time, status=status,
                                   artifact_uri=f"file:///fake/artifacts/{run_id}/artifacts"),
        data=types.SimpleNamespace(params=params or {}, metrics=metrics or {}, tags=tags or {}),
    )


def make_checks(**overrides):
    checks = {"citation": True, "searched": True, "no_search_error": True, "expected_lecture": True}
    checks.update(overrides)
    return checks


def make_answer(**overrides):
    """回答 1 件分。app/gate.py の run_case が返す辞書と同じキー。"""
    answer = {
        "id": "lec01-5steps",
        "question": "第1回で説明された、AIエンジニアリングの5つの工程を教えてください。",
        "answer": "5つの工程があります（第1回・PDF p.12）",
        "checks": make_checks(),
        "passed": True,
        "search_errors": [],
        "retrieved": [[1, 12]],
        "searches": 1,
        "requests": 2,
        "input_tokens": 3000,
        "output_tokens": 200,
        "cost_usd": 0.001,
        "latency_sec": 2.0,
        "model_version": "gemini-3.5-flash-lite",
    }
    answer.update(overrides)
    return answer


def make_record(name, **overrides):
    """runs.json の run 1 件分（run_to_record が返す辞書と同じキー）。既定は、rounds の無い run。"""
    record = {
        "name": name,
        "run_id": f"id-{name}",
        "start_time": "2026-12-13T05:12:34+00:00",
        "status": "FINISHED",
        "tags": {"gate": "pass", "stopped_at": "stage1"},
        "params": {"model": "gemini-3.5-flash-lite", "tools_sha": "a56c8c139d05"},
        "metrics": {},
        "rounds": None,
    }
    record.update(overrides)
    return record


def write_runs_json(path, records):
    path.write_text(json.dumps({"exported_at": "2026-12-13T06:00:00+00:00", "experiment": "lec08-gate", "runs": records},
                               ensure_ascii=False), encoding="utf-8")


def cells(line):
    """表の 1 行を、マスの文字列のリストに分ける（\\| は、マスの中の | として扱う）。"""
    return [c.strip() for c in re.split(r"(?<!\\)\|", line.strip())[1:-1]]


@pytest.fixture
def fixed_baseline(tmp_path, monkeypatch):
    """ベースライン（3 回 × 退行ケース 3 件）と退行ケースを、tmp_path の写しに差し替える。"""
    baseline = tmp_path / "baseline.json"
    baseline.write_text(json.dumps(BASELINE_DATA), encoding="utf-8")
    regression = tmp_path / "regression.jsonl"
    regression.write_text("".join(json.dumps({"id": f"case{i}"}) + "\n" for i in range(3)), encoding="utf-8")
    monkeypatch.setattr(runs, "BASELINE", baseline)
    monkeypatch.setattr(runs, "REGRESSION", regression)


def install_fake_mlflow(monkeypatch, experiment, found, artifacts):
    """sys.modules に、偽の mlflow と mlflow.artifacts を入れる。export が使う 3 つだけを持つ。

    experiment は get_experiment_by_name の返り値、found は search_runs の返り値。
    artifacts は {artifact の URI: gate_result.json の中身}。ここに無い URI は、読めない（FileNotFoundError）。
    呼ばれ方は、返り値の calls に残す。
    """
    calls = types.SimpleNamespace(tracking_uri=None, experiment_names=[], searches=[], loaded=[])

    class FakeClient:
        def get_experiment_by_name(self, name):
            calls.experiment_names.append(name)
            return experiment

        def search_runs(self, experiment_ids, **kwargs):
            calls.searches.append((experiment_ids, kwargs))
            return found

    def load_dict(uri):
        calls.loaded.append(uri)
        if uri not in artifacts:
            raise FileNotFoundError(uri)
        return artifacts[uri]

    fake_mlflow = types.ModuleType("mlflow")
    fake_mlflow.set_tracking_uri = lambda uri: setattr(calls, "tracking_uri", uri)
    fake_mlflow.MlflowClient = FakeClient
    fake_artifacts = types.ModuleType("mlflow.artifacts")
    fake_artifacts.load_dict = load_dict
    fake_mlflow.artifacts = fake_artifacts
    monkeypatch.setitem(sys.modules, "mlflow", fake_mlflow)
    monkeypatch.setitem(sys.modules, "mlflow.artifacts", fake_artifacts)
    return calls


# ---------------------------------------------------------------- run_to_record
def test_run_to_record_reads_rounds():
    rounds = [[make_answer()]]
    loaded = []

    def load_dict(uri):
        loaded.append(uri)
        return {"fingerprint": {}, "rounds": rounds}

    run = make_run(
        tags={"mlflow.runName": "abc1234", "mlflow.user": "student", "gate": "pass", "stopped_at": "stage1"},
        params={"model": "gemini-3.5-flash-lite", "tools_sha": "a56c8c139d05"},
        metrics={"pass_rate": 1.0})
    record = runs.run_to_record(run, load_dict)

    assert loaded == [f"{run.info.artifact_uri}/gate_result.json"]
    assert loaded[0].endswith("/gate_result.json")
    assert record["tags"] == {"gate": "pass", "stopped_at": "stage1"}  # MLflow が付けたタグは残さない
    assert record["start_time"] == "2026-12-13T05:12:34+00:00"
    assert datetime.fromisoformat(record["start_time"]) == START
    assert record["rounds"] == rounds
    assert (record["name"], record["run_id"], record["status"]) == ("abc1234", "run-1", "FINISHED")
    assert record["params"] == {"model": "gemini-3.5-flash-lite", "tools_sha": "a56c8c139d05"}
    assert record["metrics"] == {"pass_rate": 1.0}
    json.dumps(record, ensure_ascii=False)  # JSON に書ける
    # ミリ秒は切り捨てる（秒精度）
    assert runs.run_to_record(make_run(start_time=START_MS + 999), load_dict)["start_time"] == "2026-12-13T05:12:34+00:00"


@pytest.mark.parametrize("error", [FileNotFoundError("gate_result.json"), OSError("読めません"), RuntimeError("MLflow の例外")])
def test_run_to_record_without_gate_result(error):
    """段階0だけの run やエラーの run には、gate_result.json が無い。どんな例外でも、rounds は None になる。"""
    def load_dict(uri):
        raise error

    record = runs.run_to_record(make_run(tags={"gate": "pass", "stopped_at": "stage0"}), load_dict)
    assert record["rounds"] is None
    assert record["tags"] == {"gate": "pass", "stopped_at": "stage0"}


def test_run_to_record_without_rounds_key():
    """gate_result.json があっても rounds が無ければ None。タグは、あるものだけ残る。"""
    record = runs.run_to_record(make_run(tags={"gate": "error"}), lambda uri: {"fingerprint": {}})
    assert record["rounds"] is None
    assert record["tags"] == {"gate": "error"}


# ---------------------------------------------------------------- summarize_record
def test_summarize_record():
    rounds = [
        [make_answer(requests=2, searches=1, input_tokens=3000, output_tokens=200, cost_usd=0.0010, latency_sec=2.0,
                     model_version="gemini-3.5-flash-lite-002"),
         make_answer(requests=3, searches=2, input_tokens=4000, output_tokens=300, cost_usd=0.0020, latency_sec=3.0),
         # 出典はあるが、根拠の回が違う
         make_answer(passed=False, checks=make_checks(expected_lecture=False), requests=2, searches=1,
                     input_tokens=3500, output_tokens=100, cost_usd=0.0015, latency_sec=1.0)],
        [make_answer(requests=2, searches=1, input_tokens=3100, output_tokens=220, cost_usd=0.0011, latency_sec=2.5),
         make_answer(requests=3, searches=2, input_tokens=4100, output_tokens=320, cost_usd=0.0021, latency_sec=4.0,
                     model_version="gemini-3.5-flash-lite-002"),
         # 出典なし
         make_answer(passed=False, checks=make_checks(citation=False, expected_lecture=False), requests=2, searches=1,
                     input_tokens=3300, output_tokens=160, cost_usd=0.0013, latency_sec=2.0)],
    ]
    s = runs.summarize_record({"rounds": rounds})

    assert s["n"] == 6
    assert s["passed"] == 4
    assert s["citation"] == 5
    assert s["requests_per_q"] == pytest.approx(14 / 6)
    assert s["searches_per_q"] == pytest.approx(8 / 6)
    assert s["input_tokens_per_q"] == pytest.approx(21000 / 6)
    assert s["output_tokens_per_q"] == pytest.approx(1300 / 6)
    assert s["latency_mean"] == pytest.approx(14.5 / 6)
    assert s["latency_median"] == pytest.approx(2.25)  # 1.0 2.0 2.0 2.5 3.0 4.0 の真ん中
    assert s["latency_max"] == 4.0
    assert s["cost_per_q"] == pytest.approx(0.0090 / 6)
    assert s["model_versions"] == ["gemini-3.5-flash-lite", "gemini-3.5-flash-lite-002"]  # 重複なし・並べ替え済み


def test_summarize_record_without_cost_or_rounds():
    no_cost = [[make_answer(cost_usd=None), make_answer(cost_usd=None)]]
    assert runs.summarize_record({"rounds": no_cost})["cost_per_q"] is None
    assert runs.summarize_record({"rounds": None}) is None
    assert runs.summarize_record({"rounds": []}) is None


# ---------------------------------------------------------------- baseline_summary
def test_baseline_summary(fixed_baseline):
    s = runs.baseline_summary()
    assert (s["n"], s["passed"], s["citation"]) == (9, 9, 9)  # 3 回 × 退行ケース 3 件
    assert s["requests_per_q"] == pytest.approx(2.3333333)  # 1 問あたりの平均が、そのまま入っている
    assert s["searches_per_q"] == pytest.approx(1.3333333)
    assert s["input_tokens_per_q"] == pytest.approx(31980 / 9)  # 合計を n で割る
    assert s["output_tokens_per_q"] == pytest.approx(1864 / 9)
    assert s["latency_mean"] == pytest.approx(2.5877777)
    assert s["latency_median"] is None and s["latency_max"] is None
    assert s["cost_per_q"] == pytest.approx(0.014254 / 9)
    assert (s["model_versions"], s["model"], s["tools_sha"]) == (["gemini-3.5-flash-lite"], "gemini-3.5-flash-lite", "a56c8c139d05")


# ---------------------------------------------------------------- table
def test_table(tmp_path, fixed_baseline):
    full = make_record("fix-citation", tags={"gate": "fail", "stopped_at": "stage1"}, rounds=[[
        make_answer(requests=2, input_tokens=3000, output_tokens=200, cost_usd=0.0010, latency_sec=2.0),
        make_answer(passed=False, requests=3, input_tokens=3001, output_tokens=201, cost_usd=0.0021, latency_sec=3.0)]])
    stage0 = make_record("stage0-only", start_time="2026-12-13T05:20:00+00:00", tags={"gate": "pass", "stopped_at": "stage0"})
    bare = make_record("no-tags", tags={}, params={})
    path = tmp_path / "runs.json"
    write_runs_json(path, [full, stage0, bare])

    lines = runs.table(path).splitlines()

    assert lines[0] == HEADER
    assert len(lines) == 2 + 1 + 3  # 見出し・区切り・ベースライン・run 3 件
    assert all(len(cells(line)) == 14 for line in lines)
    assert cells(lines[1]) == ["---"] * 14
    assert cells(lines[2]) == BASELINE_ROW
    # 回答があれば、集計が入る。トークンは四捨五入（3000.5 → 3001、200.5 → 201）
    assert cells(lines[3]) == ["fix-citation", "2026-12-13 05:12:34", "gemini-3.5-flash-lite", "gemini-3.5-flash-lite",
                               "a56c8c139d05", "fail", "1/2", "2/2", "2.50", "1.00", "3001", "201", "2.5 / 2.5 / 3.0", "0.00155"]
    # 段階0だけの run は、集計の列がすべて「—」。判定に注記が付く
    assert cells(lines[4]) == ["stage0-only", "2026-12-13 05:20:00", "gemini-3.5-flash-lite", "—", "a56c8c139d05",
                               "pass（段階0のみ）"] + ["—"] * 8
    # 条件もタグも無い run は、わかる項目だけ出す
    assert cells(lines[5]) == ["no-tags", "2026-12-13 05:12:34"] + ["—"] * 12


def test_table_escapes_pipe_in_run_name(tmp_path, fixed_baseline):
    path = tmp_path / "runs.json"
    write_runs_json(path, [make_record("a|b")])
    row = runs.table(path).splitlines()[-1]
    assert len(cells(row)) == 14 and cells(row)[0] == "a\\|b"  # 表の区切りと紛れない


def test_table_with_real_data_files(tmp_path):
    """実物のベースラインと退行ケースで、ベースラインの行が作れる（数値は固定しない）。"""
    path = tmp_path / "runs.json"
    write_runs_json(path, [])
    lines = runs.table(path).splitlines()
    assert len(lines) == 3 and cells(lines[2])[0] == "ベースライン（講師）"
    assert all(len(cells(line)) == 14 for line in lines)


# ---------------------------------------------------------------- recheck
def test_format_pages():
    assert runs.format_pages({(2, 52), (2, 51), (3, 12)}) == "第2回 p.51・p.52、第3回 p.12"
    assert runs.format_pages(set()) == "なし"


def test_recheck(tmp_path):
    """run A は 3 回答（取得したページを出典にした回答・取得していない p.99 を出典にした回答・出典の無い回答）。run B は rounds が None。"""
    cited_and_retrieved = make_answer(id="lec02-lora", answer="元の重みは固定します（第2回・PDF p.52）", retrieved=[[2, 52]])
    no_citation = make_answer(id="lec02-lora", answer="元の重みは固定します。", retrieved=[[2, 52]],
                              checks=make_checks(citation=False, expected_lecture=False))
    unsearched = make_answer(id="lec02-lora", answer="元の重みは固定します（第2回・PDF p.99）", retrieved=[[2, 52]])
    path = tmp_path / "runs.json"
    write_runs_json(path, [make_record("A", rounds=[[cited_and_retrieved, no_citation], [unsearched]]), make_record("B")])

    out = runs.recheck(path)
    lines = out.splitlines()

    assert lines[0] == "| run | 回答 | 出典のある回答 | 出典のページ ✓ | 保存した判定との食い違い |"
    assert lines[1] == "| --- | --- | --- | --- | --- |"
    assert lines[2] == "| A | 3 | 2 | 2/3 | 0 |"  # 出典の無い回答は、このルールでは落とさない（「出典」のルールが落とす）
    assert lines[3] == "| 合計 | 3 | 2 | 2/3 | 0 |"
    assert lines[4:7] == ["", "### 検索していないページを出典にした回答", ""]
    assert lines[7:] == ["- A（2 回目）lec02-lora：出典 第2回 p.99 ／ 取得 第2回 p.52 ／ 検索していない 第2回 p.99"]
    assert "検索していない 第2回 p.99" in out
    assert "| B |" not in out and "- B（" not in out  # rounds の無い run は飛ばす


def test_recheck_lists_pages_of_one_citation(tmp_path):
    """1 つの出典の複数ページは、「第2回 p.51・p.52」の形で、出典・取得・検索していないページに並べる。"""
    ok = make_answer(id="lec02-lora", answer="固定します（第2回・PDF p.52）", retrieved=[[2, 52], [2, 53]])
    bad = make_answer(id="lec02-lora", answer="固定します（第2回・PDF p.51, p.52）", retrieved=[[2, 52], [2, 53]])
    path = tmp_path / "runs.json"
    write_runs_json(path, [make_record("予備モデル", rounds=[[ok], [bad]])])

    lines = runs.recheck(path).splitlines()

    assert lines[2] == "| 予備モデル | 2 | 2 | 1/2 | 0 |"
    assert lines[-1] == "- 予備モデル（2 回目）lec02-lora：出典 第2回 p.51・p.52 ／ 取得 第2回 p.52・p.53 ／ 検索していない 第2回 p.51"


def test_recheck_counts_mismatch_with_saved_citation(tmp_path):
    """保存した判定は「出典なし」なのに、回答には出典がある。保存した判定が、今の CITATION と合っていない。"""
    stale = make_answer(checks=make_checks(citation=False))
    path = tmp_path / "runs.json"
    write_runs_json(path, [make_record("A", rounds=[[stale]])])

    assert runs.recheck(path).splitlines()[2] == "| A | 1 | 1 | 1/1 | 1 |"


def test_recheck_counts_mismatch_with_saved_pages_check(tmp_path):
    """保存した checks に「出典のページ」の判定があるときは、かけ直した結果と比べる。"""
    unsearched = {"answer": "固定します（第2回・PDF p.99）", "retrieved": [[2, 52]]}
    same = make_answer(**unsearched, checks=make_checks(cited_pages_retrieved=False))  # かけ直しても不合格。食い違わない
    differs = make_answer(**unsearched, checks=make_checks(cited_pages_retrieved=True))  # 保存は合格で、かけ直すと不合格
    path = tmp_path / "runs.json"
    write_runs_json(path, [make_record("A", rounds=[[same, differs]])])

    assert runs.recheck(path).splitlines()[2] == "| A | 2 | 2 | 0/2 | 1 |"


def test_recheck_without_unsearched_pages(tmp_path):
    """検索していないページを出典にした回答が無ければ「なし」。run の名前は cell() を通すので、| は \\| になる。"""
    path = tmp_path / "runs.json"
    write_runs_json(path, [make_record("a|b", rounds=[[make_answer()]])])

    lines = runs.recheck(path).splitlines()

    assert lines[2] == "| a\\|b | 1 | 1 | 1/1 | 0 |"
    assert lines[-3:] == ["### 検索していないページを出典にした回答", "", "なし"]


def test_recheck_without_any_answers(tmp_path):
    """回答のある run が 1 つも無いときも、合計の行つきの表を返す。"""
    path = tmp_path / "runs.json"
    write_runs_json(path, [make_record("B")])

    lines = runs.recheck(path).splitlines()

    assert lines[2] == "| 合計 | 0 | 0 | 0/0 | 0 |" and lines[-1] == "なし"


# ---------------------------------------------------------------- export
def test_export(tmp_path, monkeypatch, capsys, fixed_baseline):
    db = tmp_path / "mlflow.db"
    db.touch()
    monkeypatch.setattr(runs, "MLFLOW_DB", db)
    params = {"model": "gemini-3.5-flash-lite", "tools_sha": "a56c8c139d05"}
    stage1 = make_run("a1b2c3d", "r1", START_MS, tags={"gate": "pass", "stopped_at": "stage1"}, params=params)
    stage0 = make_run("e4f5a6b", "r2", START_MS + 60_000, tags={"gate": "pass", "stopped_at": "stage0"}, params=params)
    failed = make_run("c7d8e9f", "r3", START_MS + 120_000, status="FAILED", tags={"gate": "error", "stopped_at": "stage1"})
    rounds = [[make_answer()], [make_answer()]]
    calls = install_fake_mlflow(monkeypatch, types.SimpleNamespace(experiment_id="7"), [stage1, stage0, failed],
                                {f"{stage1.info.artifact_uri}/gate_result.json": {"fingerprint": {}, "rounds": rounds}})
    out = tmp_path / "results" / "runs.json"  # 親のフォルダは、まだ無い

    assert runs.export(out) == 0

    raw = out.read_text(encoding="utf-8")
    data = json.loads(raw)
    assert raw.endswith("\n") and "第1回" in raw  # 日本語はエスケープしない
    assert data["experiment"] == "lec08-gate"
    datetime.fromisoformat(data["exported_at"])
    assert [r["name"] for r in data["runs"]] == ["a1b2c3d", "e4f5a6b", "c7d8e9f"]
    assert [r["rounds"] for r in data["runs"]] == [rounds, None, None]
    assert data["runs"][0]["start_time"] == "2026-12-13T05:12:34+00:00"
    assert data["runs"][2]["status"] == "FAILED" and data["runs"][2]["tags"] == {"gate": "error", "stopped_at": "stage1"}
    # MLflow への問い合わせ
    assert calls.tracking_uri == f"sqlite:///{db}"
    assert calls.experiment_names == ["lec08-gate"]
    assert calls.searches == [(["7"], {"order_by": ["attributes.start_time ASC"], "max_results": 1000})]
    assert all(uri.endswith("/gate_result.json") for uri in calls.loaded) and len(calls.loaded) == 3
    # 表示は、書いた件数と、そのあとの表
    printed = capsys.readouterr().out
    assert "[export] 3 件の run を" in printed and "runs.json に書きました" in printed
    assert HEADER in printed and "ベースライン（講師）" in printed and "a1b2c3d" in printed
    assert "pass（段階0のみ）" in printed


def test_display_path(tmp_path):
    assert runs.display_path(runs.RUNS_JSON) == "lectures/08/results/runs.json"  # ROOT からの相対
    assert runs.display_path(tmp_path / "runs.json") == str(tmp_path / "runs.json")  # ROOT の外は、そのまま


def test_export_without_db(tmp_path, monkeypatch, capsys):
    install_fake_mlflow(monkeypatch, None, [], {})  # mlflow は読み込める。無いのは記録（DB）だけ
    monkeypatch.setattr(runs, "MLFLOW_DB", tmp_path / "none" / "mlflow.db")
    out = tmp_path / "runs.json"

    assert runs.export(out) == 1

    assert not out.exists()
    printed = capsys.readouterr().out
    assert "MLflow の記録（.cache/mlflow/mlflow.db）がありません" in printed


def test_export_without_mlflow(tmp_path, monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "mlflow", None)  # import mlflow が ImportError になる
    out = tmp_path / "runs.json"

    assert runs.export(out) == 1

    assert not out.exists()
    assert "mlflow が見つかりません。uv run --with mlflow==3.18.0 を付けて流してください" in capsys.readouterr().out


def test_export_without_experiment(tmp_path, monkeypatch, capsys):
    db = tmp_path / "mlflow.db"
    db.touch()
    monkeypatch.setattr(runs, "MLFLOW_DB", db)
    install_fake_mlflow(monkeypatch, None, [], {})  # get_experiment_by_name が None を返す
    out = tmp_path / "runs.json"

    assert runs.export(out) == 1

    assert not out.exists()
    assert "lec08-gate" in capsys.readouterr().out


# ---------------------------------------------------------------- main
def test_main_table_without_runs_json(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(runs, "RUNS_JSON", tmp_path / "none.json")  # 既定の置き場所にも runs.json が無い
    assert runs.main(["table"]) == 1
    assert "runs.json がありません。先に export を流してください" in capsys.readouterr().out


def test_main_table_without_baseline(tmp_path, monkeypatch, capsys):
    """runs.json があってベースラインが無いときは、runs.json のせいにしない。"""
    path = tmp_path / "runs.json"
    write_runs_json(path, [])
    missing = tmp_path / "no_baseline.json"
    monkeypatch.setattr(runs, "BASELINE", missing)

    assert runs.main(["table", "--runs", str(path)]) == 1

    printed = capsys.readouterr().out
    assert str(missing) in printed and "runs.json がありません" not in printed


def test_main_recheck_without_runs_json(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(runs, "RUNS_JSON", tmp_path / "none.json")  # 既定の置き場所にも runs.json が無い
    assert runs.main(["recheck"]) == 1
    assert "runs.json がありません。先に export を流してください" in capsys.readouterr().out


def test_main_recheck(tmp_path, capsys):
    path = tmp_path / "runs.json"
    write_runs_json(path, [make_record("A", rounds=[[make_answer()]])])

    assert runs.main(["recheck", "--runs", str(path)]) == 0

    printed = capsys.readouterr().out
    assert "| A | 1 | 1 | 1/1 | 0 |" in printed and "### 検索していないページを出典にした回答" in printed


def test_main_export_then_table(tmp_path, monkeypatch, capsys, fixed_baseline):
    db = tmp_path / "mlflow.db"
    db.touch()
    monkeypatch.setattr(runs, "MLFLOW_DB", db)
    run = make_run("abc1234", tags={"gate": "pass", "stopped_at": "stage1"},
                   params={"model": "gemini-3.5-flash-lite", "tools_sha": "a56c8c139d05"})
    install_fake_mlflow(monkeypatch, types.SimpleNamespace(experiment_id="1"), [run],
                        {f"{run.info.artifact_uri}/gate_result.json": {"rounds": [[make_answer()]]}})
    out = tmp_path / "runs.json"

    assert runs.main(["export", "--out", str(out)]) == 0
    capsys.readouterr()
    assert runs.main(["table", "--runs", str(out)]) == 0

    row = capsys.readouterr().out.splitlines()[-1]
    assert cells(row)[:2] == ["abc1234", "2026-12-13 05:12:34"] and cells(row)[6:8] == ["1/1", "1/1"]
