"""第8回 宿題：品質ゲートが MLflow に記録した run を、JSON に書き出して表にする。

使い方（リポジトリの一番上で）:
    uv run --with mlflow==3.18.0 python lectures/08/runs.py export   # .cache/mlflow → lectures/08/results/runs.json
    python lectures/08/runs.py table                                 # runs.json → Markdown の表（講師のベースラインの行つき）
    python lectures/08/runs.py recheck                               # 保存した回答に、今のゲートの「出典のページ」のルールをかけ直す

export は、MLflow に記録した run を古い順に読み、条件（params）・結果（metrics）・回答ごとの結果（rounds）を runs.json に書く。
書いたあと、table と同じ表も表示する。MLflow が要るのは export だけで、table は標準ライブラリだけで動く。
rounds は、run に保存した gate_result.json から読む。段階0だけの run やエラーで止まった run には無いので、None になる。
"""

import argparse
import json
import statistics
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))  # recheck で `from app.gate import …` を使うため

RUNS_JSON = ROOT / "lectures/08/results/runs.json"
BASELINE = ROOT / "data/eval/lec08_baseline.json"
REGRESSION = ROOT / "data/eval/lec08_regression.jsonl"  # ベースラインの回答の数（退行ケースの数 × 回数）を数えるのに使う
MLFLOW_DB = ROOT / ".cache/mlflow/mlflow.db"
EXPERIMENT = "lec08-gate"

DASH = "—"
COLUMNS = ["run", "時刻（UTC）", "モデル", "model_version", "tools_sha", "判定", "合格", "出典", "応答/問", "検索/問",
           "入力トークン/問", "出力トークン/問", "時間 平均/中央値/最大（秒）", "費用/問（USD）"]
RECHECK_COLUMNS = ["run", "回答", "出典のある回答", "出典のページ ✓", "保存した判定との食い違い"]


