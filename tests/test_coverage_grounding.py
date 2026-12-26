"""Generic out-of-corpus grounding for coverage/abstention decisions.

The pre-0.8 coverage logic special-cased two exact queries. These tests pin
the replacement: signals derived only from the corpus vocabulary and
zh_dict phrase recognition, so any query with the same shape is refused.
"""

from __future__ import annotations

from ue_knowledge.query import _PROJECT_PRIVATE_RE, coverage_for_hits
from ue_knowledge.retrieval import ground_query_terms


VOCAB = frozenset(
    {
        "tmap", "find", "return", "pointer", "container", "modify", "save",
        "actor", "component", "lifecycle", "register", "gas", "cooldown",
        "gameplay", "ability", "engine", "source", "pattern", "generic",
        "test", "assert", "automation", "pie", "level", "sequence",
    }
)


def _ground(query: str):
    return ground_query_terms(query, VOCAB)


def test_ascii_terms_checked_against_corpus_vocabulary():
    grounding = _ground("TMap Find 返回的指针在修改容器后还能保存吗")
    assert grounding["ascii_terms"] == 2  # tmap, find — the rest is CJK
    assert grounding["ascii_oov_terms"] == []
    assert grounding["ascii_oov_ratio"] == 0.0
    assert "指针" in grounding["zh_matches"]


def test_unknown_identifier_ratio_drives_out_of_corpus():
    grounding = _ground("示例项目 H1 Bead 首次游玩可发现性")
    assert grounding["ascii_oov_terms"] == ["h1", "bead"]
    assert grounding["ascii_oov_ratio"] == 1.0


def test_plural_fallback_recognises_terms():
    grounding = _ground("actors and components lifecycle")
    # "and" is a stopword; actors -> actor, components -> component
    assert grounding["ascii_oov_terms"] == []


def test_acronym_compound_splits_but_plain_words_do_not():
    vocab = frozenset({"pcg", "graph", "per", "force"})
    compound = ground_query_terms("PCGGraph 规则", vocab)
    assert compound["ascii_oov_terms"] == []
    plain = ground_query_terms("Perforce 服务器", vocab)
    assert plain["ascii_oov_terms"] == ["perforce"]


def test_pure_cjk_without_dict_phrase_is_unrecognized():
    grounding = _ground("白盒关卡首次游玩引导可发现性如何自动验证")
    assert grounding["ascii_terms"] == 0
    assert grounding["cjk_chars"] >= 8
    assert grounding["zh_matches"] == []


def test_pure_cjk_with_dict_phrases_is_recognized():
    grounding = _ground("指针 回收")
    assert grounding["zh_matches"]


def test_pure_cjk_with_glossary_alias_is_recognized():
    grounding = _ground("蓝图碰撞检测为什么没有触发重叠事件")
    assert "碰撞检测" in grounding["zh_matches"]
    assert "重叠事件" in grounding["zh_matches"]
    coverage = coverage_for_hits(
        [{"raw_score": 0.0315, "lexical_match": True, "lexical_overlap": 6, "query_term_count": 10}],
        query_text="蓝图碰撞检测为什么没有触发重叠事件",
        scope="public",
        grounding=grounding,
    )
    assert coverage["status"] == "supported"
    assert coverage["reason"] == "lexically_grounded"


def test_single_char_cjk_phrases_do_not_count():
    # zh_dict contains single-character phrases; they must not mark a run
    # of unrelated content as recognized.
    grounding = _ground("白盒关卡首次游玩引导可发现性如何自动验证")
    assert all(len(match) >= 2 for match in grounding["zh_matches"])


def test_project_private_pattern_is_purely_lexical():
    assert _PROJECT_PRIVATE_RE.search("我的关卡为什么打不开")
    assert _PROJECT_PRIVATE_RE.search("本项目白盒阶段怎么清理")
    assert _PROJECT_PRIVATE_RE.search("my project fails to package")
    assert _PROJECT_PRIVATE_RE.search("Our Save file broke")
    # General phrasing stays allowed: a public corpus can still answer the
    # generic part of "my character" questions.
    assert not _PROJECT_PRIVATE_RE.search("我的角色移动为什么很慢")
    assert not _PROJECT_PRIVATE_RE.search("my character cannot move")


def test_grounding_surfaces_in_coverage_payload():
    coverage = coverage_for_hits(
        [{"raw_score": 0.032, "lexical_match": True, "lexical_overlap": 2, "query_term_count": 2}],
        query_text="示例项目 H1 Bead 首次游玩可发现性",
        scope="public",
        grounding=_ground("示例项目 H1 Bead 首次游玩可发现性"),
    )
    assert coverage["status"] == "none"
    assert coverage["reason"] == "out_of_corpus_terms"
    assert coverage["grounding"]["ascii_oov_terms"] == ["h1", "bead"]
