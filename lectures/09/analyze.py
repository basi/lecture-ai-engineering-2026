"""第9回 宿題：展開した結果と判定から、判定用の資料・集計・表を作る（手元の Mac 用）。

使い方:
    python3 -I lectures/09/analyze.py sheet --label base [--srv A] [--t 1] [--out-dir DIR]   # 判定用の資料（Markdown）を書く
    python3 -I lectures/09/analyze.py block 5c848660 [PREFIX ...]                          # block の本文を標準出力に出す
    python3 -I lectures/09/analyze.py stats --label base[,adv] [--judgments PATH] [--json]   # 件数・秒数・トークン・判定を数える
    python3 -I lectures/09/analyze.py table --label step2,base [--srv A] [--t 1]             # answer.md の「質問と判定」の表の行
    python3 -I lectures/09/analyze.py diff --a step2,base:A --b adv:A                        # 2 つの run の判定を比べる

入力:
    結果  lectures/09/results/<label>.jsonl（runs.py ingest が書く。1 問 1 行）
    質問  lectures/09/questions.jsonl
    判定  .agent/lec09/grading/judgments.jsonl（Claude が書く。1 行 {"label","id","t","srv","verdict","category","memo"}）
    索引  notebooks/aie-index-gemini.zip の data/index.sqlite（block だけが読む。ディスクに展開せず、メモリ上で読む）

標準ライブラリだけで動く（Python 3.11 以上）。自分以外のファイルを import しないので、-I で動く。
教材の本文（索引の content）は、block の標準出力にだけ出す。どのファイルにも書かない（sheet・stats・table・diff は索引を開かない）。
エラーと注意書きは標準エラーに出す（標準出力は、表・JSON・本文だけにしておく）。

終了コード:
    0 正常
    1 引数やファイルの誤り（結果が無い、label が違う、判定の verdict が ○△× でない、など）
    130 Ctrl+C
"""

import argparse
import json
import os
import re
import sqlite3
import statistics
import sys
import zipfile
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RESULTS_DIR = HERE / "results"
QUESTIONS_PATH = HERE / "questions.jsonl"
GRADING_DIR = ROOT / ".agent" / "lec09" / "grading"
JUDGMENTS_PATH = GRADING_DIR / "judgments.jsonl"
INDEX_ZIP = ROOT / "notebooks" / "aie-index-gemini.zip"
INDEX_MEMBER = "data/index.sqlite"

SERVER_NAMES = ("A", "B")
LABEL_RE = re.compile(r"\w[\w.-]*")
WARMUP_ID = "q00"          # STEP 1 で画面から送る質問。table には入れない
MIN_PREFIX = 4             # block に渡す先頭の字数の下限（短いと、候補が何十件も出てしまう）
VERDICTS = ("○", "△", "×")
# 書き間違えやすい字を、○△× にそろえる（とくに「〇」U+3007 は、「○」U+25CB と見分けにくい）
VERDICT_ALIASES = {"〇": "○", "◯": "○", "o": "○", "O": "○", "▲": "△", "Δ": "△",
                   "x": "×", "X": "×", "ｘ": "×", "✕": "×", "✗": "×", "✖": "×"}
UNJUDGED = "未判定"
NO_CATEGORY = "（分類なし）"
VIEWPOINT_SHORT = {"手順・コマンド": "手順", "回をまたぐ": "回またぎ", "数字・期限": "数字",
                   "条件": "条件", "用語・概念": "用語", "資料にない": "資料に無い"}
METRICS = (("seconds", "s", "秒数(s)"), ("input_tokens", "in", "入力トークン(in)"), ("output_tokens", "out", "出力トークン(out)"))


# ---------------------------------------------------------------- 部品
class Stop(Exception):
    """処理を止める。code が終了コード、message が標準エラーに出す文。"""

    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


class UsageError(Stop):
    """引数やファイルの誤り（終了コード 1）。"""

    def __init__(self, message: str):
        super().__init__(1, message)


def say(text: str = "") -> None:
    print(text, flush=True)


def warn(text: str) -> None:
    """注意書き。標準出力は、表・JSON・本文だけにしておきたいので、標準エラーに出す。"""
    print(text, file=sys.stderr, flush=True)


def is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def fmt(value) -> str:
    """数を読みやすくする。None は -、整数の値は整数、小数は 2 桁（:g だと 1234567 が 1.23457e+06 になるので使わない）。"""
    if value is None:
        return "-"
    return str(int(value)) if float(value).is_integer() else f"{value:.2f}"


def norm(value):
    """JSON に書く数。整数の値は整数に、小数は 3 桁に丸める（None はそのまま）。"""
    if value is None:
        return None
    return int(value) if float(value).is_integer() else round(float(value), 3)


def ratio(top, bottom):
    """top ÷ bottom。bottom が 0 か無いときは None。"""
    return top / bottom if is_number(top) and is_number(bottom) and bottom else None


def signed(value, digits: int = 0) -> str:
    """符号つきの数（+3、-2、±0）。"""
    text = f"{value:+.{digits}f}"
    return f"±{text[1:]}" if float(text) == 0 else text


def fmt_ratio(value) -> str:
    """比を `0.742（-25.8%）` の形にする（None は -）。"""
    if value is None:
        return "-"
    return f"{value:.3f}（{signed((value - 1) * 100, 1)}%）"


def natural_key(text) -> tuple:
    """q2 が q10 より前に来るようにする並べ替えの鍵。"""
    return tuple((0, int(part), "") if part.isdigit() else (1, 0, part) for part in re.split(r"(\d+)", str(text)) if part)


def display_path(path: Path) -> str:
    """ROOT からの相対パス。ROOT の外にあるときは、そのまま返す。"""
    try:
        return Path(path).resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return str(path)


