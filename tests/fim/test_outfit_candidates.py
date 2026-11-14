from __future__ import annotations

from fim.usecases.outfit_candidates import MAX_CANDIDATES, MAX_PER_SLOT, build_candidates
from tests.fim.factories import garment, many


def ids(candidates):  # noqa: ANN001, ANN201
    return [[g.id for g in c] for c in candidates]


def categories(candidate):  # noqa: ANN001, ANN201
    return sorted(g.category for g in candidate)


def test_three_tops_are_not_an_outfit() -> None:
    assert build_candidates(many("t", "TOP", 3)) == []


def test_a_top_needs_a_bottom_and_a_bottom_needs_a_top() -> None:
    assert build_candidates(many("t", "TOP", 2)) == []
    assert build_candidates(many("b", "BOTTOM", 2)) == []
    assert ids(build_candidates([garment("t", "TOP"), garment("b", "BOTTOM")])) == [["t", "b"]]


def test_a_dress_is_an_outfit_on_its_own() -> None:
    assert ids(build_candidates([garment("d", "DRESS")])) == [["d"]]


def test_a_dress_does_not_need_a_bottom_and_is_never_paired_with_one() -> None:
    candidates = build_candidates([garment("d", "DRESS"), garment("t", "TOP"), garment("b", "BOTTOM")])
    for candidate in candidates:
        assert not ({"DRESS"} <= set(categories(candidate)) and {"TOP", "BOTTOM"} & set(categories(candidate)))
    assert ["d"] in ids(candidates) and ["t", "b"] in ids(candidates)


def test_innerwear_and_activewear_never_appear() -> None:
    candidates = build_candidates(
        [garment("t", "TOP"), garment("b", "BOTTOM"), garment("i", "INNERWEAR"), garment("a", "ACTIVEWEAR")]
    )
    assert {g.id for c in candidates for g in c} == {"t", "b"}


def test_optional_pieces_are_added_once_per_slot_to_a_layered_variant() -> None:
    candidates = build_candidates(
        [
            garment("t", "TOP"),
            garment("b", "BOTTOM"),
            garment("o", "OUTERWEAR"),
            garment("f", "FOOTWEAR"),
            garment("a", "ACCESSORY"),
        ]
    )
    assert ids(candidates) == [["t", "b"], ["t", "b", "o", "f", "a"]]


def test_the_first_candidates_use_different_tops_and_bottoms() -> None:
    candidates = build_candidates(many("t", "TOP", 4) + many("b", "BOTTOM", 4))
    first_four = candidates[:4]
    assert len({c[0].id for c in first_four}) == 4
    assert len({c[1].id for c in first_four}) == 4


def test_every_top_and_bottom_pair_is_reachable_within_the_caps() -> None:
    candidates = build_candidates(many("t", "TOP", 3) + many("b", "BOTTOM", 2))
    pairs = {tuple(g.id for g in c) for c in candidates if len(c) == 2}
    assert pairs == {(f"t{i}", f"b{j}") for i in range(3) for j in range(2)}


def test_a_large_wardrobe_stays_within_the_caps() -> None:
    wardrobe = (
        many("t", "TOP", 60)
        + many("b", "BOTTOM", 60)
        + many("d", "DRESS", 20)
        + many("o", "OUTERWEAR", 30)
        + many("f", "FOOTWEAR", 30)
        + many("a", "ACCESSORY", 30)
    )
    candidates = build_candidates(wardrobe)
    assert 0 < len(candidates) <= MAX_CANDIDATES
    used = {g.id for c in candidates for g in c}
    for prefix in "tbdofa":
        assert len({i for i in used if i.startswith(prefix)}) <= MAX_PER_SLOT


def test_the_same_wardrobe_gives_the_same_candidates() -> None:
    wardrobe = many("t", "TOP", 5) + many("b", "BOTTOM", 5) + many("o", "OUTERWEAR", 3)
    assert ids(build_candidates(wardrobe)) == ids(build_candidates(list(wardrobe)))


def test_input_order_decides_which_garments_take_part() -> None:
    wardrobe = many("t", "TOP", MAX_PER_SLOT + 5) + [garment("b", "BOTTOM")]
    used = {g.id for c in build_candidates(wardrobe) for g in c}
    assert f"t{MAX_PER_SLOT - 1}" in used and f"t{MAX_PER_SLOT}" not in used
