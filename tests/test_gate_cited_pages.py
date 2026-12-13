"""第8回 宿題（実装）: 『出典のページ』のルールのテスト（APIキー不要）。"""

import pytest
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import FunctionModel

from app import agent as agent_module
from app import gate

HIT = {"page_id": "lec02-main-p052", "lecture": 2, "page": 52, "content": "元の重みは固定し、差分だけを学習する"}
CASE = {"id": "lec02-lora", "question": "LoRAは何を固定しますか？", "expect_lecture": 2}
SEARCHED = ["search_materials"]
OTHER_RULES = ["citation", "searched", "no_search_error", "expected_lecture"]  # 「出典のページ」以外の 4 つ


def fake_model(answer: str) -> FunctionModel:
    """1回目は検索を呼び、2回目に answer を返す偽モデル。"""

    def respond(messages, info):
        searched = any(isinstance(p, ToolReturnPart) for m in messages for p in m.parts)
        if not searched:
            return ModelResponse(parts=[ToolCallPart("search_materials", {"query": "LoRA"})])
        return ModelResponse(parts=[TextPart(answer)])

    return FunctionModel(respond)


def run_answer(monkeypatch, answer: str) -> dict:
    """検索では第2回 p.52 だけが取得できて、偽モデルが answer を返したときの、run_case の結果。"""
    monkeypatch.setattr("app.retrieval.search", lambda *args, **kwargs: [HIT])
    return gate.run_case(agent_module.agent, CASE, fake_model(answer))


# ---------------------------------------------------------------- 1. スライドの例
def test_slide_example():
    checks = gate.check_answer("固定します（第2回・PDF p.52）", SEARCHED, [], 2, {(2, 52)})
    assert len(checks) == 5 and all(checks.values())
    checks = gate.check_answer("固定します（第2回・PDF p.99）", SEARCHED, [], 2, {(2, 52)})
    assert not checks["cited_pages_retrieved"]
    assert all(checks[name] for name in OTHER_RULES)


# ---------------------------------------------------------------- 2〜7. 出典からページを取り出す
@pytest.mark.parametrize("citation", [
    "第2回・PDF p.51, p.52", "第2回・PDF p.51、p.52", "第2回・PDF p.51・p.52", "第2回・PDF p.51/p.52",
])
def test_pages_separated_by_a_delimiter(citation):
    assert gate.cited_pages(citation) == {(2, 51), (2, 52)}


def test_page_range():
    assert gate.cited_pages("第2回・PDF p.51-53") == {(2, 51), (2, 52), (2, 53)}
    assert gate.cited_pages("第2回・PDF p.51〜p.52") == {(2, 51), (2, 52)}
    assert gate.cited_pages("第2回・PDF pp.51～52") == {(2, 51), (2, 52)}  # 全角の波ダッシュ


@pytest.mark.parametrize("dash", ["-", "‐", "–", "−", "〜", "～", "~"])
def test_range_symbols(dash):
    """範囲の記号は、ハイフン・各種のダッシュ・波ダッシュのどれでも読む。"""
    assert gate.cited_pages(f"第2回・PDF p.51{dash}53") == {(2, 51), (2, 52), (2, 53)}


def test_too_wide_or_reversed_range_means_both_ends():
    assert gate.cited_pages("第2回・PDF p.1-70") == {(2, 1), (2, 70)}
    assert gate.cited_pages("第2回・PDF p.52-51") == {(2, 52), (2, 51)}
    # MAX_RANGE ページ先までは範囲として読み、1 ページでも超えたら両端の 2 ページ
    edge = 1 + gate.MAX_RANGE
    assert len(gate.cited_pages(f"第2回・PDF p.1-{edge}")) == edge
    assert gate.cited_pages(f"第2回・PDF p.1-{edge + 1}") == {(2, 1), (2, edge + 1)}


def test_several_citations():
    answer = "新しい重みを足します（第1回・PDF p.5）。元の重みは固定します（第2回・PDF p.52）。"
    assert gate.cited_pages(answer) == {(1, 5), (2, 52)}
    assert not gate.check_answer(answer, SEARCHED, [], 2, {(2, 52)})["cited_pages_retrieved"]
    assert gate.check_answer(answer, SEARCHED, [], 2, {(1, 5), (2, 52)})["cited_pages_retrieved"]


