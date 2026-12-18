"""第9回 宿題の道具 analyze.py のテスト（標準ライブラリの unittest だけ）。

    python3 -m unittest lectures/09/test_analyze.py -v     # リポジトリの一番上で

結果・質問・判定・索引は、テストの中で作る小さなものだけを使う（すべて一時ディレクトリ）。
本物の results/ や .agent/ には書かない（analyze.py が決める置き場所の定数を、mock.patch.object で一時ディレクトリに差し替える）。
索引の本文（blocks.content）は、block の標準出力にだけ出てよい。それ以外の出力・ファイルに出ていないことを確かめる。
"""

import ast
import contextlib
import importlib.util
import io
import json
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import tokenize
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ANALYZE_PATH = Path(__file__).resolve().with_name("analyze.py")


def load_analyze(name="lec09_analyze"):
    """analyze.py を、ファイルの場所から読み込む（lectures/09 はパッケージではない）。呼ぶたびに、新しいモジュールができる。"""
    module_spec = importlib.util.spec_from_file_location(name, ANALYZE_PATH)
    module = importlib.util.module_from_spec(module_spec)
    sys.modules[name] = module
    module_spec.loader.exec_module(module)
    return module


analyze = load_analyze()

CONTENT = "【索引の本文】blocks.content の文章 "  # 索引の content。block 以外の出力・ファイルに出てはいけない（block_id を後ろに付けて使う）

B1 = "aaaaaaaa-0000-4000-8000-000000000001"     # 第1回 講義資料 p.12
B2 = "bbbbbbbb-0000-4000-8000-000000000002"     # 第2回 文字起こし p.3（visible=0）
B3 = "cccccccc-0000-4000-8000-000000000003"     # 受講の手引き（ページなし）
B4 = "dddddddd-0000-4000-8000-000000000004"     # 第1回 講義資料 p.30
TWIN1 = "deadbeef-0000-4000-8000-000000000005"  # 先頭 8 字が同じ 2 つの block（候補が複数になる）
TWIN2 = "deadbeef-1111-4000-8000-000000000006"
TITLES = {B1: ("第1回 講義資料", 12), B2: ("第2回 文字起こし", 3), B3: ("受講の手引き", None), B4: ("第1回 講義資料", 30),
          TWIN1: ("第1回 講義資料", 20), TWIN2: ("第2回 文字起こし", 21)}


# ---------------------------------------------------------------- 部品
def run_main(argv):
    """analyze.main を、標準出力と標準エラーを捕まえて流す。(終了コード, 標準出力, 標準エラー) を返す。"""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = analyze.main(argv)
    return code, out.getvalue(), err.getvalue()