def read_jsonl(path: Path, what: str) -> list[dict]:
    """JSONL を辞書のリストにして返す。空行は飛ばす。

    JSON として読めない行や、オブジェクトでない行は UsageError にする（数を間違えないため、黙って飛ばさない）。
    行の区切りは \\n だけ（str.splitlines は U+2028 などでも切れてしまうので使わない）。
    """
    try:
        text = Path(path).read_text(encoding="utf-8-sig")  # エディターが BOM を付けていても読める
    except (OSError, UnicodeDecodeError):
        raise UsageError(f"{what} {display_path(path)} を読めません")
    rows = []
    for number_, line in enumerate(text.split("\n"), 1):
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except ValueError:
            raise UsageError(f"{what} {display_path(path)} の {number_} 行目が JSON として読めません")
        if not isinstance(row, dict):
            raise UsageError(f"{what} {display_path(path)} の {number_} 行目が JSON のオブジェクトではありません")
        rows.append(row)
    return rows


def parse_labels(text: str) -> list[str]:
    """`step2` や `step2,base` を label のリストにする。ファイル名に使うので、使える文字を絞る。"""
    labels = [item.strip() for item in text.split(",") if item.strip()]
    if not labels:
        raise UsageError("label を指定してください")
    for label in labels:
        if not LABEL_RE.fullmatch(label):
            raise UsageError(f"label に使えない文字があります: {label}（英数字・日本語・_ . - が使えます。先頭は . 以外）")
    return list(dict.fromkeys(labels))


def result_key(row: dict) -> tuple:
    """結果の 1 行（と判定の 1 行）を指す鍵 (label, id, t, srv)。"""
    return row.get("label"), str(row.get("id")), row.get("t"), row.get("srv")


def sort_key(row: dict) -> tuple:
    """id・t・srv の順に並べる鍵。"""
    t = row.get("t")
    return natural_key(row.get("id")), t if is_number(t) else 0, str(row.get("srv"))


# ---------------------------------------------------------------- 読み込み
def load_questions(path: Path) -> dict[str, dict]:
    """質問ファイル（1 行 1 問の JSON）を、{id: 質問} にして返す（ファイルの順）。足りないキーは空で補う。"""
    questions: dict[str, dict] = {}
    for row in read_jsonl(path, "質問ファイル"):
        qid = row.get("id")
        if not isinstance(qid, str):
            raise UsageError(f"質問ファイル {display_path(path)} に、文字列の id が無い行があります")
        questions[qid] = {
            "id": qid,
            "viewpoint": str(row.get("viewpoint") or ""),
            "question": str(row.get("question") or ""),
            "answerable": row.get("answerable") is not False,
            "gold": [str(item) for item in row.get("gold") or []],
            "must": [number_ for number_ in row.get("must") or [] if isinstance(number_, int)],
            "sources": [{"title": source.get("title"), "page": source.get("page"), "block_id": source.get("block_id")}
                        for source in row.get("sources") or [] if isinstance(source, dict)],
            "judge": str(row.get("judge") or ""),
        }
    return questions


def load_results(label: str, results_dir: Path) -> list[dict]:
    """results/<label>.jsonl の、その label の行を返す。ファイルが無い・行が無いときは UsageError。"""
    path = Path(results_dir) / f"{label}.jsonl"
    if not path.is_file():
        raise UsageError(f"label={label} の結果（{display_path(path)}）がありません。先に runs.py ingest で展開してください")
    rows = [row for row in read_jsonl(path, "結果ファイル") if row.get("label") == label]
    if not rows:
        raise UsageError(f"{display_path(path)} に label={label} の行がありません")
    return rows


def load_all_results(labels: list[str], results_dir: Path) -> dict[str, list[dict]]:
    return {label: load_results(label, results_dir) for label in labels}


def normalize_verdict(value, where: str) -> str:
    """verdict を ○△× にそろえる。空は ""（未判定）。知らない値は UsageError。"""
    text = "" if value is None else str(value).strip()
    text = VERDICT_ALIASES.get(text, text)
    if text and text not in VERDICTS:
        raise UsageError(f"判定ファイルの {where} の verdict が ○・△・× ではありません: {value!r}")
    return text


def load_judgments(path: Path, explicit: bool) -> dict[tuple, dict]:
    """判定ファイルを、{(label, id, t, srv): {verdict, category, memo}} にして返す。同じ鍵が重なっていたら、後の行を使う。

    ファイルが無いときは、path を明示していなければ空（すべて未判定）、明示していれば UsageError。
    verdict が空の行は、判定なしとして扱う（前の行の判定を消す）。
    """
    path = Path(path)
    if not path.exists():
        if explicit:
            raise UsageError(f"判定ファイル {display_path(path)} がありません")
        warn(f"-- 判定ファイル（{display_path(path)}）がありません。判定は未判定として数えます")
        return {}
    judgments: dict[tuple, dict] = {}
    for row in read_jsonl(path, "判定ファイル"):
        missing = [key for key in ("label", "id", "t", "srv") if key not in row]
        if missing:
            raise UsageError(f"判定ファイルの行にキー {', '.join(missing)} がありません: {json.dumps(row, ensure_ascii=False)[:80]}")
        t = row["t"]
        if isinstance(t, str) and t.strip().isdigit():
            t = int(t)                       # "1" と書かれていても、結果の t（整数）と照合できるようにする
        key = (str(row["label"]).strip(), str(row["id"]).strip(), t, str(row["srv"]).strip())
        verdict = normalize_verdict(row.get("verdict"), f"{key[0]} {key[1]} t{key[2]} {key[3]}")
        if not verdict:
            judgments.pop(key, None)
            continue
        judgments[key] = {"verdict": verdict, "category": str(row.get("category") or "").strip(),
                          "memo": str(row.get("memo") or "").strip()}
    return judgments


