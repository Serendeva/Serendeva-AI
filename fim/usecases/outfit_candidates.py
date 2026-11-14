"""Slot-aware outfit candidates: which pieces can be worn together, before any scoring.

An outfit is a TOP and a BOTTOM, or a DRESS, optionally with an OUTERWEAR, a FOOTWEAR and an ACCESSORY.
INNERWEAR is never part of a look, and ACTIVEWEAR is left out until the contract says whether a piece is a top
or a bottom. Three tops are therefore never an outfit.

Garments arrive best-ranked first (the platform orders them by recent wear and creation), and that order is
kept. The number of candidates is bounded on purpose: a 200-garment wardrobe must not become a product of
every top, bottom, jacket and shoe.
"""
from __future__ import annotations

from collections.abc import Iterator, Sequence
from itertools import islice

from fim.schemas.outfit import GarmentInfo

TOP = "TOP"
BOTTOM = "BOTTOM"
DRESS = "DRESS"
OUTERWEAR = "OUTERWEAR"
FOOTWEAR = "FOOTWEAR"
ACCESSORY = "ACCESSORY"
_OPTIONAL_SLOTS = (OUTERWEAR, FOOTWEAR, ACCESSORY)

# Only the leading garments of each slot take part; the rest of a large wardrobe is not considered this run.
MAX_PER_SLOT = 8
# Hard limit on what is handed to the scorer.
MAX_CANDIDATES = 150


def _by_slot(garments: Sequence[GarmentInfo]) -> dict[str, list[GarmentInfo]]:
    slots: dict[str, list[GarmentInfo]] = {TOP: [], BOTTOM: [], DRESS: [], **{s: [] for s in _OPTIONAL_SLOTS}}
    for garment in garments:
        slot = slots.get(garment.category)
        if slot is not None and len(slot) < MAX_PER_SLOT:
            slot.append(garment)
    return slots


def _bases(slots: dict[str, list[GarmentInfo]]) -> Iterator[list[GarmentInfo]]:
    """Top + bottom pairs, then single dresses.

    Pairs run along diagonals (top i with bottom i + d), so the first pairs use different tops and different
    bottoms instead of one top worn with every bottom.
    """
    tops, bottoms = slots[TOP], slots[BOTTOM]
    if tops and bottoms:
        for offset in range(len(bottoms)):
            for i, top in enumerate(tops):
                yield [top, bottoms[(i + offset) % len(bottoms)]]
    for dress in slots[DRESS]:
        yield [dress]


def build_candidates(garments: Sequence[GarmentInfo]) -> list[list[GarmentInfo]]:
    """Wearable combinations of `garments`, at most `MAX_CANDIDATES`, in a deterministic order.

    First every base on its own, then each base again with one piece of each optional slot that exists
    (rotated across the bases so they are not all the same jacket). Same input, same output, so a re-run of a
    job gives the same result.
    """
    slots = _by_slot(garments)
    bases = list(islice(_bases(slots), MAX_CANDIDATES))

    layered: list[list[GarmentInfo]] = []
    for index, base in enumerate(bases):
        extras = [slots[s][index % len(slots[s])] for s in _OPTIONAL_SLOTS if slots[s]]
        if extras:
            layered.append([*base, *extras])

    return list(islice([*bases, *layered], MAX_CANDIDATES))