def write_jsonl(path, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")


def make_index_zip(path, member="data/index.sqlite", database=None):
    """小さな索引（materials と blocks だけ）を、data/index.sqlite として zip にする。database を渡すと、その中身（バイト列）を入れる。"""
    if database is None:
        con = sqlite3.connect(":memory:")
        con.executescript("""
            CREATE TABLE materials (id TEXT PRIMARY KEY, title TEXT NOT NULL, lecture_slug TEXT, visible INTEGER NOT NULL DEFAULT 1);
            CREATE TABLE blocks (id TEXT PRIMARY KEY, material_id TEXT NOT NULL, block_number INTEGER NOT NULL,
                                 content TEXT NOT NULL, page_number INTEGER);
        """)
        con.executemany("INSERT INTO materials VALUES (?, ?, ?, ?)",
                        [("m1", "第1回 講義資料", "lec01", 1), ("m2", "第2回 文字起こし", "lec02", 0), ("m3", "受講の手引き", "common", 1)])
        blocks = [(B1, "m1", 1, 12), (B2, "m2", 1, 3), (B3, "m3", 1, None), (B4, "m1", 2, 30), (TWIN1, "m1", 3, 20), (TWIN2, "m2", 2, 21)]
        con.executemany("INSERT INTO blocks VALUES (?, ?, ?, ?, ?)",
                        [(block_id, material, number, f"{CONTENT}{block_id}", page) for block_id, material, number, page in blocks])
        database = con.serialize()
        con.close()
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("data/", b"")
        archive.writestr(member, database)


def make_question(qid, viewpoint, question, *, answerable=True, gold=(), must=(), sources=(), judge=""):
    """questions.jsonl の 1 行（キーは本物と同じ）。"""
    return {"id": qid, "viewpoint": viewpoint, "question": question, "answerable": answerable, "gold": list(gold), "must": list(must),
            "sources": [{"title": TITLES[block][0], "page": TITLES[block][1], "block_id": block} for block in sources],
            "step": "", "note": "", "judge": judge}


QUESTIONS = [
    make_question("q00", "ウォームアップ", "講義は毎週何曜日？", gold=["月曜"], must=[1], sources=[B3]),
    make_question("q01", "手順・コマンド", "アプリはどう片付ける？", gold=["要点一", "要点二", "要点三"], must=[2], sources=[B1, B4],
                  judge="削除コマンドは資料に無い。"),
    make_question("q02", "回をまたぐ", "第4回と第8回の違いは？", gold=["違い一", "違い二"], must=[1, 2], sources=[B1, B3]),
    make_question("q03", "数字・期限", "締切はいつ？", gold=["締切は月曜 17:00"], must=[1], sources=[TWIN1]),
    make_question("q04", "条件", "あとから出せる？", gold=["出せる"], must=[1], sources=[B1]),
    make_question("q05", "用語・概念", "ハーネスとは？", gold=["モデル以外の部分"], must=[1], sources=[B3]),
    make_question("q06", "資料にない", "DPO とは？", answerable=False, gold=["資料に無いと述べる"], must=[1]),
]
QUESTION_TEXT = {question["id"]: question["question"] for question in QUESTIONS}


def make_hit(block, *, src="keyword", visible=True, resolved=True):
    """結果の hit 1 件。resolved=False は、先頭 8 字の候補が複数で block_id を決められなかったもの（runs.py の resolve_block と同じ形）。"""
    if resolved:
        title, page = TITLES[block]
        return {"block": block[:8], "block_id": block, "title": title, "page": page, "src": src, "score": 1.0, "visible": visible}
    return {"block": block[:8], "block_id": None, "title": "?", "page": None, "candidates": 2, "src": src, "score": 1.0, "visible": visible}


def make_cite(block, resolved=True):
    hit = make_hit(block, resolved=resolved)
    return {key: hit[key] for key in ("block", "block_id", "title", "page", "candidates") if key in hit}


def make_rejected(block, reason):
    return {"id": block, "reason": reason, "title": TITLES[block][0], "page": TITLES[block][1]}


def make_basis(kind, declared, accepted, rejected=()):
    return {"type": kind, "declared": declared, "accepted": accepted, "rejected": list(rejected)}


def make_row(label, qid, t, srv, *, calls=(), basis=None, cites=(), s=1.0, tokens_in=1000, tokens_out=100, answer=None):
    """results/<label>.jsonl の 1 行（runs.py の expand_record が書く形）。calls は (tool, query, [hit...]) のリスト。"""
    answer = f"回答 {qid} {label} {srv} t{t}" if answer is None else answer
    return {"label": label, "id": qid, "t": t, "srv": srv, "question": QUESTION_TEXT.get(qid, "質問"), "th": "1a2b3c4d",
            "model": "gemini-3.5-flash-lite", "prompt": "e8bc154203bc",
            "calls": [{"tool": tool, "query": query, "hits": hits} for tool, query, hits in calls], "basis": basis, "cites": list(cites),
            "s": s, "in": tokens_in, "out": tokens_out, "chars": len(answer), "answer": answer}


def make_judgment(label, qid, srv, verdict, category="", memo="", t=1):
    return {"label": label, "id": qid, "t": t, "srv": srv, "verdict": verdict, "category": category, "memo": memo}


def base_rows():
    """label=base（A、t=1）の 6 行。数は、期待値を手で数えやすいようにそろえてある。"""
    return [
        make_row("base", "q01", 1, "A", s=4.0, tokens_in=10000, tokens_out=500,
                 calls=[("keyword_search", "片付け", [make_hit(B1), make_hit(B2, visible=False)]),
                        ("vector_search", "アプリ 削除", [make_hit(B1, src="vector"), make_hit(B3, src="vector")])],
                 basis=make_basis("grounded", 3, 1, [make_rejected(B2, "not_visible"), make_rejected(TWIN2, "not_visible")]),
                 cites=[make_cite(B1)]),
        make_row("base", "q02", 1, "A", s=6.0, tokens_in=20000, tokens_out=700,
                 calls=[("keyword_search", "第4回 第8回", [make_hit(B3)])]),
        make_row("base", "q03", 1, "A", s=2.0, tokens_in=30000, tokens_out=300,
                 calls=[("keyword_search", "締切", [make_hit(TWIN1, resolved=False)])],
                 basis=make_basis("grounded", 1, 1), cites=[make_cite(TWIN1, resolved=False)]),
        make_row("base", "q04", 1, "A", s=8.0, tokens_in=40000, tokens_out=900),
        make_row("base", "q05", 1, "A", s=10.0, tokens_in=50000, tokens_out=100,
                 calls=[("keyword_search", "ハーネス", [make_hit(B3), make_hit(B1)]),
                        ("vector_search", "ハーネス とは", [make_hit(B3, src="vector")])],
                 basis=make_basis("mixed", 3, 2, [make_rejected(B4, "not_returned")]), cites=[make_cite(B3)]),
        make_row("base", "q06", 1, "A", s=12.0, tokens_in=60000, tokens_out=1100,
                 calls=[("vector_search", "DPO", [make_hit(B2, src="vector", visible=False), make_hit(B1, src="vector")])],
                 basis=make_basis("general", 1, 0, [make_rejected(B2, "not_visible")])),
    ]


def adv_rows():
    """label=adv の A（q01〜q04）と B（q01〜q05。q05 は B だけ）。A と B の比が、手で計算できる数にしてある。"""
    a_values = {"q01": (4.0, 10000, 500), "q02": (6.0, 20000, 700), "q03": (2.0, 30000, 300), "q04": (8.0, 40000, 900)}
    b_values = {"q01": (2.0, 5000, 500), "q02": (6.0, 15000, 700), "q03": (2.0, 15000, 300), "q04": (4.0, 20000, 900), "q05": (3.0, 1000, 50)}
    rows = []
    for srv, values in (("A", a_values), ("B", b_values)):
        for qid, (seconds, tokens_in, tokens_out) in values.items():
            rows.append(make_row("adv", qid, 1, srv, s=seconds, tokens_in=tokens_in, tokens_out=tokens_out,
                                 calls=[("keyword_search", "検索語", [make_hit(B1)])], basis=make_basis("grounded", 1, 1), cites=[make_cite(B1)]))
    return rows


def all_judgments():
    return [
        make_judgment("base", "q01", "A", "○", memo="資料どおり"),
        make_judgment("base", "q02", "A", "△", "検索の取りこぼし", "第8回が返らない"),
        make_judgment("base", "q03", "A", "○"),
        make_judgment("base", "q04", "A", "×", "根拠外の混入", "検索せず答えた"),
        make_judgment("base", "q05", "A", "△", "検索の取りこぼし", "p22 が返らない"),
        make_judgment("base", "q06", "A", "○", memo="資料に無いと述べた"),
        make_judgment("step2", "q01", "A", "△", "不完全", "断りのない補足"),
        make_judgment("adv", "q01", "A", "○", memo="A1"),
        make_judgment("adv", "q02", "A", "○", memo="A2"),
        make_judgment("adv", "q03", "A", "△", "不完全", "A3"),
        make_judgment("adv", "q04", "A", "×", "根拠外の混入", "A4"),
        make_judgment("adv", "q01", "B", "○", memo="B1"),
        make_judgment("adv", "q02", "B", "△", "検索の取りこぼし", "top_k=3 で外れた"),
        make_judgment("adv", "q03", "B", "△", "不完全", "B3"),
        make_judgment("adv", "q04", "B", "○", memo="B4"),
        make_judgment("adv", "q05", "B", "○", memo="B5"),
    ]


class AnalyzeCase(unittest.TestCase):
    """一時ディレクトリに、質問・索引・結果・判定を作り、analyze.py の置き場所の定数をそこへ向ける。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="lec09-analyze-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.results = self.tmp / "results"
        self.grading = self.tmp / "grading"
        self.questions = self.tmp / "questions.jsonl"
        self.judgments = self.grading / "judgments.jsonl"
        self.index = self.tmp / "index.zip"
        self.sheets = self.tmp / "sheets"
        for name, value in (("RESULTS_DIR", self.results), ("QUESTIONS_PATH", self.questions), ("GRADING_DIR", self.grading),
                            ("JUDGMENTS_PATH", self.judgments), ("INDEX_ZIP", self.index)):
            self.enterContext(mock.patch.object(analyze, name, value))
        write_jsonl(self.questions, QUESTIONS)
        make_index_zip(self.index)
        self.write_results("base", base_rows())
        self.write_results("step2", [make_row("step2", "q01", 1, "A", s=1.0, tokens_in=1000, tokens_out=100)])
        self.write_results("adv", adv_rows())
        write_jsonl(self.judgments, all_judgments())

    def write_results(self, label, rows):
        write_jsonl(self.results / f"{label}.jsonl", rows)

    def write_judgments(self, rows):
        write_jsonl(self.judgments, rows)

    def run_without_index(self, argv):
        """索引を開こうとしたら失敗する状態で流す（block 以外は、教材の本文を読まない）。"""
        with mock.patch.object(analyze, "open_index", side_effect=AssertionError("索引を開いてはいけない")):
            return run_main(argv)

    def written_text(self):
        """一時ディレクトリの中の、テキストのファイルをすべてつないだもの（索引の zip は除く）。"""
        return "\n".join(path.read_text(encoding="utf-8") for path in sorted(self.tmp.rglob("*"))
                         if path.is_file() and path != self.index)


# ---------------------------------------------------------------- 1. sheet
class SheetTests(AnalyzeCase):
    def sheet(self, *argv):
        return run_main(["sheet", "--out-dir", str(self.sheets), *argv])

    def sections(self, label="base", *argv):
        """シートを書いて、{(id, srv, t): 1 節の文} にして返す。"""
        code, out, err = self.sheet("--label", label, *argv)
        self.assertEqual(code, 0, err)
        text = next(self.sheets.glob(f"{label}*.md")).read_text(encoding="utf-8")
        found = {}
        for part in text.split("\n## ")[1:]:
            heading = part.split("\n", 1)[0]
            qid, t, srv = heading.split()[:3]
            found[(qid, srv, int(t[1:]))] = "## " + part
        return found

    def test_one_section_per_row_in_id_t_srv_order(self):
        code, out, err = self.sheet("--label", "adv")
        self.assertEqual(code, 0, err)
        path = self.sheets / "adv.md"
        self.assertEqual(out, f"書きました: {path}（9 件）\n")
        headings = re.findall(r"^## .*$", path.read_text(encoding="utf-8"), re.M)
        self.assertEqual(headings, ["## q01 t1 A ［手順・コマンド］", "## q01 t1 B ［手順・コマンド］", "## q02 t1 A ［回をまたぐ］",
                                    "## q02 t1 B ［回をまたぐ］", "## q03 t1 A ［数字・期限］", "## q03 t1 B ［数字・期限］",
                                    "## q04 t1 A ［条件］", "## q04 t1 B ［条件］", "## q05 t1 B ［用語・概念］"])

    def test_whole_section_of_a_question_with_search_basis_and_citation(self):
        section = self.sections()[("q01", "A", 1)]
        answer = "回答 q01 base A t1"
        expected = "\n".join([
            "## q01 t1 A ［手順・コマンド］",
            "",
            "質問：アプリはどう片付ける？",
            "",
            "正解の要点（★ は必須）：",
            "1. 要点一",
            "2. ★ 要点二",
            "3. 要点三",
            "",
            "判定の注意：削除コマンドは資料に無い。",
            "",
            "出典（sources）：",
            "- 第1回 講義資料 p.12（block aaaaaaaa）：返った・引用された",
            "- 第1回 講義資料 p.30（block dddddddd）：返らなかった・引用なし",
            "",
            "出典の検索結果：",
            "- 出典ブロックが返った：1 / 2",
            "- 出典ブロックが引用された：1 / 2",
            "",
            "検索：",
            "- keyword_search「片付け」",
            "  - 第1回 講義資料 p.12［k］aaaaaaaa ★出典",
            "  - 第2回 文字起こし p.3［k］bbbbbbbb （非表示）",
            "- vector_search「アプリ 削除」",
            "  - 第1回 講義資料 p.12［v］aaaaaaaa ★出典",
            "  - 受講の手引き p.-［v］cccccccc",
            "",
            "根拠の申告：grounded 申告 3 / 採用 1",
            "- 外した ID：bbbbbbbb（理由 not_visible、第2回 文字起こし p.3）",
            "- 外した ID：deadbeef（理由 not_visible、第2回 文字起こし p.21）",
            "",
            "引用：",
            "- 第1回 講義資料 p.12（aaaaaaaa） ★出典",
            "",
            f"実測：秒数 4 秒・入力 10000 トークン・出力 500 トークン・回答 {len(answer)} 字",
            "",
            "回答の全文：",
            "",
            "---",
            "",
            answer,
            "",
            "---",
            "",
        ])
        self.assertEqual(section, expected)

    def test_source_blocks_are_matched_by_full_id_by_prefix_and_by_citation(self):
        sections = self.sections()
        # 全桁の一致（返った・引用された）
        self.assertIn("- 出典ブロックが返った：1 / 2\n- 出典ブロックが引用された：1 / 2", sections[("q01", "A", 1)])
        # 返ったが、引用されていない（q02 の出典は B1 と B3。返ったのは B3 だけ）
        self.assertIn("- 出典ブロックが返った：1 / 2\n- 出典ブロックが引用された：0 / 2", sections[("q02", "A", 1)])
        self.assertIn("- 受講の手引き p.-（block cccccccc）：返った・引用なし", sections[("q02", "A", 1)])
        # block_id が決まらなかった hit・cite（block_id が null）は、先頭 8 字で照合する
        q03 = sections[("q03", "A", 1)]
        self.assertIn("- 出典ブロックが返った：1 / 1\n- 出典ブロックが引用された：1 / 1", q03)
        self.assertIn("  - （候補 2 件） p.-［k］deadbeef ★出典", q03)
        self.assertIn("- （候補 2 件） p.-（deadbeef） ★出典", q03)
        # 検索を呼ばなかった問は、どれも返らない
        self.assertIn("- 出典ブロックが返った：0 / 1\n- 出典ブロックが引用された：0 / 1", sections[("q04", "A", 1)])

    def test_marks_for_source_hidden_and_missing_basis(self):
        sections = self.sections()
        q01 = sections[("q01", "A", 1)]
        self.assertIn("［k］aaaaaaaa ★出典\n", q01)
        self.assertIn("［k］bbbbbbbb （非表示）\n", q01)
        self.assertNotIn("cccccccc ★出典", q01)  # 出典でないブロックには付かない
        self.assertIn("根拠の申告：申告なし", sections[("q02", "A", 1)])
        self.assertNotIn("外した ID", sections[("q02", "A", 1)])
        q04 = sections[("q04", "A", 1)]
        self.assertIn("検索：呼び出しなし", q04)
        self.assertIn("根拠の申告：申告なし", q04)
        self.assertIn("引用：なし", q04)
        self.assertIn("- 外した ID：なし", sections[("q03", "A", 1)])

    def test_a_question_that_is_not_in_the_materials_is_stated(self):
        q06 = self.sections()[("q06", "A", 1)]
        self.assertIn("資料に無い問い（answerable=false）", q06)
        self.assertIn("出典（sources）：なし", q06)
        self.assertIn("- 出典ブロックが返った：0 / 0", q06)
        self.assertIn("［v］bbbbbbbb （非表示）", q06)
        self.assertIn("根拠の申告：general 申告 1 / 採用 0", q06)
        self.assertNotIn("資料に無い問い", self.sections()[("q01", "A", 1)])
        self.assertNotIn("判定の注意", self.sections()[("q02", "A", 1)])  # judge が空なら出さない

    def test_the_answer_is_written_as_is_between_rules(self):
        answers = {"q01": "第1段落です。\n\n## 見出しのような行\n> 引用のような行\n- 箇条\n```\nコード\n```",
                   "q02": "改行で終わる回答\n"}
        self.write_results("base", [make_row("base", qid, 1, "A", answer=answer) for qid, answer in answers.items()])
        code, out, err = self.sheet("--label", "base")
        self.assertEqual(code, 0, err)
        text = (self.sheets / "base.md").read_text(encoding="utf-8")
        self.assertIn(f"回答の全文：\n\n---\n\n{answers['q01']}\n\n---\n", text)
        self.assertIn(f"回答の全文：\n\n---\n\n{answers['q02']}\n---\n", text)   # 末尾の改行は、そのまま（増やさない）
        self.assertNotIn("> 第1段落です。", text)                                 # 引用ブロックにはしない
        self.assertNotIn("\n> 第1段落", text)

    def test_no_index_content_in_any_file_and_the_index_is_not_opened(self):
        code, out, err = self.run_without_index(["sheet", "--label", "base", "--out-dir", str(self.sheets)])
        self.assertEqual(code, 0, err)
        code, out, err = self.run_without_index(["sheet", "--label", "adv", "--out-dir", str(self.sheets)])
        self.assertEqual(code, 0, err)
        self.assertNotIn("【索引の本文】", self.written_text() + out + err)
        self.assertNotIn(CONTENT, (self.sheets / "base.md").read_text(encoding="utf-8"))

    def test_filters_and_file_names(self):
        self.write_results("rep", [make_row("rep", "q01", t, srv) for t in (1, 2) for srv in ("A", "B")])
        cases = [(("--srv", "A"), "rep_A.md", [("q01", "A", 1), ("q01", "A", 2)]),
                 (("--t", "2"), "rep_t2.md", [("q01", "A", 2), ("q01", "B", 2)]),
                 (("--srv", "B", "--t", "1"), "rep_B_t1.md", [("q01", "B", 1)]),
                 ((), "rep.md", [("q01", "A", 1), ("q01", "B", 1), ("q01", "A", 2), ("q01", "B", 2)])]
        for argv, name, keys in cases:
            with self.subTest(argv=argv):
                code, out, err = self.sheet("--label", "rep", *argv)
                self.assertEqual(code, 0, err)
                self.assertEqual(out, f"書きました: {self.sheets / name}（{len(keys)} 件）\n")
                headings = re.findall(r"^## (q\d+) t(\d+) (\w) ", (self.sheets / name).read_text(encoding="utf-8"), re.M)
                self.assertEqual([(qid, srv, int(t)) for qid, t, srv in headings], keys)

    def test_default_out_dir_is_the_grading_dir(self):
        code, out, err = run_main(["sheet", "--label", "base", "--srv", "A", "--t", "1"])
        self.assertEqual(code, 0, err)
        self.assertTrue((self.grading / "base_A_t1.md").is_file())
        self.assertIn("base_A_t1.md（6 件）", out)

    def test_out_dir_is_created_and_the_file_is_overwritten(self):
        nested = self.tmp / "a" / "b"
        self.assertEqual(run_main(["sheet", "--label", "base", "--out-dir", str(nested)])[0], 0)
        (nested / "base.md").write_text("古い内容", encoding="utf-8")
        self.assertEqual(run_main(["sheet", "--label", "base", "--out-dir", str(nested)])[0], 0)
        self.assertNotIn("古い内容", (nested / "base.md").read_text(encoding="utf-8"))

    def test_errors_exit_with_1_and_write_nothing(self):
        cases = {"結果が無い label": (["--label", "nope"], "label=nope の結果"),
                 "条件に合う行が無い": (["--label", "base", "--srv", "B"], "条件"),
                 "t が合わない": (["--label", "base", "--t", "9"], "条件"),
                 "label が 2 つ": (["--label", "base,adv"], "1 つだけ"),
                 "label に使えない文字": (["--label", "../evil"], "使えない文字")}
        for name, (argv, message) in cases.items():
            with self.subTest(name=name):
                code, out, err = self.sheet(*argv)
                self.assertEqual((code, out), (1, ""))
                self.assertIn(message, err)
        self.assertFalse(self.sheets.exists())

    def test_a_row_whose_question_is_not_in_the_question_file_is_still_written(self):
        self.write_results("odd", [make_row("odd", "q99", 1, "A")])
        section = self.sections("odd")[("q99", "A", 1)]
        self.assertIn("## q99 t1 A ［質問ファイルに無い id］", section)
        self.assertIn("（質問ファイルに要点がありません）", section)
        self.assertIn("回答 q99 odd A t1", section)

    def test_broken_result_file_is_an_error_not_a_silent_skip(self):
        (self.results / "bad.jsonl").write_text(json.dumps(make_row("bad", "q01", 1, "A")) + "\n{oops\n", encoding="utf-8")
        code, out, err = self.sheet("--label", "bad")
        self.assertEqual((code, out), (1, ""))
        self.assertIn("2 行目が JSON として読めません", err)


# ---------------------------------------------------------------- 2. block
class BlockTests(AnalyzeCase):
    def test_prints_title_page_visible_id_and_content(self):
        code, out, err = run_main(["block", "aaaaaaaa"])
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out, f"■ aaaaaaaa（1 件）\n第1回 講義資料 p.12（visible=1）{B1}\n{CONTENT}{B1}\n\n")

    def test_invisible_material_and_a_block_without_a_page(self):
        code, out, err = run_main(["block", "bbbbbbbb", "cccccccc"])
        self.assertEqual(code, 0, err)
        self.assertIn(f"第2回 文字起こし p.3（visible=0・非表示）{B2}\n{CONTENT}{B2}\n", out)
        self.assertIn(f"受講の手引き p.-（visible=1）{B3}\n{CONTENT}{B3}\n", out)

    def test_several_candidates_are_all_printed(self):
        code, out, err = run_main(["block", "deadbeef"])
        self.assertEqual(code, 0, err)
        self.assertEqual(out, f"■ deadbeef（2 件）\n第1回 講義資料 p.20（visible=1）{TWIN1}\n{CONTENT}{TWIN1}\n\n"
                              f"第2回 文字起こし p.21（visible=0・非表示）{TWIN2}\n{CONTENT}{TWIN2}\n\n")

    def test_not_found_and_the_order_of_the_arguments(self):
        code, out, err = run_main(["block", "bbbbbbbb", "12345678", "aaaaaaaa"])
        self.assertEqual(code, 0, err)
        self.assertEqual(re.findall(r"^■ .*$", out, re.M), ["■ bbbbbbbb（1 件）", "■ 12345678（0 件）", "■ aaaaaaaa（1 件）"])
        self.assertIn("■ 12345678（0 件）\n見つかりません\n", out)

    def test_full_id_and_upper_case_prefix(self):
        for text in (B1, "AAAAAAAA", B1.upper(), "aaaa"):
            with self.subTest(text=text):
                code, out, err = run_main(["block", text])
                self.assertEqual(code, 0, err)
                self.assertIn(f"（1 件）\n第1回 講義資料 p.12（visible=1）{B1}\n{CONTENT}{B1}\n", out)

    def test_a_prefix_that_is_too_short_prints_nothing(self):
        for argv in (["abc"], ["aaaaaaaa", "abc"], [""]):
            with self.subTest(argv=argv):
                code, out, err = run_main(["block", *argv])
                self.assertEqual((code, out), (1, ""))
                self.assertIn("短すぎます", err)

    def test_writes_no_file_and_reads_the_index_only_in_memory(self):
        before = sorted(self.tmp.rglob("*"))
        real_connect = sqlite3.connect
        with mock.patch.object(sqlite3, "connect", wraps=real_connect) as connect:
            code, out, err = run_main(["block", "aaaaaaaa", "deadbeef"])
        self.assertEqual(code, 0, err)
        connect.assert_called_once_with(":memory:")
        self.assertEqual(sorted(self.tmp.rglob("*")), before)
        self.assertNotIn(CONTENT, self.written_text())   # 本文は、どのファイルにも書かれない
        self.assertIn(CONTENT, out)                       # 標準出力にだけ出る

    def test_index_zip_option_and_index_errors(self):
        other = self.tmp / "other.zip"
        make_index_zip(other)
        self.assertEqual(run_main(["block", "aaaaaaaa", "--index-zip", str(other)])[0], 0)
        broken = {"zip が無い": self.tmp / "none.zip",
                  "data/index.sqlite が zip に無い": self.tmp / "member.zip",
                  "sqlite として読めない": self.tmp / "garbage.zip"}
        make_index_zip(broken["data/index.sqlite が zip に無い"], member="data/other.sqlite")
        make_index_zip(broken["sqlite として読めない"], database=b"this is not a sqlite database" * 10)
        (self.tmp / "plain.zip").write_text("zip ではないファイル", encoding="utf-8")
        broken["zip ではない"] = self.tmp / "plain.zip"
        for name, path in broken.items():
            with self.subTest(name=name):
                code, out, err = run_main(["block", "aaaaaaaa", "--index-zip", str(path)])
                self.assertEqual((code, out), (1, ""))
                self.assertIn("索引", err)

    def test_the_index_may_have_blocks_whose_material_is_missing(self):
        con = sqlite3.connect(":memory:")
        con.executescript("CREATE TABLE materials (id TEXT PRIMARY KEY, title TEXT, visible INTEGER);"
                          "CREATE TABLE blocks (id TEXT PRIMARY KEY, material_id TEXT, block_number INTEGER, content TEXT, page_number INTEGER);")
        con.execute("INSERT INTO blocks VALUES ('eeeeeeee-0000', 'none', 1, '孤立した本文', 7)")
        database = con.serialize()
        con.close()
        orphan = self.tmp / "orphan.zip"
        make_index_zip(orphan, database=database)
        code, out, err = run_main(["block", "eeeeeeee", "--index-zip", str(orphan)])
        self.assertEqual(code, 0, err)
        self.assertIn("（資料名なし） p.7（visible=?）eeeeeeee-0000\n孤立した本文\n", out)


# ---------------------------------------------------------------- 3. stats
BASE_STATS = [
    "[base / A] 件数=6",
    "  判定: ○ 3 / △ 2 / × 1 / 未判定 0",
    "  秒数(s): 合計=42 中央値=7",
    "  入力トークン(in): 合計=210000 中央値=35000",
    "  出力トークン(out): 合計=3600 中央値=600",
    "  検索を 1 回以上呼んだ問: 5 / 6",
    "  検索: 1 問あたりの呼び出し 平均=1.17 内訳={0: 1, 1: 3, 2: 2} / 1 回あたりの hits 平均=1.57 件",
    "  検索の中身: ツール別の呼び出し={keyword_search: 4, vector_search: 3} / hits のうち非表示=2 件",
    "  出典ブロックが 1 つ以上返った問: 4 / 資料にある問 5",
    "  出典ブロックが 1 つ以上引用された問: 3 / 資料にある問 5",
    "  出典ブロックの合計（資料にある問）: 返った 4 / 7、引用された 3 / 7",
    "  根拠を申告した問: 4 / 6",
    "  answer_type: general=1 grounded=2 mixed=1 undeclared=2",
    "  外した ID の理由: not_returned=1 not_visible=3 / not_visible が 1 件以上ある問: 2 / 6",
    "  分類: 検索の取りこぼし=2 根拠外の混入=1",
]


class StatsTests(AnalyzeCase):
    def stats(self, *argv):
        return self.run_without_index(["stats", *argv])

    def test_one_label_sums_medians_counts_and_breakdowns(self):
        code, out, err = self.stats("--label", "base")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out.split("\n"), [*BASE_STATS, ""])  # 比較は出ない（A だけ）

    def test_json_has_the_same_numbers(self):
        code, out, err = self.stats("--label", "base", "--json")
        self.assertEqual((code, err), (0, ""))
        data = json.loads(out)
        self.assertEqual(data["comparisons"], [])
        (group,) = data["groups"]
        self.assertEqual((group["label"], group["srv"], group["count"]), ("base", "A", 6))
        self.assertEqual(group["verdicts"], {"○": 3, "△": 2, "×": 1, "未判定": 0})
        self.assertEqual(group["seconds"], {"n": 6, "sum": 42, "median": 7})
        self.assertEqual(group["input_tokens"], {"n": 6, "sum": 210000, "median": 35000})
        self.assertEqual(group["output_tokens"], {"n": 6, "sum": 3600, "median": 600})
        self.assertEqual(group["search"], {"questions_with_calls": 5, "calls": 7, "calls_per_question_mean": 1.167,
                                           "calls_per_question": {"0": 1, "1": 3, "2": 2},
                                           "tools": {"keyword_search": 4, "vector_search": 3},
                                           "hits": 11, "hits_per_call_mean": 1.571, "hidden_hits": 2})
        self.assertEqual((group["answerable_questions"], group["source_returned_questions"], group["source_cited_questions"]), (5, 4, 3))
        self.assertEqual(group["source_blocks"], {"total": 7, "returned": 4, "cited": 3})
        self.assertEqual(group["declared_questions"], 4)
        self.assertEqual(group["answer_types"], {"general": 1, "grounded": 2, "mixed": 1, "undeclared": 2})
        self.assertEqual(group["rejected_reasons"], {"not_returned": 1, "not_visible": 3})   # 件数は 3、not_visible がある問は 2
        self.assertEqual(group["questions_with_not_visible"], 2)
        self.assertEqual(group["categories"], {"検索の取りこぼし": 2, "根拠外の混入": 1})

    def test_a_and_b_in_one_label_are_compared_on_the_pairs_only(self):
        code, out, err = self.stats("--label", "adv", "--json")
        self.assertEqual((code, err), (0, ""))
        data = json.loads(out)
        self.assertEqual([(g["label"], g["srv"], g["count"]) for g in data["groups"]], [("adv", "A", 4), ("adv", "B", 5)])
        (comparison,) = data["comparisons"]
        self.assertEqual((comparison["label"], comparison["pairs"], comparison["only_A"], comparison["only_B"]), ("adv", 4, 0, 1))
        # 入力：A の合計 100000・中央値 25000、B（組になった 4 件だけ）の合計 55000・中央値 15000。組ごとの比は 0.5, 0.75, 0.5, 0.5
        self.assertEqual(comparison["input_tokens"], {"pairs": 4, "A": {"sum": 100000, "median": 25000}, "B": {"sum": 55000, "median": 15000},
                                                      "sum_ratio": 0.55, "median_ratio": 0.6, "pair_ratio_median": 0.5})
        # 秒数：A 20・5、B 14・3。組ごとの比は 0.5, 1, 1, 0.5
        self.assertEqual(comparison["seconds"], {"pairs": 4, "A": {"sum": 20, "median": 5}, "B": {"sum": 14, "median": 3},
                                                 "sum_ratio": 0.7, "median_ratio": 0.6, "pair_ratio_median": 0.75})
        self.assertEqual(comparison["output_tokens"], {"pairs": 4, "A": {"sum": 2400, "median": 600}, "B": {"sum": 2400, "median": 600},
                                                       "sum_ratio": 1, "median_ratio": 1, "pair_ratio_median": 1})
        self.assertEqual((comparison["judged_pairs"], comparison["unjudged_pairs"]), (4, 0))
        self.assertEqual(comparison["verdicts"], {"A": {"○": 2, "△": 1, "×": 1}, "B": {"○": 2, "△": 2, "×": 0},
                                                  "B_minus_A": {"○": 0, "△": 1, "×": -1}})
        self.assertEqual(comparison["differences"], [{"id": "q02", "t": 1, "A": "○", "B": "△"}, {"id": "q04", "t": 1, "A": "×", "B": "○"}])
        # B だけにある q05 は、B の件数と判定の数には入るが、比には入らない
        self.assertEqual(data["groups"][1]["verdicts"], {"○": 3, "△": 2, "×": 0, "未判定": 0})
        self.assertEqual(data["groups"][1]["input_tokens"]["sum"], 56000)

    def test_a_and_b_comparison_in_text(self):
        code, out, err = self.stats("--label", "adv")
        self.assertEqual((code, err), (0, ""))
        lines = out.split("\n")
        self.assertIn("[adv / A] 件数=4", lines)
        self.assertIn("[adv / B] 件数=5", lines)
        start = lines.index("[adv] A と B の比較（同じ (id, t) の組 4 組。A だけ 0 / B だけ 1）")
        self.assertEqual(lines[start:start + 6], [
            "[adv] A と B の比較（同じ (id, t) の組 4 組。A だけ 0 / B だけ 1）",
            "  秒数(s): 合計 A=20 B=14 比(B/A)=0.700（-30.0%） / 中央値 A=5 B=3 比=0.600（-40.0%） / 組ごとの比（B÷A）の中央値=0.750（-25.0%）",
            "  入力トークン(in): 合計 A=100000 B=55000 比(B/A)=0.550（-45.0%） / 中央値 A=25000 B=15000 比=0.600（-40.0%） / 組ごとの比（B÷A）の中央値=0.500（-50.0%）",
            "  出力トークン(out): 合計 A=2400 B=2400 比(B/A)=1.000（±0.0%） / 中央値 A=600 B=600 比=1.000（±0.0%） / 組ごとの比（B÷A）の中央値=1.000（±0.0%）",
            "  判定の比較（両方に判定がある 4 組）: ○ A=2 B=2（差 ±0） / △ A=1 B=2（差 +1） / × A=1 B=0（差 -1）",
            "  判定が A と B で違う id: q02（A=○ B=△）、q04（A=× B=○）",
        ])

    def test_the_comparison_leaves_out_pairs_that_lack_a_judgment_on_either_side(self):
        self.write_judgments([item for item in all_judgments() if not (item["label"] == "adv" and item["id"] == "q02" and item["srv"] == "A")])
        code, out, err = self.stats("--label", "adv", "--json")
        self.assertEqual((code, err), (0, ""))
        (comparison,) = json.loads(out)["comparisons"]
        self.assertEqual((comparison["pairs"], comparison["judged_pairs"], comparison["unjudged_pairs"]), (4, 3, 1))
        self.assertEqual(comparison["verdicts"], {"A": {"○": 1, "△": 1, "×": 1}, "B": {"○": 2, "△": 1, "×": 0},
                                                  "B_minus_A": {"○": 1, "△": 0, "×": -1}})
        self.assertEqual(comparison["differences"], [{"id": "q04", "t": 1, "A": "×", "B": "○"}])
        self.assertEqual(comparison["input_tokens"]["pairs"], 4)       # 秒数・トークンの比は、判定の有無によらず 4 組
        code, out, err = self.stats("--label", "adv")
        self.assertIn("  （どちらかが未判定の組: 1）", out)
        self.judgments.unlink()
        code, out, err = self.stats("--label", "adv")
        self.assertIn("  判定の比較: 両方に判定がある組がありません", out)
        self.assertIn("  判定: 未判定 4", out)

    def test_several_labels_are_reported_in_the_given_order(self):
        code, out, err = self.stats("--label", "step2,base,adv")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(re.findall(r"^\[(\S+ / \w)\]", out, re.M), ["step2 / A", "base / A", "adv / A", "adv / B"])
        self.assertEqual(out.count("A と B の比較"), 1)      # 比較は、A と B が両方ある label だけ
        code, out, err = self.stats("--label", "adv,base")
        self.assertLess(out.index("[adv] A と B の比較"), out.index("[base / A]"))   # 比較は、その label の集計の直後（label ごとにまとまる）
        self.assertLess(out.index("[adv / B]"), out.index("[adv] A と B の比較"))
        self.assertIn("\n\n[base / A] 件数=6\n", out)                                  # label の間は空行で区切る
        self.assertEqual(run_main(["stats", "--label", "base,base"])[1], run_main(["stats", "--label", "base"])[1])  # 重なりは 1 つにまとめる

    def test_unjudged_rows_are_counted_as_unjudged(self):
        self.write_judgments([make_judgment("base", "q01", "A", "○"), make_judgment("base", "q04", "A", "×")])
        code, out, err = self.stats("--label", "base")
        self.assertEqual(code, 0, err)
        self.assertIn("  判定: ○ 1 / △ 0 / × 1 / 未判定 4", out)
        self.assertIn("  分類: （分類なし）=1", out)        # × に分類が書いていない

    def test_no_judgment_file_means_everything_is_unjudged(self):
        self.judgments.unlink()
        code, out, err = self.stats("--label", "base")
        self.assertEqual(code, 0)
        self.assertIn("  判定: 未判定 6", out)
        self.assertNotIn("  分類:", out)
        self.assertIn("判定ファイル", err)
        code, out, err = self.stats("--label", "base", "--json")
        self.assertEqual(json.loads(out)["groups"][0]["verdicts"], {"○": 0, "△": 0, "×": 0, "未判定": 6})  # JSON の標準出力は JSON だけ
        code, out, err = self.stats("--label", "base", "--judgments", str(self.tmp / "nope.jsonl"))
        self.assertEqual((code, out), (1, ""))                     # 明示した判定ファイルが無いのは、誤り
        self.assertIn("がありません", err)

    def test_judgments_option_reads_another_file(self):
        other = self.tmp / "other.jsonl"
        write_jsonl(other, [make_judgment("base", "q01", "A", "×", "不完全")])
        code, out, err = self.stats("--label", "base", "--judgments", str(other))
        self.assertEqual(code, 0, err)
        self.assertIn("  判定: ○ 0 / △ 0 / × 1 / 未判定 5", out)
        self.assertIn("  分類: 不完全=1", out)

    def test_look_alike_marks_are_normalised_and_unknown_ones_are_rejected(self):
        self.write_judgments([make_judgment("base", "q01", "A", "〇"), make_judgment("base", "q02", "A", "▲"),
                              make_judgment("base", "q03", "A", " x "), make_judgment("base", "q04", "A", "◯")])
        code, out, err = self.stats("--label", "base")
        self.assertEqual(code, 0, err)
        self.assertIn("  判定: ○ 2 / △ 1 / × 1 / 未判定 2", out)
        self.write_judgments([make_judgment("base", "q01", "A", "良い")])
        code, out, err = self.stats("--label", "base")
        self.assertEqual((code, out), (1, ""))
        self.assertIn("verdict が ○・△・× ではありません", err)
        self.assertIn("base q01 t1 A", err)

    def test_the_last_line_wins_and_an_empty_verdict_clears_a_judgment(self):
        self.write_judgments([make_judgment("base", "q01", "A", "○"), make_judgment("base", "q01", "A", "×", "不完全"),
                              make_judgment("base", "q02", "A", "△"), make_judgment("base", "q02", "A", "")])
        code, out, err = self.stats("--label", "base")
        self.assertEqual(code, 0, err)
        self.assertIn("  判定: ○ 0 / △ 0 / × 1 / 未判定 5", out)

    def test_a_judgment_line_without_a_key_is_an_error(self):
        self.write_judgments([{"label": "base", "id": "q01", "verdict": "○"}])
        code, out, err = self.stats("--label", "base")
        self.assertEqual((code, out), (1, ""))
        self.assertIn("srv", err)
        self.assertIn("t", err)
        self.judgments.write_text("{壊れた行\n", encoding="utf-8")
        self.assertEqual(self.stats("--label", "base")[0], 1)

    def test_the_trial_may_be_written_as_a_string_in_the_judgment_file(self):
        self.write_judgments([{"label": "base", "id": "q01", "t": "1", "srv": "A", "verdict": "○"},
                              {"label": " base ", "id": "q02 ", "t": 1, "srv": " A", "verdict": "×", "category": "不完全"}])
        code, out, err = self.stats("--label", "base")
        self.assertEqual(code, 0, err)
        self.assertIn("  判定: ○ 1 / △ 0 / × 1 / 未判定 4", out)

    def test_judgments_for_other_runs_are_not_counted(self):
        self.write_judgments([make_judgment("base", "q01", "B", "○"), make_judgment("base", "q01", "A", "○", t=2),
                              make_judgment("other", "q01", "A", "○")])
        code, out, err = self.stats("--label", "base")
        self.assertIn("  判定: 未判定 6", out)

    def test_ids_that_are_not_in_the_question_file_are_left_out_of_the_source_counts(self):
        self.write_results("odd", [make_row("odd", "q99", 1, "A", calls=[("keyword_search", "x", [make_hit(B1)])]),
                                   make_row("odd", "q01", 1, "A", calls=[("keyword_search", "x", [make_hit(B1)])])])
        code, out, err = self.stats("--label", "odd")
        self.assertEqual(code, 0, err)
        self.assertIn("  出典ブロックが 1 つ以上返った問: 1 / 資料にある問 1", out)
        self.assertIn("質問ファイルに無い id は、出典の数に入れていません: q99", out)

    def test_missing_values_are_left_out_of_the_sums_and_said_so(self):
        self.write_results("gaps", [make_row("gaps", "q01", 1, "A", s=1.0), make_row("gaps", "q02", 1, "A", s=None),
                                    make_row("gaps", "q03", 1, "A", s=3.0)])
        code, out, err = self.stats("--label", "gaps")
        self.assertEqual(code, 0, err)
        self.assertIn("  秒数(s): 合計=4 中央値=2（値がある 2 件のみ）", out)
        self.assertIn("  入力トークン(in): 合計=3000 中央値=1000\n", out)

    def test_an_even_count_gives_a_fractional_median(self):
        self.write_results("even", [make_row("even", "q01", 1, "A", tokens_in=1000, s=1.25), make_row("even", "q02", 1, "A", tokens_in=2001, s=2.5)])
        code, out, err = self.stats("--label", "even")
        self.assertIn("入力トークン(in): 合計=3001 中央値=1500.50", out)
        self.assertIn("秒数(s): 合計=3.75 中央値=1.88", out)   # 1.875 → 小数 2 桁

    def test_errors(self):
        for argv, message in ((["--label", "nope"], "label=nope の結果"), (["--label", "a b"], "使えない文字"), (["--label", ","], "label を指定")):
            with self.subTest(argv=argv):
                code, out, err = self.stats(*argv)
                self.assertEqual((code, out), (1, ""))
                self.assertIn(message, err)


# ---------------------------------------------------------------- 4. table
class TableTests(AnalyzeCase):
    def table(self, *argv):
        return self.run_without_index(["table", *argv])

    def test_rows_use_short_viewpoints_and_the_first_label_wins(self):
        code, out, err = self.table("--label", "step2,base")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out.split("\n"), [
            "| q01 | 手順 | アプリはどう片付ける？ | △ | 断りのない補足 |",
            "| q02 | 回またぎ | 第4回と第8回の違いは？ | △ | 第8回が返らない |",
            "| q03 | 数字 | 締切はいつ？ | ○ | |",
            "| q04 | 条件 | あとから出せる？ | × | 検索せず答えた |",
            "| q05 | 用語 | ハーネスとは？ | △ | p22 が返らない |",
            "| q06 | 資料に無い | DPO とは？ | ○ | 資料に無いと述べた |",
            "",
            "- 失敗の分類と件数：検索の取りこぼし 2 件（q02・q05）、不完全 1 件（q01）、根拠外の混入 1 件（q04）",
            "- 判定の合計：○ 2・△ 3・× 1",
            "",
        ])

    def test_the_label_order_decides_which_run_is_used(self):
        code, out, err = self.table("--label", "base,step2")
        self.assertEqual(code, 0, err)
        self.assertIn("| q01 | 手順 | アプリはどう片付ける？ | ○ | 資料どおり |", out)
        self.assertIn("- 失敗の分類と件数：検索の取りこぼし 2 件（q02・q05）、根拠外の混入 1 件（q04）", out)
        self.assertIn("- 判定の合計：○ 3・△ 2・× 1", out)

    def test_the_warm_up_question_is_not_a_row(self):
        code, out, err = self.table("--label", "base")
        self.assertNotIn("q00", out)
        self.assertEqual(len(re.findall(r"^\| q\d+ ", out, re.M)), 6)

    def test_every_row_has_the_shape_of_the_answer_md_table(self):
        code, out, err = self.table("--label", "base")
        rows = [line for line in out.split("\n") if line.startswith("|")]
        for line in rows:
            self.assertRegex(line, r"^\| q\d\d \| \S+ \| .+ \| ([○△×]| ) \|( .+ | )\|$")

    def test_srv_and_t_choose_the_row_and_a_question_without_a_result_has_empty_cells(self):
        code, out, err = self.table("--label", "adv", "--srv", "B")
        self.assertEqual(code, 0)
        self.assertIn("| q01 | 手順 | アプリはどう片付ける？ | ○ | B1 |", out)
        self.assertIn("| q02 | 回またぎ | 第4回と第8回の違いは？ | △ | top_k=3 で外れた |", out)
        self.assertIn("| q05 | 用語 | ハーネスとは？ | ○ | B5 |", out)
        self.assertIn("| q06 | 資料に無い | DPO とは？ | | |", out)            # 結果が無い問は、判定とメモが空
        self.assertIn("- 失敗の分類と件数：不完全 1 件（q03）、検索の取りこぼし 1 件（q02）", out)
        self.assertIn("- 判定の合計：○ 3・△ 2・× 0（未判定 1）", out)
        self.assertIn("結果が無い問: q06", err)
        self.write_results("rep", [make_row("rep", "q01", t, srv) for t in (1, 2) for srv in ("A", "B")])
        self.write_judgments([make_judgment("rep", "q01", srv, verdict, memo=f"{srv}{t}", t=t)
                              for (srv, t, verdict) in (("A", 1, "○"), ("B", 1, "△"), ("A", 2, "×"), ("B", 2, "○"))])
        self.assertIn("| q01 | 手順 | アプリはどう片付ける？ | ○ | A1 |", self.table("--label", "rep")[1])                      # 既定は A・t=1
        self.assertIn("| q01 | 手順 | アプリはどう片付ける？ | ○ | B2 |", self.table("--label", "rep", "--srv", "B", "--t", "2")[1])
        self.assertIn("| q01 | 手順 | アプリはどう片付ける？ | × | A2 |", self.table("--label", "rep", "--t", "2")[1])

    def test_a_row_without_a_judgment_has_empty_cells_and_is_counted_as_unjudged(self):
        self.write_judgments([make_judgment("base", "q01", "A", "○", memo="資料どおり"), make_judgment("base", "q02", "A", "△")])
        code, out, err = self.table("--label", "base")
        self.assertEqual(code, 0, err)
        self.assertIn("| q01 | 手順 | アプリはどう片付ける？ | ○ | 資料どおり |", out)
        self.assertIn("| q02 | 回またぎ | 第4回と第8回の違いは？ | △ | |", out)    # 判定はあるが、メモと分類は無い
        self.assertIn("| q03 | 数字 | 締切はいつ？ | | |", out)
        self.assertIn("- 失敗の分類と件数：（分類なし） 1 件（q02）", out)
        self.assertIn("- 判定の合計：○ 1・△ 1・× 0（未判定 4）", out)
        self.assertEqual(err, "")      # 結果はあるので、「結果が無い問」は出さない

    def test_no_judgments_at_all(self):
        self.judgments.unlink()
        code, out, err = self.table("--label", "base")
        self.assertEqual(code, 0)
        self.assertIn("| q01 | 手順 | アプリはどう片付ける？ | | |", out)
        self.assertIn("- 失敗の分類と件数：なし", out)
        self.assertIn("- 判定の合計：未判定 6", out)

    def test_pipes_and_newlines_do_not_break_the_table(self):
        write_jsonl(self.questions, [make_question("q01", "条件", "A | B のどちら？\nそれとも C？")])
        self.write_results("pipe", [make_row("pipe", "q01", 1, "A")])
        self.write_judgments([make_judgment("pipe", "q01", "A", "△", "不完全", "a|b\nc")])
        code, out, err = self.table("--label", "pipe")
        self.assertEqual(code, 0, err)
        self.assertIn("| q01 | 条件 | A \\| B のどちら？ それとも C？ | △ | a\\|b c |", out)

    def test_a_viewpoint_that_has_no_short_name_is_written_as_is(self):
        write_jsonl(self.questions, [make_question("q01", "新しい観点", "質問")])
        self.write_results("odd", [make_row("odd", "q01", 1, "A")])
        self.assertIn("| q01 | 新しい観点 | 質問 | | |", self.table("--label", "odd")[1])

    def test_all_six_viewpoints_have_the_agreed_short_names(self):
        self.assertEqual(analyze.VIEWPOINT_SHORT, {"手順・コマンド": "手順", "回をまたぐ": "回またぎ", "数字・期限": "数字",
                                                    "条件": "条件", "用語・概念": "用語", "資料にない": "資料に無い"})

    def test_questions_are_listed_in_id_order_not_file_order(self):
        write_jsonl(self.questions, [make_question("q10", "条件", "十番"), make_question("q9", "条件", "九番"), make_question("q00", "条件", "零番")])
        self.write_results("order", [make_row("order", "q9", 1, "A")])
        rows = re.findall(r"^\| (q\d+) ", self.table("--label", "order")[1], re.M)
        self.assertEqual(rows, ["q9", "q10"])       # 文字の順（q10 が先）ではなく、番号の順

    def test_errors(self):
        code, out, err = self.table("--label", "nope")
        self.assertEqual((code, out), (1, ""))
        self.assertIn("label=nope の結果", err)


# ---------------------------------------------------------------- 5. diff
class DiffTests(AnalyzeCase):
    def diff(self, *argv):
        return self.run_without_index(["diff", *argv])

    def test_lists_the_ids_whose_judgments_differ_between_two_runs(self):
        code, out, err = self.diff("--a", "step2,base:A", "--b", "adv:A")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out.split("\n"), [
            "a: step2,base（srv=A）6 件",
            "b: adv（srv=A）4 件",
            "共通の (id, t): 4 組（a だけ 2 / b だけ 0）",
            "判定がそろった組: 4 組（どちらかが未判定: 0 組）",
            "a の判定（そろった組のうち）: ○ 1 / △ 2 / × 1",
            "b の判定（そろった組のうち）: ○ 2 / △ 1 / × 1",
            "判定が同じ: 1 組 / 違う: 3 組",
            "食い違い:",
            "- q01：a △ → b ○",
            "  - a（step2）：不完全　断りのない補足",
            "  - b（adv）：A1",
            "- q02：a △ → b ○",
            "  - a（base）：検索の取りこぼし　第8回が返らない",
            "  - b（adv）：A2",
            "- q03：a ○ → b △",
            "  - a（base）：（分類・メモなし）",
            "  - b（adv）：不完全　A3",
            "",
        ])

    def test_the_server_part_is_optional_and_means_a(self):
        self.assertEqual(self.diff("--a", "base", "--b", "adv")[1], self.diff("--a", "base:A", "--b", "adv:A")[1])
        code, out, err = self.diff("--a", "adv:A", "--b", "adv:B")
        self.assertEqual(code, 0, err)
        self.assertIn("a: adv（srv=A）4 件\nb: adv（srv=B）5 件\n共通の (id, t): 4 組（a だけ 0 / b だけ 1）", out)
        self.assertIn("判定が同じ: 2 組 / 違う: 2 組", out)
        self.assertIn("- q02：a ○ → b △", out)
        self.assertIn("- q04：a × → b ○", out)

    def test_the_same_run_against_itself_has_no_differences(self):
        code, out, err = self.diff("--a", "base:A", "--b", "base:A")
        self.assertEqual(code, 0, err)
        self.assertIn("判定が同じ: 6 組 / 違う: 0 組", out)
        self.assertNotIn("食い違い", out)

    def test_pairs_are_matched_on_id_and_trial(self):
        self.write_results("rep", [make_row("rep", "q01", t, srv) for t in (1, 2, 3) for srv in ("A", "B")])
        verdicts = {("A", 1): "○", ("A", 2): "○", ("A", 3): "△", ("B", 1): "○", ("B", 2): "△", ("B", 3): "△"}
        self.write_judgments([make_judgment("rep", "q01", srv, verdict, memo=f"{srv}{t}", t=t) for (srv, t), verdict in verdicts.items()])
        code, out, err = self.diff("--a", "rep:A", "--b", "rep:B")
        self.assertEqual(code, 0, err)
        self.assertIn("共通の (id, t): 3 組（a だけ 0 / b だけ 0）", out)
        self.assertIn("判定が同じ: 2 組 / 違う: 1 組", out)
        self.assertIn("- q01 t2：a ○ → b △", out)
        self.assertNotIn("- q01：", out)     # t=1 の組は、同じ判定

    def test_a_pair_without_a_judgment_on_either_side_is_set_aside(self):
        self.write_judgments([item for item in all_judgments() if not (item["label"] == "adv" and item["id"] == "q02" and item["srv"] == "A")])
        code, out, err = self.diff("--a", "adv:A", "--b", "adv:B")
        self.assertEqual(code, 0, err)
        self.assertIn("判定がそろった組: 3 組（どちらかが未判定: 1 組）", out)
        self.assertNotIn("- q02：", out)
        self.assertIn("- q04：a × → b ○", out)

    def test_nothing_to_compare(self):
        code, out, err = self.diff("--a", "base:A", "--b", "base:B")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("b: base（srv=B）0 件", out)
        self.assertIn("共通の (id, t): 0 組（a だけ 6 / b だけ 0）", out)
        self.assertIn("判定の比較: 両方に判定がある組がありません", out)
        self.judgments.unlink()
        code, out, err = self.diff("--a", "base:A", "--b", "adv:A")
        self.assertEqual(code, 0)
        self.assertIn("判定がそろった組: 0 組（どちらかが未判定: 4 組）", out)

    def test_errors(self):
        cases = [(["--a", "nope", "--b", "base"], "label=nope の結果"), (["--a", "base:C", "--b", "base"], "srv は A か B"),
                 (["--a", "base", "--b", "a b"], "使えない文字"), (["--a", ":A", "--b", "base"], "label を指定")]
        for argv, message in cases:
            with self.subTest(argv=argv):
                code, out, err = self.diff(*argv)
                self.assertEqual((code, out), (1, ""))
                self.assertIn(message, err)
        code, out, err = self.diff("--a", "base", "--b", "adv", "--judgments", str(self.tmp / "nope.jsonl"))
        self.assertEqual((code, out), (1, ""))


# ---------------------------------------------------------------- 6. その他
class MiscTests(unittest.TestCase):
    def test_default_locations_are_the_agreed_ones(self):
        here = ANALYZE_PATH.parent
        root = here.parents[1]
        fresh = load_analyze("lec09_analyze_defaults")
        self.assertEqual((fresh.HERE, fresh.ROOT), (here, root))
        self.assertEqual(root / "lectures" / "09", here)
        self.assertEqual(fresh.RESULTS_DIR, here / "results")
        self.assertEqual(fresh.QUESTIONS_PATH, here / "questions.jsonl")
        self.assertEqual(fresh.GRADING_DIR, root / ".agent" / "lec09" / "grading")
        self.assertEqual(fresh.JUDGMENTS_PATH, root / ".agent" / "lec09" / "grading" / "judgments.jsonl")
        self.assertEqual(fresh.INDEX_ZIP, root / "notebooks" / "aie-index-gemini.zip")
        self.assertEqual(fresh.INDEX_MEMBER, "data/index.sqlite")

    def test_help_works_for_every_command(self):
        for argv in ([], ["sheet"], ["block"], ["stats"], ["table"], ["diff"]):
            with self.subTest(argv=argv), contextlib.redirect_stdout(io.StringIO()) as out, self.assertRaises(SystemExit) as caught:
                analyze.main([*argv, "--help"])
            self.assertEqual(caught.exception.code, 0)
            self.assertIn("usage:", out.getvalue())

    def test_usage_errors_exit_with_1(self):
        cases = [[], ["bogus"], ["sheet"], ["sheet", "--label", "x", "--srv", "C"], ["table", "--label", "x", "--t", "x"], ["block"], ["diff", "--a", "x"]]
        for argv in cases:
            with self.subTest(argv=argv), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as caught:
                analyze.main(argv)
            self.assertEqual(caught.exception.code, 1)

    def test_runs_under_python_isolated_mode(self):
        """python3 -I（自分以外のファイルを import しない）で動く。同じ場所の runs.py や、カレントディレクトリの .py を読まない。"""
        tmp = Path(tempfile.mkdtemp(prefix="lec09-analyze-iso-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        make_index_zip(tmp / "index.zip")
        (tmp / "json.py").write_text("raise RuntimeError('カレントディレクトリの json.py を読んだ')\n", encoding="utf-8")  # -I なら読まれない
        for argv, expected in ((["--help"], "usage:"), (["block", "aaaaaaaa", "--index-zip", str(tmp / "index.zip")], f"第1回 講義資料 p.12（visible=1）{B1}")):
            with self.subTest(argv=argv):
                done = subprocess.run([sys.executable, "-I", str(ANALYZE_PATH), *argv], cwd=tmp, capture_output=True,
                                      encoding="utf-8", timeout=120)
                self.assertEqual((done.returncode, done.stderr), (0, ""))
                self.assertIn(expected, done.stdout)

    def test_only_the_standard_library_is_imported(self):
        tree = ast.parse(ANALYZE_PATH.read_text(encoding="utf-8"))
        modules = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                modules |= {alias.name.split(".")[0] for alias in node.names}
            elif isinstance(node, ast.ImportFrom):
                self.assertEqual(node.level, 0, "相対 import は使わない")
                modules.add((node.module or "").split(".")[0])
        self.assertTrue(modules)
        self.assertLessEqual(modules, set(sys.stdlib_module_names))
        self.assertNotIn("runs", modules)

    def test_syntax_that_python_3_11_cannot_read_is_not_used(self):
        """3.12 の構文（type 文・ジェネリクス）と、3.12 で広がった f 文字列の書き方（式の中で同じ引用符・\\・改行を使う）を使っていない。"""
        for path in (ANALYZE_PATH, Path(__file__).resolve()):
            source = path.read_text(encoding="utf-8")
            ast.parse(source, feature_version=(3, 11))   # type 文・ジェネリクスなどは、ここで弾かれる（f 文字列の新しい書き方は弾かれない）
        if not hasattr(tokenize, "FSTRING_START"):
            return  # 3.12 より前の字句解析は、新しい書き方をそもそも読めない
        for path in (ANALYZE_PATH, Path(__file__).resolve()):
            frames = []      # いま開いている f 文字列。[引用符, 式の波括弧の深さ]
            for token in tokenize.generate_tokens(io.StringIO(path.read_text(encoding="utf-8")).readline):
                where = f"{path.name} {token.start[0]} 行目"
                if token.type == tokenize.FSTRING_START:
                    quote = token.string.lstrip("fFrRbBuU")
                    self.assertFalse(any(frame[1] > 0 and frame[0] == quote for frame in frames), f"{where}: f 文字列の式の中で、同じ引用符の f 文字列を使っている")
                    frames.append([quote, 0])
                elif token.type == tokenize.FSTRING_END:
                    frames.pop()
                elif frames and token.type == tokenize.OP and token.string in "{}":
                    frames[-1][1] += 1 if token.string == "{" else -1
                elif frames and frames[-1][1] > 0:    # f 文字列の式（{ } の中）
                    self.assertNotIn("\\", token.string, f"{where}: f 文字列の式の中に \\ がある")
                    self.assertNotIn(token.type, (tokenize.NL, tokenize.NEWLINE, tokenize.COMMENT), f"{where}: f 文字列の式が複数行・コメントつき")
                    if token.type == tokenize.STRING:
                        self.assertNotEqual(token.string.lstrip("rRbBuUfF")[:1], frames[-1][0][:1], f"{where}: f 文字列の中で同じ引用符を使っている")

    def test_stdout_and_stderr_are_separate_streams(self):
        """エラーは標準エラーに出す（標準出力は、表・JSON・本文だけ）。"""
        tmp = Path(tempfile.mkdtemp(prefix="lec09-analyze-err-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        done = subprocess.run([sys.executable, "-I", str(ANALYZE_PATH), "stats", "--label", "nope", "--results-dir", str(tmp)],
                              capture_output=True, encoding="utf-8", timeout=120)
        self.assertEqual((done.returncode, done.stdout), (1, ""))
        self.assertIn("label=nope の結果", done.stderr)


if __name__ == "__main__":
    unittest.main()