def pick_run(labels: list[str], results: dict[str, list[dict]], srv: str, t: int | None = None) -> dict[tuple, dict]:
    """labels の順に見て、(id, t) ごとに、srv（と t）が合う最初の行を選ぶ。同じ (id, t) が複数の label にあれば、先に書いた label を優先する。"""
    picked: dict[tuple, dict] = {}
    for label in labels:
        for row in results[label]:
            if row.get("srv") != srv or (t is not None and row.get("t") != t):
                continue
            picked.setdefault((str(row.get("id")), row.get("t")), row)
    return picked


# ---------------------------------------------------------------- 結果の 1 行を読む部品
def calls_of(record: dict) -> list[dict]:
    return [call for call in record.get("calls") or [] if isinstance(call, dict)]


def hits_of(call: dict) -> list[dict]:
    return [hit for hit in call.get("hits") or [] if isinstance(hit, dict)]


def cites_of(record: dict) -> list[dict]:
    return [cite for cite in record.get("cites") or [] if isinstance(cite, dict)]


def block8(item: dict) -> str:
    """hit・cite・外した ID の、block の先頭 8 字。"""
    prefix = item.get("block") or item.get("block_id") or item.get("id") or ""
    return str(prefix)[:8]


def matches_source(item: dict, source_id: str) -> bool:
    """hit か cite が、出典の block_id（全桁）に当たるか。block_id が無い（引けなかった）ものは、block の先頭 8 字で照合する。"""
    if not source_id:
        return False
    full = item.get("block_id")
    if full:
        return full == source_id
    prefix = item.get("block")
    return bool(prefix) and str(prefix)[:8] == source_id[:8]


def source_status(question: dict, record: dict) -> list[dict]:
    """sources の 1 件ずつ（質問ファイルの順）について、返ったか（どれかの hits に当たる）・引用されたか（cites に当たる）を調べる。"""
    hits = [hit for call in calls_of(record) for hit in hits_of(call)]
    cites = cites_of(record)
    return [{"source": source,
             "returned": any(matches_source(hit, source.get("block_id")) for hit in hits),
             "cited": any(matches_source(cite, source.get("block_id")) for cite in cites)}
            for source in question["sources"]]


def count_status(status: list[dict]) -> tuple[int, int, int]:
    """(出典ブロックの数, 返った数, 引用された数)。block_id が無い出典は、数に入れない。"""
    usable = [item for item in status if item["source"].get("block_id")]
    return len(usable), sum(1 for item in usable if item["returned"]), sum(1 for item in usable if item["cited"])


def ref_text(item: dict) -> str:
    """`資料名 p.N`。資料名が引けなかったものは（資料名なし）、先頭 8 字の候補が複数のものは（候補 n 件）、ページが無いものは p.- にする。"""
    title = item.get("title")
    if title is None:
        name = "（資料名なし）"
    elif title == "?":
        name = f"（候補 {item['candidates']} 件）" if item.get("candidates") else "（候補が複数）"
    else:
        name = str(title)
    page = item.get("page")
    return f"{name} p.{'-' if page is None else page}"


def is_hidden(hit: dict) -> bool:
    return hit.get("visible", True) is False


# ---------------------------------------------------------------- sheet：判定用の資料を書く
def hit_line(hit: dict, source_ids: list[str]) -> str:
    """検索の hit 1 件の行。出典ブロックなら ★出典、非表示の資料なら（非表示）を付ける。"""
    src = str(hit.get("src") or "?")[:1]
    marks = []
    if any(matches_source(hit, source_id) for source_id in source_ids):
        marks.append("★出典")
    if is_hidden(hit):
        marks.append("（非表示）")
    return f"{ref_text(hit)}［{src}］{block8(hit)}" + "".join(f" {mark}" for mark in marks)


def render_section(record: dict, question: dict | None) -> str:
    """結果の 1 行を、判定用の 1 節（Markdown）にする。教材の本文は入れない。"""
    known = question is not None
    if question is None:
        question = {"viewpoint": "", "question": "", "answerable": True, "gold": [], "must": [], "sources": [], "judge": ""}
    source_ids = [source["block_id"] for source in question["sources"] if source.get("block_id")]
    status = source_status(question, record)
    total, returned, cited = count_status(status)
    viewpoint = question["viewpoint"] if known else "質問ファイルに無い id"
    lines = [f"## {record.get('id')} t{record.get('t')} {record.get('srv')} ［{viewpoint}］", ""]
    lines += [f"質問：{record.get('question') or question['question']}", ""]

    lines.append("正解の要点（★ は必須）：")
    for number_, text in enumerate(question["gold"], 1):
        lines.append(f"{number_}. {'★ ' if number_ in question['must'] else ''}{text}")
    if not question["gold"]:
        lines.append("（質問ファイルに要点がありません）")
    if question["judge"]:
        lines += ["", f"判定の注意：{question['judge']}"]
    if not question["answerable"]:
        lines += ["", "資料に無い問い（answerable=false）"]

    lines += ["", "出典（sources）：" + ("" if question["sources"] else "なし")]
    for item in status:
        source = item["source"]
        if source.get("block_id"):
            lines.append(f"- {ref_text(source)}（block {source['block_id'][:8]}）："
                         f"{'返った' if item['returned'] else '返らなかった'}・{'引用された' if item['cited'] else '引用なし'}")
        else:
            lines.append(f"- {ref_text(source)}（block なし）")

    lines += ["", "出典の検索結果：",
              f"- 出典ブロックが返った：{returned} / {total}",
              f"- 出典ブロックが引用された：{cited} / {total}"]

    calls = calls_of(record)
    lines += ["", "検索：" + ("" if calls else "呼び出しなし")]
    for call in calls:
        lines.append(f"- {call.get('tool') or '?'}「{call.get('query') or ''}」")
        hits = hits_of(call)
        lines += [f"  - {hit_line(hit, source_ids)}" for hit in hits]
        if not hits:
            lines.append("  - （結果なし）")

    basis = record.get("basis")
    if isinstance(basis, dict):
        lines += ["", f"根拠の申告：{basis.get('type') or '?'} 申告 {fmt(basis.get('declared'))} / 採用 {fmt(basis.get('accepted'))}"]
        rejected = [item for item in basis.get("rejected") or [] if isinstance(item, dict)]
        lines += [f"- 外した ID：{block8(item)}（理由 {item.get('reason')}、{ref_text(item)}）" for item in rejected]
        if not rejected:
            lines.append("- 外した ID：なし")
    else:
        lines += ["", "根拠の申告：申告なし"]

    cites = cites_of(record)
    lines += ["", "引用：" + ("" if cites else "なし")]
    for cite in cites:
        mark = " ★出典" if any(matches_source(cite, source_id) for source_id in source_ids) else ""
        lines.append(f"- {ref_text(cite)}（{block8(cite)}）{mark}")

    chars = record.get("chars") if is_number(record.get("chars")) else len(str(record.get("answer") or ""))
    lines += ["", f"実測：秒数 {fmt(record.get('s'))} 秒・入力 {fmt(record.get('in'))} トークン・"
                  f"出力 {fmt(record.get('out'))} トークン・回答 {fmt(chars)} 字"]

    answer = str(record.get("answer") or "")
    lines += ["", "回答の全文：", "", "---", "", answer if answer.endswith("\n") else answer + "\n", "---", ""]
    return "\n".join(lines)