def test_same_page_number_of_another_lecture_does_not_count():
    checks = gate.check_answer("固定します（第3回・PDF p.52）", SEARCHED, [], 2, {(2, 52)})
    assert not checks["cited_pages_retrieved"]


def test_number_after_a_delimiter_without_p_is_not_a_page():
    assert gate.cited_pages("第2回・PDF p.52、3つの工程") == {(2, 52)}
    assert gate.cited_pages("第2回・PDF p.51, p.52、3つの工程") == {(2, 51), (2, 52)}


# ---------------------------------------------------------------- 8. 出典の無い回答
def test_answer_without_citation_is_not_counted_twice():
    checks = gate.check_answer("元の重みは固定します。", SEARCHED, [], 2, {(2, 52)})
    assert checks["cited_pages_retrieved"] and not checks["citation"]


# ---------------------------------------------------------------- 9. run_case を通した不合格
def test_case_fails_with_unsearched_page(monkeypatch):
    r = run_answer(monkeypatch, "元の重みは固定します（第2回・PDF p.99）")
    assert r["retrieved"] == [(2, 52)]
    assert not r["passed"]
    assert not r["checks"]["cited_pages_retrieved"]
    assert all(r["checks"][name] for name in OTHER_RULES)


# ---------------------------------------------------------------- 10. print_case の表示
def test_print_case_shows_unsearched_page(monkeypatch, capsys):
    gate.print_case(run_answer(monkeypatch, "元の重みは固定します（第2回・PDF p.99）"))
    printed = capsys.readouterr().out
    assert "出典のページ ✗" in printed
    assert "検索していないページ: 第2回 p.99" in printed


def test_print_case_lists_unsearched_pages_in_order(monkeypatch, capsys):
    gate.print_case(run_answer(monkeypatch, "差分を学習します（第3回・PDF p.12）。固定します（第2回・PDF p.99）。"))
    assert "検索していないページ: 第2回 p.99、第3回 p.12" in capsys.readouterr().out


def test_print_case_omits_the_line_without_unsearched_pages(monkeypatch, capsys):
    gate.print_case(run_answer(monkeypatch, "元の重みは固定します。"))  # 出典が無くて不合格。ただし検索していないページは無い
    printed = capsys.readouterr().out
    assert "出典 ✗" in printed and "検索していないページ" not in printed


def test_print_case_line_order(monkeypatch, capsys):
    """不合格の表示の順は、検索のエラー → 検索していないページ → 回答の冒頭。"""

    def broken(*args, **kwargs):
        raise FileNotFoundError("検索DBがありません。")

    monkeypatch.setattr("app.retrieval.search", broken)
    gate.print_case(gate.run_case(agent_module.agent, CASE, fake_model("固定します（第2回・PDF p.52）")))
    printed = capsys.readouterr().out
    positions = [printed.index(label) for label in ("検索のエラー", "検索していないページ: 第2回 p.52", "回答の冒頭")]
    assert positions == sorted(positions)


# ---------------------------------------------------------------- 11. 名前の対応
def test_check_names_match_the_checks():
    checks = gate.check_answer("固定します（第2回・PDF p.52）", SEARCHED, [], 2, {(2, 52)})
    assert set(gate.CHECK_NAMES) == set(checks)
    assert gate.CHECK_NAMES["cited_pages_retrieved"] == "出典のページ"
    assert list(gate.CHECK_NAMES)[-1] == "cited_pages_retrieved"  # 表示の順は CHECK_NAMES の順


# ---------------------------------------------------------------- 12. 集計
def test_summarize_has_cited_pages_retrieved_rate(monkeypatch):
    passed = run_answer(monkeypatch, "元の重みは固定します（第2回・PDF p.52）")
    failed = run_answer(monkeypatch, "元の重みは固定します（第2回・PDF p.99）")
    assert passed["passed"] and not failed["passed"]
    metrics = gate.summarize([[passed, failed]])
    assert metrics["cited_pages_retrieved_rate"] == 0.5