# ---------------------------------------------------------------- 書き出し（export）
def run_to_record(run, load_dict) -> dict:
    """MLflow の Run を、JSON に書ける辞書にする。回答ごとの結果（rounds）は、run に保存した gate_result.json から読む。"""
    info, data = run.info, run.data
    started = datetime.fromtimestamp(info.start_time // 1000, tz=timezone.utc)  # start_time はミリ秒の epoch
    try:
        rounds = load_dict(f"{info.artifact_uri}/gate_result.json")["rounds"]
    except Exception:
        # 段階0だけの run やエラーの run には gate_result.json が無い。MLflow が出す例外の型は一定でないので Exception で受ける
        rounds = None
    return {
        "name": info.run_name,
        "run_id": info.run_id,
        "start_time": started.isoformat(timespec="seconds"),
        "status": info.status,
        "tags": {key: data.tags[key] for key in ("gate", "stopped_at") if key in data.tags},
        "params": dict(data.params),
        "metrics": dict(data.metrics),
        "rounds": rounds,
    }


def display_path(path: Path) -> str:
    """ROOT からの相対パス。ROOT の外にあるときは、そのまま返す。"""
    try:
        return path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return str(path)


def export(out: Path = RUNS_JSON) -> int:
    """MLflow の run を古い順に読んで out（runs.json）に書き、続けて表を表示する。"""
    try:
        import mlflow
        from mlflow import MlflowClient
        from mlflow.artifacts import load_dict
    except ImportError:
        print("mlflow が見つかりません。uv run --with mlflow==3.18.0 を付けて流してください")
        return 1
    if not MLFLOW_DB.exists():
        print("MLflow の記録（.cache/mlflow/mlflow.db）がありません。リポジトリの一番上で流してください")
        return 1
    mlflow.set_tracking_uri(f"sqlite:///{MLFLOW_DB}")
    client = MlflowClient()
    exp = client.get_experiment_by_name(EXPERIMENT)
    if exp is None:
        print(f"experiment「{EXPERIMENT}」がありません。先に uv run --with mlflow==3.18.0 python -m app.gate で run を記録してください")
        return 1
    found = client.search_runs([exp.experiment_id], order_by=["attributes.start_time ASC"], max_results=1000)
    records = [run_to_record(run, load_dict) for run in found]
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({
        "exported_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "experiment": EXPERIMENT,
        "runs": records,
    }, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"[export] {len(records)} 件の run を {display_path(out)} に書きました")
    print()
    print(table(out))
    return 0


# ---------------------------------------------------------------- 集計
def summarize_record(record: dict) -> dict | None:
    """run の rounds（回ごとのリストのリスト）から、表に出す集計を作る。rounds が無い run は None。"""
    answers = [r for one_round in record.get("rounds") or [] for r in one_round]
    if not answers:
        return None

    def mean(key):
        return statistics.mean(r[key] for r in answers)

    latencies = [r["latency_sec"] for r in answers]
    costs = [r["cost_usd"] for r in answers if r["cost_usd"] is not None]
    return {
        "n": len(answers),
        "passed": sum(1 for r in answers if r["passed"]),
        "citation": sum(1 for r in answers if r["checks"]["citation"]),
        "requests_per_q": mean("requests"),
        "searches_per_q": mean("searches"),
        "input_tokens_per_q": mean("input_tokens"),
        "output_tokens_per_q": mean("output_tokens"),
        "latency_mean": statistics.mean(latencies),
        "latency_median": statistics.median(latencies),
        "latency_max": max(latencies),
        # 費用は、記録のある分の合計 ÷ 回答の数。すべて None（料金が分からないモデル）なら None
        "cost_per_q": sum(costs) / len(answers) if costs else None,
        "model_versions": sorted({r["model_version"] for r in answers if r["model_version"]}),
    }


def baseline_summary() -> dict:
    """講師のベースライン（data/eval/lec08_baseline.json）を、summarize_record と同じ形の辞書にする。

    ベースラインには回答ごとの結果が無く、metrics の集計だけがある。平均しか無いので、中央値と最大は None にする。
    表の 1 行目に使う model・tools_sha・measured_at も入れておく。
    """
    base = json.loads(BASELINE.read_text(encoding="utf-8"))
    metrics = base["metrics"]
    cases = [line for line in REGRESSION.read_text(encoding="utf-8").splitlines() if line.strip()]
    n = base["repeat"] * len(cases)
    cost = metrics.get("cost_usd")
    return {
        "n": n,
        "passed": round(metrics["pass_rate"] * n),
        "citation": round(metrics["citation_rate"] * n),
        # 応答・検索は metrics に 1 問あたりの平均で入っている。トークンと費用は合計なので n で割る
        "requests_per_q": metrics["requests_per_question"],
        "searches_per_q": metrics["searches_per_question"],
        "input_tokens_per_q": metrics["input_tokens"] / n,
        "output_tokens_per_q": metrics["output_tokens"] / n,
        "latency_mean": metrics["latency_sec"],
        "latency_median": None,
        "latency_max": None,
        "cost_per_q": cost / n if cost is not None else None,
        "model_versions": list(base["model_version"]),
        "model": base["fingerprint"]["model"],
        "tools_sha": base["fingerprint"]["tools_sha"],
        "measured_at": base["measured_at"],
    }


# ---------------------------------------------------------------- 表（table）
def cell(value) -> str:
    """表の 1 マスの文字列。値が無い（None や空）ときは「—」。| は表の区切りと紛れないよう \\| にする。"""
    text = "" if value is None else str(value)
    return text.replace("|", "\\|") if text else DASH


def short_time(iso: str) -> str:
    """ISO 8601 の時刻を `2026-12-13 05:12:34` の形にする（UTC のまま）。"""
    return iso[:19].replace("T", " ")


def summary_cells(summary: dict | None) -> list[str]:
    """集計を、表の 8 マス（合格・出典・応答・検索・入力・出力・時間・費用）にする。集計が無ければ、すべて「—」。"""
    if summary is None:
        return [DASH] * 8

    def number(value, spec):
        return DASH if value is None else format(value, spec)

    return [
        f"{summary['passed']}/{summary['n']}",
        f"{summary['citation']}/{summary['n']}",
        f"{summary['requests_per_q']:.2f}",
        f"{summary['searches_per_q']:.2f}",
        # トークンは整数に四捨五入する（組み込みの round は .5 を偶数側に丸めるので使わない）
        str(int(summary["input_tokens_per_q"] + 0.5)),
        str(int(summary["output_tokens_per_q"] + 0.5)),
        " / ".join(number(summary[key], ".1f") for key in ("latency_mean", "latency_median", "latency_max")),
        number(summary["cost_per_q"], ".5f"),
    ]


def table(runs_json: Path = RUNS_JSON) -> str:
    """runs.json を Markdown の表にして返す。1 行目は講師のベースライン。runs.json が無ければ FileNotFoundError。"""
    data = json.loads(runs_json.read_text(encoding="utf-8"))
    base = baseline_summary()
    rows = [["ベースライン（講師）", base["measured_at"][:10], base["model"], ", ".join(base["model_versions"]),
             base["tools_sha"], DASH, *summary_cells(base)]]
    for record in data["runs"]:
        summary = summarize_record(record)
        params, tags = record["params"], record["tags"]
        verdict = tags.get("gate", DASH) + ("（段階0のみ）" if tags.get("stopped_at") == "stage0" else "")
        rows.append([record["name"], short_time(record["start_time"]), params.get("model"),
                     ", ".join(summary["model_versions"]) if summary else None, params.get("tools_sha"),
                     verdict, *summary_cells(summary)])
    lines = [COLUMNS, ["---"] * len(COLUMNS), *rows]
    return "\n".join("| " + " | ".join(cell(value) for value in line) + " |" for line in lines)


# ---------------------------------------------------------------- かけ直し（recheck）
def format_pages(pages) -> str:
    """(回, ページ) の集まりを `第2回 p.51・p.52、第3回 p.12` の形にする。空なら「なし」。"""
    by_lecture: dict[int, list[str]] = {}
    for lecture, page in sorted(pages):
        by_lecture.setdefault(lecture, []).append(f"p.{page}")
    return "、".join(f"第{lecture}回 {'・'.join(labels)}" for lecture, labels in by_lecture.items()) or "なし"


def recheck(runs_json: Path = RUNS_JSON) -> str:
    """保存した回答に、今のゲートの「出典のページ」のルールをかけ直し、Markdown で返す。runs.json が無ければ FileNotFoundError。

    run ごとに、回答の数・出典のある回答の数・新しいルールで合格の数・保存した判定との食い違いの数を数える。
    食い違いは、次のどちらかに当てはまる回答の数。
      (a) 今の CITATION で出典の有無をかけ直すと、保存した checks["citation"] と違う
      (b) 保存した checks に cited_pages_retrieved があり、それがかけ直した結果と違う
    表のあとに、検索していないページを出典にした回答を 1 件ずつ並べる。rounds の無い run は飛ばす。
    """
    from app.gate import CITATION, cited_pages

    def row(label, count: Counter) -> list:
        return [label, count["answers"], count["cited"], f"{count['passed']}/{count['answers']}", count["differs"]]

    data = json.loads(runs_json.read_text(encoding="utf-8"))
    rows, notes = [], []
    total = Counter()
    for record in data["runs"]:
        count = Counter()
        for round_no, one_round in enumerate(record.get("rounds") or [], 1):
            for r in one_round:
                pages = cited_pages(r["answer"])
                retrieved = {tuple(p) for p in r["retrieved"]}
                missing = sorted(pages - retrieved)
                saved = r["checks"]
                differs_citation = bool(CITATION.findall(r["answer"])) != saved["citation"]
                differs_pages = "cited_pages_retrieved" in saved and saved["cited_pages_retrieved"] != (not missing)
                count["answers"] += 1
                count["cited"] += bool(pages)
                count["passed"] += not missing
                count["differs"] += differs_citation or differs_pages
                if missing:
                    notes.append(f"- {record['name']}（{round_no} 回目）{r['id']}：出典 {format_pages(pages)} ／ "
                                 f"取得 {format_pages(retrieved)} ／ 検索していない {format_pages(missing)}")
        if count["answers"]:
            rows.append(row(record["name"], count))
            total.update(count)
    lines = [RECHECK_COLUMNS, ["---"] * len(RECHECK_COLUMNS), *rows, row("合計", total)]
    text = "\n".join("| " + " | ".join(cell(value) for value in line) + " |" for line in lines)
    return "\n".join([text, "", "### 検索していないページを出典にした回答", "", *(notes or ["なし"])])


# ---------------------------------------------------------------- 実行
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="品質ゲートが MLflow に記録した run を、JSON に書き出して表にする")
    commands = parser.add_subparsers(dest="command", required=True)
    export_parser = commands.add_parser("export", help="MLflow の run を runs.json に書き出し、表も表示する（mlflow が必要）")
    export_parser.add_argument("--out", type=Path, default=RUNS_JSON, help="書き出す先（既定 lectures/08/results/runs.json）")
    table_parser = commands.add_parser("table", help="runs.json を Markdown の表にする（講師のベースラインの行つき）")
    table_parser.add_argument("--runs", type=Path, default=RUNS_JSON, help="読む runs.json（既定 lectures/08/results/runs.json）")
    recheck_parser = commands.add_parser("recheck", help="保存した回答に、今のゲートの「出典のページ」のルールをかけ直す")
    recheck_parser.add_argument("--runs", type=Path, default=RUNS_JSON, help="読む runs.json（既定 lectures/08/results/runs.json）")
    args = parser.parse_args(argv)

    if args.command == "export":
        return export(args.out)
    try:
        print(table(args.runs) if args.command == "table" else recheck(args.runs))
    except FileNotFoundError as e:
        # ベースラインなど runs.json 以外が無いときに、runs.json のせいにしない
        missing = Path(e.filename) if e.filename else args.runs
        print("runs.json がありません。先に export を流してください" if missing == args.runs else f"{missing} がありません")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