def sheet_path(label: str, srv: str | None, t: int | None, out_dir: Path | None) -> Path:
    """書き先。<out_dir>/<label>[_<srv>][_t<N>].md（out_dir の既定は .agent/lec09/grading）。"""
    name = label + (f"_{srv}" if srv else "") + (f"_t{t}" if t is not None else "")
    return Path(GRADING_DIR if out_dir is None else out_dir) / f"{name}.md"


def cmd_sheet(args) -> int:
    labels = parse_labels(args.label)
    if len(labels) != 1:
        raise UsageError("sheet の --label は 1 つだけにしてください（label ごとに流します）")
    label = labels[0]
    questions = load_questions(args.questions or QUESTIONS_PATH)
    rows = load_results(label, args.results_dir or RESULTS_DIR)
    if args.srv:
        rows = [row for row in rows if row.get("srv") == args.srv]
    if args.t is not None:
        rows = [row for row in rows if row.get("t") == args.t]
    if not rows:
        raise UsageError(f"label={label} に、条件（srv={args.srv or '指定なし'}、t={args.t if args.t is not None else '指定なし'}）に合う結果がありません")
    rows.sort(key=sort_key)
    conditions = "".join([f"、srv={args.srv}" if args.srv else "", f"、t={args.t}" if args.t is not None else ""])
    header = [f"# 第9回 判定シート label={label}{conditions}", "",
              f"- 件数：{len(rows)}",
              "- 教材の本文は入れていない。回答が資料に支えられているかは、`python3 -I lectures/09/analyze.py block <block の先頭 8 字>` で確かめる。",
              "- 判定の基準は、lectures/09/answer.md の「判定の基準」。", ""]
    text = "\n".join(header) + "\n" + "\n".join(render_section(row, questions.get(str(row.get("id")))) for row in rows)
    path = sheet_path(label, args.srv, args.t, args.out_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    say(f"書きました: {display_path(path)}（{len(rows)} 件）")
    return 0


# ---------------------------------------------------------------- block：本文を標準出力に出す
def open_index(zip_path: Path) -> sqlite3.Connection:
    """索引の zip の data/index.sqlite を、ディスクに展開せず、メモリ上の sqlite として開く。"""
    try:
        with zipfile.ZipFile(zip_path) as archive:
            data = archive.read(INDEX_MEMBER)
    except (OSError, KeyError, zipfile.BadZipFile):
        raise UsageError(f"索引の zip {zip_path} から {INDEX_MEMBER} を読めません（--index-zip で指定できます）")
    con = sqlite3.connect(":memory:")
    try:
        con.deserialize(data)
    except (sqlite3.Error, ValueError, TypeError):
        con.close()
        raise UsageError(f"索引の zip {zip_path} の {INDEX_MEMBER} を sqlite として開けません")
    return con


def find_blocks(con: sqlite3.Connection, prefix: str) -> list[tuple]:
    """block_id の先頭が prefix の block を、(block_id, 資料名, ページ, visible, 本文) で返す（block_id の順）。"""
    return con.execute(
        "SELECT b.id, m.title, b.page_number, m.visible, b.content FROM blocks b "
        "LEFT JOIN materials m ON m.id = b.material_id WHERE lower(substr(b.id, 1, ?)) = ? ORDER BY b.id",
        (len(prefix), prefix)).fetchall()


def cmd_block(args) -> int:
    prefixes = [text.strip().lower() for text in args.prefix]
    for prefix in prefixes:
        if len(prefix) < MIN_PREFIX:
            raise UsageError(f"block の指定が短すぎます: {prefix!r}（先頭 8 字か全桁。最低 {MIN_PREFIX} 字）")
    con = open_index(args.index_zip or INDEX_ZIP)
    try:
        found_all = [find_blocks(con, prefix) for prefix in prefixes]
    except sqlite3.Error as exc:
        raise UsageError(f"索引の読み取りに失敗しました（{type(exc).__name__}）。blocks と materials のテーブルがありますか")
    finally:
        con.close()
    for prefix, found in zip(prefixes, found_all):
        say(f"■ {prefix}（{len(found)} 件）")
        if not found:
            say("見つかりません")
        for block_id, title, page, visible, content in found:
            where = ref_text({"title": title, "page": page})
            shown = "visible=?" if visible is None else f"visible={visible}" + ("" if visible else "・非表示")
            say(f"{where}（{shown}）{block_id}")
            say(content)
            say()
    return 0


# ---------------------------------------------------------------- stats：数える
def metric(values) -> dict:
    """数の列の、件数・合計・中央値（数でないものは除く）。"""
    numbers = [value for value in values if is_number(value)]
    return {"n": len(numbers), "sum": norm(sum(numbers)) if numbers else 0,
            "median": norm(statistics.median(numbers)) if numbers else None}


def summarize_group(label: str, srv: str, rows: list[dict], questions: dict, judgments: dict) -> dict:
    """(label, srv) 1 組の集計。数の名前は、そのまま --json のキーになる。"""
    verdicts = Counter()
    categories = Counter()
    for row in rows:
        judgment = judgments.get(result_key(row))
        if judgment is None:
            verdicts[UNJUDGED] += 1
            continue
        verdicts[judgment["verdict"]] += 1
        if judgment["verdict"] != "○":
            categories[judgment["category"] or NO_CATEGORY] += 1
    per_question = [calls_of(row) for row in rows]
    n_calls = sum(len(calls) for calls in per_question)
    n_hits = sum(len(hits_of(call)) for calls in per_question for call in calls)
    sources = Counter()   # 資料にある問（answerable が true）だけを数える
    unknown = []
    for row in rows:
        question = questions.get(str(row.get("id")))
        if question is None:
            unknown.append(str(row.get("id")))
        elif question["answerable"]:
            total, returned, cited = count_status(source_status(question, row))
            sources["questions"] += 1
            sources["questions_returned"] += 1 if returned else 0
            sources["questions_cited"] += 1 if cited else 0
            sources["blocks_total"] += total
            sources["blocks_returned"] += returned
            sources["blocks_cited"] += cited
    basis_list = [row.get("basis") if isinstance(row.get("basis"), dict) else None for row in rows]
    answer_types = Counter("undeclared" if basis is None else str(basis.get("type") or "unknown") for basis in basis_list)
    reasons = Counter(str(item.get("reason") or "?") for basis in basis_list if basis
                      for item in basis.get("rejected") or [] if isinstance(item, dict))
    not_visible_questions = sum(1 for basis in basis_list if basis and any(
        isinstance(item, dict) and item.get("reason") == "not_visible" for item in basis.get("rejected") or []))
    calls_per_question = Counter(len(calls) for calls in per_question)
    return {
        "label": label, "srv": srv, "count": len(rows),
        "verdicts": {key: verdicts.get(key, 0) for key in (*VERDICTS, UNJUDGED)},
        "seconds": metric(row.get("s") for row in rows),
        "input_tokens": metric(row.get("in") for row in rows),
        "output_tokens": metric(row.get("out") for row in rows),
        "search": {
            "questions_with_calls": sum(1 for calls in per_question if calls),
            "calls": n_calls,
            "calls_per_question_mean": norm(n_calls / len(rows)) if rows else None,
            "calls_per_question": {str(key): value for key, value in sorted(calls_per_question.items())},
            "tools": dict(sorted(Counter(str(call.get("tool") or "?") for calls in per_question for call in calls).items())),
            "hits": n_hits,
            "hits_per_call_mean": norm(n_hits / n_calls) if n_calls else None,
            "hidden_hits": sum(1 for calls in per_question for call in calls for hit in hits_of(call) if is_hidden(hit)),
        },
        "answerable_questions": sources["questions"],
        "source_returned_questions": sources["questions_returned"],
        "source_cited_questions": sources["questions_cited"],
        "source_blocks": {"total": sources["blocks_total"], "returned": sources["blocks_returned"], "cited": sources["blocks_cited"]},
        "declared_questions": sum(1 for basis in basis_list if basis is not None),
        "answer_types": dict(sorted(answer_types.items())),
        "rejected_reasons": dict(sorted(reasons.items())),
        "questions_with_not_visible": not_visible_questions,
        "categories": dict(sorted(categories.items(), key=lambda item: (-item[1], item[0]))),
        "unknown_ids": sorted(set(unknown), key=natural_key),
    }


def compare_servers(label: str, rows_a: list[dict], rows_b: list[dict], judgments: dict) -> dict:
    """同じ label の A と B を、同じ (id, t) の組だけで比べる。"""
    by_a = {(str(row.get("id")), row.get("t")): row for row in rows_a}
    by_b = {(str(row.get("id")), row.get("t")): row for row in rows_b}
    keys = sorted(set(by_a) & set(by_b), key=lambda key: (natural_key(key[0]), key[1] if is_number(key[1]) else 0))
    result = {"label": label, "pairs": len(keys), "only_A": len(set(by_a) - set(by_b)), "only_B": len(set(by_b) - set(by_a))}
    for name, field, _ in METRICS:
        pairs = [(by_a[key].get(field), by_b[key].get(field)) for key in keys]
        pairs = [(value_a, value_b) for value_a, value_b in pairs if is_number(value_a) and is_number(value_b)]
        values_a, values_b = [value_a for value_a, _ in pairs], [value_b for _, value_b in pairs]
        sums = (sum(values_a), sum(values_b))
        medians = (statistics.median(values_a), statistics.median(values_b)) if pairs else (None, None)
        each = [value_b / value_a for value_a, value_b in pairs if value_a]
        result[name] = {
            "pairs": len(pairs),
            "A": {"sum": norm(sums[0]), "median": norm(medians[0])},
            "B": {"sum": norm(sums[1]), "median": norm(medians[1])},
            "sum_ratio": norm(ratio(sums[1], sums[0])) if pairs else None,
            "median_ratio": norm(ratio(medians[1], medians[0])),
            "pair_ratio_median": norm(statistics.median(each)) if each else None,
        }
    counts = {"A": Counter(), "B": Counter()}
    differences = []
    unjudged = 0
    for key in keys:
        judgment_a, judgment_b = judgments.get(result_key(by_a[key])), judgments.get(result_key(by_b[key]))
        if judgment_a is None or judgment_b is None:
            unjudged += 1
            continue
        counts["A"][judgment_a["verdict"]] += 1
        counts["B"][judgment_b["verdict"]] += 1
        if judgment_a["verdict"] != judgment_b["verdict"]:
            differences.append({"id": key[0], "t": key[1], "A": judgment_a["verdict"], "B": judgment_b["verdict"]})
    result["judged_pairs"] = len(keys) - unjudged
    result["unjudged_pairs"] = unjudged
    result["verdicts"] = {"A": {key: counts["A"].get(key, 0) for key in VERDICTS},
                          "B": {key: counts["B"].get(key, 0) for key in VERDICTS},
                          "B_minus_A": {key: counts["B"].get(key, 0) - counts["A"].get(key, 0) for key in VERDICTS}}
    result["differences"] = differences
    return result


def format_counts(counter: dict) -> str:
    """{キー: 件数, ...}（キーの順）。"""
    return "{" + ", ".join(f"{key}: {value}" for key, value in counter.items()) + "}"


def format_pairs(counter: dict) -> str:
    """キー=件数 を空白でつなぐ。無ければ「なし」。"""
    return " ".join(f"{key}={value}" for key, value in counter.items()) or "なし"


def format_metric(name: str, value: dict, count: int) -> str:
    line = f"  {name}: 合計={fmt(value['sum'])} 中央値={fmt(value['median'])}"
    return line + (f"（値がある {value['n']} 件のみ）" if value["n"] != count else "")


def group_lines(group: dict) -> list[str]:
    """集計 1 組を、読みやすい行にする。"""
    count, search, verdicts = group["count"], group["search"], group["verdicts"]
    lines = [f"[{group['label']} / {group['srv']}] 件数={count}"]
    if verdicts[UNJUDGED] == count:
        lines.append(f"  判定: {UNJUDGED} {count}")
    else:
        lines.append("  判定: " + " / ".join(f"{key} {verdicts[key]}" for key in (*VERDICTS, UNJUDGED)))
    lines += [format_metric(name, group[key], count) for key, _, name in METRICS]
    lines.append(f"  検索を 1 回以上呼んだ問: {search['questions_with_calls']} / {count}")
    if search["calls"]:
        lines.append(f"  検索: 1 問あたりの呼び出し 平均={fmt(search['calls_per_question_mean'])} 内訳={format_counts(search['calls_per_question'])} / "
                     f"1 回あたりの hits 平均={fmt(search['hits_per_call_mean'])} 件")
        lines.append(f"  検索の中身: ツール別の呼び出し={format_counts(search['tools'])} / hits のうち非表示={search['hidden_hits']} 件")
    else:
        lines.append("  検索: なし")
    answerable, blocks = group["answerable_questions"], group["source_blocks"]
    lines += [f"  出典ブロックが 1 つ以上返った問: {group['source_returned_questions']} / 資料にある問 {answerable}",
              f"  出典ブロックが 1 つ以上引用された問: {group['source_cited_questions']} / 資料にある問 {answerable}",
              f"  出典ブロックの合計（資料にある問）: 返った {blocks['returned']} / {blocks['total']}、引用された {blocks['cited']} / {blocks['total']}",
              f"  根拠を申告した問: {group['declared_questions']} / {count}",
              f"  answer_type: {format_pairs(group['answer_types'])}",
              f"  外した ID の理由: {format_pairs(group['rejected_reasons'])} / "
              f"not_visible が 1 件以上ある問: {group['questions_with_not_visible']} / {count}"]
    if group["categories"]:
        lines.append(f"  分類: {format_pairs(group['categories'])}")
    if group["unknown_ids"]:
        lines.append(f"  （質問ファイルに無い id は、出典の数に入れていません: {', '.join(group['unknown_ids'])}）")
    return lines


def comparison_lines(comparison: dict) -> list[str]:
    """A と B の比較を、読みやすい行にする。"""
    lines = [f"[{comparison['label']}] A と B の比較（同じ (id, t) の組 {comparison['pairs']} 組。"
             f"A だけ {comparison['only_A']} / B だけ {comparison['only_B']}）"]
    for key, _, name in METRICS:
        value = comparison[key]
        lines.append(f"  {name}: 合計 A={fmt(value['A']['sum'])} B={fmt(value['B']['sum'])} 比(B/A)={fmt_ratio(value['sum_ratio'])}"
                     f" / 中央値 A={fmt(value['A']['median'])} B={fmt(value['B']['median'])} 比={fmt_ratio(value['median_ratio'])}"
                     f" / 組ごとの比（B÷A）の中央値={fmt_ratio(value['pair_ratio_median'])}")
    if comparison["judged_pairs"]:
        verdicts = comparison["verdicts"]
        parts = " / ".join(f"{key} A={verdicts['A'][key]} B={verdicts['B'][key]}（差 {signed(verdicts['B_minus_A'][key])}）" for key in VERDICTS)
        lines.append(f"  判定の比較（両方に判定がある {comparison['judged_pairs']} 組）: {parts}")
        listed = "、".join(f"{pair_name(item)}（A={item['A']} B={item['B']}）" for item in comparison["differences"])
        lines.append(f"  判定が A と B で違う id: {listed or 'なし'}")
    else:
        lines.append("  判定の比較: 両方に判定がある組がありません")
    if comparison["unjudged_pairs"]:
        lines.append(f"  （どちらかが未判定の組: {comparison['unjudged_pairs']}）")
    return lines


def pair_name(item: dict) -> str:
    """id の表示。t が 1 以外のときだけ t を添える。"""
    return item["id"] if item["t"] == 1 else f"{item['id']} t{item['t']}"


def cmd_stats(args) -> int:
    labels = parse_labels(args.label)
    questions = load_questions(args.questions or QUESTIONS_PATH)
    results = load_all_results(labels, args.results_dir or RESULTS_DIR)
    judgments = load_judgments(args.judgments or JUDGMENTS_PATH, args.judgments is not None)
    groups, comparisons = [], []
    units = []    # 表示の単位。label ごとに、(その label の集計, A と B の比較（無ければ None）)
    for label in labels:
        by_server: dict[str, list[dict]] = {}
        for row in sorted(results[label], key=sort_key):
            by_server.setdefault(str(row.get("srv")), []).append(row)
        label_groups = [summarize_group(label, srv, by_server[srv], questions, judgments) for srv in sorted(by_server)]
        comparison = compare_servers(label, by_server["A"], by_server["B"], judgments) if all(name in by_server for name in SERVER_NAMES) else None
        groups += label_groups
        comparisons += [comparison] if comparison else []
        units.append((label_groups, comparison))
    if args.json:
        say(json.dumps({"groups": groups, "comparisons": comparisons}, ensure_ascii=False, indent=2))
        return 0
    for number_, (label_groups, comparison) in enumerate(units):
        if number_:
            say()
        for group in label_groups:
            for line in group_lines(group):
                say(line)
        if comparison:
            say()
            for line in comparison_lines(comparison):
                say(line)
    return 0


# ---------------------------------------------------------------- table：answer.md の表の行
def table_cell(text: str) -> str:
    """表のセルに入れる文。改行は空白に、| は \\| にする。"""
    return " ".join(str(text).split()).replace("|", "\\|")


def table_line(cells: list[str]) -> str:
    """`| a | b |  | |` ではなく、answer.md と同じ `| a | b | | |` の形（空のセルは空白 1 つ）。"""
    return "|" + "|".join(f" {cell} " if cell else " " for cell in cells) + "|"


def cmd_table(args) -> int:
    labels = parse_labels(args.label)
    questions = load_questions(args.questions or QUESTIONS_PATH)
    results = load_all_results(labels, args.results_dir or RESULTS_DIR)
    judgments = load_judgments(args.judgments or JUDGMENTS_PATH, args.judgments is not None)
    picked = {key[0]: row for key, row in pick_run(labels, results, args.srv, args.t).items()}
    totals = Counter()
    failures: dict[str, list[str]] = {}
    missing = []
    for qid in sorted(questions, key=natural_key):
        if qid == WARMUP_ID:
            continue
        question = questions[qid]
        row = picked.get(qid)
        judgment = judgments.get(result_key(row)) if row is not None else None
        if row is None:
            missing.append(qid)
        verdict, memo = (judgment["verdict"], judgment["memo"]) if judgment else ("", "")
        say(table_line([qid, VIEWPOINT_SHORT.get(question["viewpoint"], question["viewpoint"]),
                        table_cell(question["question"]), verdict, table_cell(memo)]))
        totals[verdict or UNJUDGED] += 1
        if judgment and verdict != "○":
            failures.setdefault(judgment["category"] or NO_CATEGORY, []).append(qid)
    say()
    ordered = sorted(failures.items(), key=lambda item: (-len(item[1]), item[0]))
    say("- 失敗の分類と件数：" + ("、".join(f"{name} {len(ids)} 件（{'・'.join(ids)}）" for name, ids in ordered) or "なし"))
    if totals[UNJUDGED] == sum(totals.values()):
        say(f"- 判定の合計：{UNJUDGED} {totals[UNJUDGED]}")
    else:
        say("- 判定の合計：" + "・".join(f"{key} {totals[key]}" for key in VERDICTS) + (f"（{UNJUDGED} {totals[UNJUDGED]}）" if totals[UNJUDGED] else ""))
    if missing:
        warn(f"-- label={','.join(labels)} srv={args.srv} t={args.t} に結果が無い問: {', '.join(missing)}")
    return 0


# ---------------------------------------------------------------- diff：2 つの run の判定を比べる
def parse_side(text: str, option: str) -> tuple[list[str], str]:
    """`step2,base:A` を ([step2, base], A) にする。`:srv` を省くと A。"""
    names, separator, srv = text.rpartition(":")
    if not separator:
        names, srv = text, "A"
    elif srv not in SERVER_NAMES:
        raise UsageError(f"{option} の srv は A か B です（{text}）")
    return parse_labels(names), srv


def cmd_diff(args) -> int:
    sides = [parse_side(args.a, "--a"), parse_side(args.b, "--b")]
    results_dir = args.results_dir or RESULTS_DIR
    judgments = load_judgments(args.judgments or JUDGMENTS_PATH, args.judgments is not None)
    runs = [pick_run(labels, load_all_results(labels, results_dir), srv) for labels, srv in sides]
    run_a, run_b = runs
    keys = sorted(set(run_a) & set(run_b), key=lambda key: (natural_key(key[0]), key[1] if is_number(key[1]) else 0))
    for name, (labels, srv), run in zip(("a", "b"), sides, runs):
        say(f"{name}: {','.join(labels)}（srv={srv}）{len(run)} 件")
    say(f"共通の (id, t): {len(keys)} 組（a だけ {len(set(run_a) - set(run_b))} / b だけ {len(set(run_b) - set(run_a))}）")
    counts = {"a": Counter(), "b": Counter()}
    differences = []
    unjudged = 0
    for key in keys:
        row_a, row_b = run_a[key], run_b[key]
        judgment_a, judgment_b = judgments.get(result_key(row_a)), judgments.get(result_key(row_b))
        if judgment_a is None or judgment_b is None:
            unjudged += 1
            continue
        counts["a"][judgment_a["verdict"]] += 1
        counts["b"][judgment_b["verdict"]] += 1
        if judgment_a["verdict"] != judgment_b["verdict"]:
            differences.append((key, row_a, judgment_a, row_b, judgment_b))
    judged = len(keys) - unjudged
    say(f"判定がそろった組: {judged} 組（どちらかが未判定: {unjudged} 組）")
    if not judged:
        say("判定の比較: 両方に判定がある組がありません")
        return 0
    for name in ("a", "b"):
        say(f"{name} の判定（そろった組のうち）: " + " / ".join(f"{key} {counts[name].get(key, 0)}" for key in VERDICTS))
    say(f"判定が同じ: {judged - len(differences)} 組 / 違う: {len(differences)} 組")
    if differences:
        say("食い違い:")
    for key, row_a, judgment_a, row_b, judgment_b in differences:
        say(f"- {pair_name({'id': key[0], 't': key[1]})}：a {judgment_a['verdict']} → b {judgment_b['verdict']}")
        for name, row, judgment in (("a", row_a, judgment_a), ("b", row_b, judgment_b)):
            detail = "　".join(part for part in (judgment["category"], judgment["memo"]) if part)
            say(f"  - {name}（{row.get('label')}）：{detail or '（分類・メモなし）'}")
    return 0


# ---------------------------------------------------------------- 実行
class ArgParser(argparse.ArgumentParser):
    """使い方の誤りの終了コードを 1 にする（runs.py と同じ）。"""

    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(1, f"{self.prog}: error: {message}\n")


def add_common(parser: argparse.ArgumentParser, *, questions: bool = True, judgments: bool = False) -> None:
    """結果・質問・判定の置き場所を変える補助オプション（既定は、このファイルと同じ場所の results/・questions.jsonl など）。"""
    parser.add_argument("--results-dir", type=Path, default=None, help="結果（<label>.jsonl）のディレクトリ（既定は analyze.py と同じ場所の results/）")
    if questions:
        parser.add_argument("--questions", type=Path, default=None, help="質問ファイル（既定は analyze.py と同じ場所の questions.jsonl）")
    if judgments:
        parser.add_argument("--judgments", type=Path, default=None, help="判定ファイル（既定は .agent/lec09/grading/judgments.jsonl。無ければすべて未判定）")


def build_parser() -> argparse.ArgumentParser:
    parser = ArgParser(
        description="第9回 宿題：展開した結果と判定から、判定用の資料・集計・表を作る（手元の Mac 用。python3 -I で動く）",
        epilog=("終了コード: 0 正常 / 1 引数やファイルの誤り / 130 Ctrl+C\n"
                "判定ファイルの 1 行: {\"label\":\"base\",\"id\":\"q04\",\"t\":1,\"srv\":\"A\",\"verdict\":\"○\",\"category\":\"\",\"memo\":\"一言メモ\"}"),
        formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True, metavar="コマンド")

    sheet = commands.add_parser("sheet", help="判定用の資料（Markdown）を書く（教材の本文は入れない）",
                                description="結果の 1 問を 1 節にして、質問・正解の要点・出典・検索・根拠の申告・引用・回答の全文を並べる。"
                                            "id・t・srv の順。教材の本文は入れない。")
    sheet.add_argument("--label", required=True, help="label（1 つ）")
    sheet.add_argument("--srv", choices=SERVER_NAMES, default=None, help="サーバー（省くと両方）")
    sheet.add_argument("--t", type=int, default=None, help="試行の番号（省くと全部）")
    sheet.add_argument("--out-dir", type=Path, default=None, help="書き出す先のディレクトリ（既定は .agent/lec09/grading）。ファイル名は <label>[_<srv>][_t<N>].md")
    add_common(sheet)
    sheet.set_defaults(func=cmd_sheet)

    block = commands.add_parser("block", help="block の本文を標準出力に出す（教材の本文。受講生限定の資料なので、ファイルに書かない）",
                                description="block_id の先頭 8 字（か全桁）ごとに、資料名・ページ・visible・block_id と本文を出す。"
                                            "候補が複数なら全部出し、無ければ「見つかりません」。")
    block.add_argument("prefix", nargs="+", metavar="PREFIX", help="block_id の先頭 8 字か全桁（最低 4 字）")
    block.add_argument("--index-zip", type=Path, default=None, help="索引の zip（既定は notebooks/aie-index-gemini.zip。展開せずメモリ上で読む）")
    block.set_defaults(func=cmd_block)

    stats = commands.add_parser("stats", help="件数・秒数・トークン・検索・判定を数える（A と B があれば比較も）")
    stats.add_argument("--label", required=True, help="label（カンマで複数）")
    stats.add_argument("--json", action="store_true", help="同じ中身を JSON で出す")
    add_common(stats, judgments=True)
    stats.set_defaults(func=cmd_stats)

    table = commands.add_parser("table", help="answer.md の「質問と判定」の表の行と、失敗の分類と件数を出す")
    table.add_argument("--label", required=True, help="label（カンマで複数。同じ id があれば、先に書いた label を使う）")
    table.add_argument("--srv", choices=SERVER_NAMES, default="A", help="サーバー（既定 A）")
    table.add_argument("--t", type=int, default=1, help="試行の番号（既定 1）")
    add_common(table, judgments=True)
    table.set_defaults(func=cmd_table)

    diff = commands.add_parser("diff", help="2 つの run で、同じ id の判定を比べる（判定の揺れを見る）")
    diff.add_argument("--a", required=True, metavar="L1[,L2][:SRV]", help="1 つ目の run（例 step2,base:A）。:SRV を省くと A")
    diff.add_argument("--b", required=True, metavar="L1[,L2][:SRV]", help="2 つ目の run（例 adv:A）。:SRV を省くと A")
    add_common(diff, questions=False, judgments=True)
    diff.set_defaults(func=cmd_diff)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except Stop as stop:
        warn(stop.message)
        return stop.code
    except BrokenPipeError:  # `| head` などで、読む側が先に閉じた
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 0
    except KeyboardInterrupt:
        warn("中断しました")
        return 130


if __name__ == "__main__":
    sys.exit(main())
