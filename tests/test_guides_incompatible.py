"""An `incompatible` rule: one piece's clips rule out the other's."""

import copy

import pytest

from openforge.guides.resolve import resolve
from openforge.guides.validation import validate_guide_document

DL, OL, MAG = "connection|dragonlock", "connection|openlock", "connection|magnetic"

GUIDE = {
    "key": "pair",
    "title": "A floor and a wall",
    "steps": [
        {
            "key": "method",
            "prompt": "How?",
            "options": [
                {
                    "key": "one",
                    "title": "One",
                    "roles": {
                        "floor": None,
                        "floor-base": None,
                        "wall": None,
                        "wall-base": None,
                    },
                }
            ],
        }
    ],
    "roles": {
        "floor": {"title": "Floor", "query": {"require": ["shape|floor"]}},
        "wall": {"title": "Wall", "query": {"require": ["shape|wall"]}},
        "floor-base": {"title": "Floor base", "query": {"require": ["shape|base"]}},
        "wall-base": {"title": "Wall base", "query": {"require": ["shape|base"]}},
    },
    "refinements": [
        {
            "key": "wall-clips",
            "role": "wall",
            "prompt": "The wall",
            "from_combination": "connection",
        },
        {
            "key": "floor-clips",
            "role": "floor",
            "prompt": "The floor",
            "from_combination": "connection",
        },
    ],
    "incompatible": [
        {"between": [["floor-base", "floor"], ["wall-base", "wall"]], "tags": [DL, OL]}
    ],
}

BOTH = f"{DL},{OL}"
# OpenLOCK first, so a part that ignores the rule picks the refused piece.
CATALOG = [
    {"id": f"{shape}-{clips}", "tags": [f"shape|{shape}", *clips.split(",")]}
    for shape in ("floor", "wall")
    for clips in (OL, DL, MAG, BOTH)
] + [{"id": "base", "tags": ["shape|base"]}]


def _under(tag: str, parent: str) -> bool:
    return tag == parent or tag.startswith(f"{parent}|")


def find(predicate):
    spared = set(predicate.get("require", [])) | set(predicate.get("allow", []))
    return [
        piece
        for piece in CATALOG
        if all(r in piece["tags"] for r in predicate.get("require", []))
        and not any(
            _under(t, d) for t in piece["tags"] for d in predicate.get("deny", [])
        )
        and not any(
            t.startswith(f"{parent}|") and t not in spared
            for parent in predicate.get("deny_children", [])
            for t in piece["tags"]
        )
    ]


def combinations(predicate, namespace, exclude):
    found = {}
    for piece in find(predicate):
        tags = tuple(sorted(t for t in piece["tags"] if _under(t, namespace)))
        found[tags] = found.get(tags, 0) + 1
    return [{"tags": list(tags), "count": n} for tags, n in found.items()]


@pytest.fixture
def guide():
    return validate_guide_document(copy.deepcopy(GUIDE))


def _resolve(guide, **answers):
    return resolve(
        guide,
        {"method": "one", **answers},
        find,
        exists=find,
        facets=lambda predicate, namespace: [],
        combinations=combinations,
    )


def _choices(resolved, key):
    refinement = {r["key"]: r for r in resolved["refinements"]}[key]
    return sorted(c["tag"] for c in refinement["choices"])


def _refused(resolved, key):
    """Each unavailable answer, with the question blamed for it."""
    refinement = {r["key"]: r for r in resolved["refinements"]}[key]
    return {
        value: refinement["because"][value].get("question")
        for value in refinement["unavailable"]
    }


def _part(resolved, role):
    return {p["role"]: p for p in resolved["parts"]}[role]["blueprint"]["id"]


def test_dragonlock_on_the_floor_rules_out_openlock_on_the_wall(guide):
    """Still listed, so the page can say which answer rules it out."""
    resolved = _resolve(guide, **{"floor-clips": DL})

    assert _choices(resolved, "wall-clips") == [DL, BOTH, MAG, OL]
    assert _refused(resolved, "wall-clips") == {
        BOTH: "floor-clips",
        OL: "floor-clips",
    }
    assert _part(resolved, "wall") not in (f"wall-{OL}", f"wall-{BOTH}")


def test_openlock_on_the_wall_rules_out_dragonlock_on_the_floor(guide):
    resolved = _resolve(guide, **{"wall-clips": OL})

    assert _refused(resolved, "floor-clips") == {
        DL: "wall-clips",
        BOTH: "wall-clips",
    }
    assert _refused(resolved, "wall-clips") == {}


