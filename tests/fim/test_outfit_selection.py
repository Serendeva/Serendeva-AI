from __future__ import annotations

from fim.usecases.outfit_selection import ScoredCandidate, select_varied


def candidate(ids: str, score: float) -> ScoredCandidate:
    return ScoredCandidate(item_ids=tuple(ids.split()), score=score)


def test_the_best_score_is_picked_first() -> None:
    picked = select_varied([candidate("a b", 0.5), candidate("c d", 0.9)], 2)
    assert [p.item_ids for p in picked] == [("c", "d"), ("a", "b")]


def test_a_near_copy_loses_to_a_slightly_worse_different_look() -> None:
    best, near_copy, different = candidate("t1 b1 j1", 0.9), candidate("t1 b1 j2", 0.88), candidate("t2 b2", 0.8)
    picked = select_varied([best, near_copy, different], 2)
    assert picked == [best, different]


def test_limit_caps_the_result_and_empty_input_is_empty() -> None:
    assert len(select_varied([candidate("a b", 0.5), candidate("c d", 0.4)], 1)) == 1
    assert select_varied([], 5) == []


def test_equal_scores_keep_candidate_order() -> None:
    first, second = candidate("a b", 0.5), candidate("c d", 0.5)
    assert select_varied([first, second], 2) == [first, second]