def test_a_recommendation_alone_rules_nothing_out(guide):
    """A default would follow the click, so only a sent answer refuses."""
    guide["refinements"][1]["default"] = DL

    resolved = _resolve(guide)

    assert _refused(resolved, "wall-clips") == {}


def test_a_piece_keeps_every_choice_when_the_other_says_nothing(guide):
    resolved = _resolve(guide, **{"wall-clips": MAG})

    assert _choices(resolved, "wall-clips") == [DL, BOTH, MAG, OL]
    assert _choices(resolved, "floor-clips") == [DL, BOTH, MAG, OL]


def test_a_recommendation_falls_through_to_one_the_other_piece_allows(guide):
    guide["refinements"][0]["default"] = [{"value": OL}, {"value": MAG}]

    resolved = _resolve(guide, **{"floor-clips": DL})

    wall_clips = {r["key"]: r for r in resolved["refinements"]}["wall-clips"]
    assert wall_clips["recommended"] == MAG
    assert _part(resolved, "wall") == f"wall-{MAG}"


def test_an_answer_that_reaches_both_pieces_is_their_own(guide):
    """One answer for both is not one piece's answer refusing the other's."""
    guide["refinements"] = [
        {
            "key": "clips",
            "role": "*",
            "prompt": "Clips?",
            "from_combination": "connection",
        }
    ]

    resolved = _resolve(guide, clips=BOTH)

    assert _part(resolved, "wall") == f"wall-{BOTH}"
    assert _part(resolved, "floor") == f"floor-{BOTH}"


def test_a_role_in_neither_group_is_untouched(guide):
    guide["incompatible"][0]["between"] = [["floor-base"], ["wall-base"]]

    resolved = _resolve(guide, **{"floor-clips": DL})

    assert _choices(resolved, "wall-clips") == [DL, BOTH, MAG, OL]


def test_a_rule_naming_an_unknown_role_is_refused(guide):
    guide["incompatible"][0]["between"][1] = ["wal"]

    with pytest.raises(ValueError, match="incompatible 0: unknown role 'wal'"):
        validate_guide_document(guide)


def test_a_rule_pairs_exactly_two_tags(guide):
    guide["incompatible"][0]["tags"].append(MAG)

    with pytest.raises(ValueError):
        validate_guide_document(guide)


def test_an_answer_the_other_piece_refuses_is_unavailable(guide):
    floor_clips = guide["refinements"][1]
    del floor_clips["from_combination"]
    floor_clips["from_namespace"] = "connection"
    floor_clips["choices"] = [{"tag": DL}, {"tag": OL}, {"tag": MAG}]
    validate_guide_document(guide)

    resolved = _resolve(guide, **{"wall-clips": OL})

    floor_clips = {r["key"]: r for r in resolved["refinements"]}["floor-clips"]
    assert floor_clips["unavailable"] == [DL]
    assert floor_clips["because"][DL]["part"] == "Floor"


def test_a_role_in_both_groups_is_refused(guide):
    guide["incompatible"][0]["between"][1].append("floor")

    with pytest.raises(ValueError, match="role 'floor' is in both groups"):
        validate_guide_document(guide)


def test_a_rule_cannot_pair_a_tag_with_itself(guide):
    guide["incompatible"][0]["tags"] = [DL, DL]

    with pytest.raises(ValueError):
        validate_guide_document(guide)


def test_an_answer_for_a_piece_outside_both_groups_is_ignored(guide):
    guide["incompatible"][0]["between"] = [["floor-base"], ["wall-base", "wall"]]

    resolved = _resolve(guide, **{"floor-clips": DL})

    assert _choices(resolved, "wall-clips") == [DL, BOTH, MAG, OL]


def test_a_ruled_out_answer_names_the_system_and_piece_it_conflicts_with(guide):
    guide["refinements"][1]["titles"] = {DL: "DragonLock"}

    resolved = _resolve(guide, **{"floor-clips": DL})

    refinement = {r["key"]: r for r in resolved["refinements"]}["wall-clips"]
    assert refinement["because"][OL]["conflict"] == {
        "with": "DragonLock",
        "part": "Floor",
    }


def test_a_sent_answer_ruled_out_is_not_recommended(guide):
    """A sent wall answer the floor rules out still shows, but the
    recommendation moves to one the floor allows."""
    guide["refinements"][0]["default"] = [{"value": OL}, {"value": MAG}]

    resolved = _resolve(guide, **{"floor-clips": DL, "wall-clips": OL})

    wall_clips = {r["key"]: r for r in resolved["refinements"]}["wall-clips"]
    assert wall_clips["selected"] == OL
    assert wall_clips["recommended"] == MAG
