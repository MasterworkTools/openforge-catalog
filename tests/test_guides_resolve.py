import copy
import inspect

import pytest

from openforge.db.sql.tags import tag_search_blueprints
from openforge.guides.resolve import (
    GuideSelectionError,
    _closest_offered,
    _compose,
    _fallbacks,
    _is_fitting,
    _recommend,
    _unofferable,
    resolve,
    to_tag_query,
)

GUIDE = {
    "key": "wall",
    "title": "How do I make a wall?",
    "steps": [
        {
            "key": "method",
            "prompt": "How do you want to build it?",
            "options": [
                {
                    "key": "s2w-modular",
                    "title": "Modular (s2w)",
                    "roles": {
                        "floor": {"require": ["build|s2w"]},
                        "base": {"deny": ["build|s2w"]},
                        "wall": {"require": ["build|s2w"]},
                    },
                },
                {
                    "key": "separate-wall",
                    "title": "Separate wall",
                    "roles": {"floor": None, "wall": None},
                    "tags": {"require": ["build|separate wall"]},
                },
            ],
        },
        {
            "key": "size",
            "prompt": "How wide?",
            "when": {"selected": {"method": ["s2w-modular", "separate-wall"]}},
            "options": [
                {
                    "key": "two",
                    "title": "2 inch",
                    "tags": {"require": ["size|width|2"]},
                }
            ],
        },
    ],
    "roles": {
        "wall": {
            "title": "Wall",
            "query": {"require": ["shape|wall"], "deny": ["shape|base"]},
            "prefer": ["connection|openforge", "texture|dungeon_stone"],
        },
        "floor": {"title": "Floor", "query": {"require": ["shape|floor"]}},
        "base": {
            "title": "Base",
            "query": {"require": ["shape|base"]},
            "under": "floor",
        },
    },
    "refinements": [
        {
            "key": "texture",
            "role": "*",
            "prompt": "Texture",
            "from_namespace": "texture",
        },
        {
            "key": "side-locks",
            "role": "wall",
            "prompt": "Locks on the wall ends?",
            "when": {"selected": {"method": ["separate-wall"]}},
            "on_tags": {"require": ["connection|side|openlock"]},
            "off_tags": {"deny": ["connection|side|openlock"]},
        },
    ],
}

CATALOG = [
    {
        "id": "1",
        "blueprint_name": "a s2w wall plain",
        "tags": ["build|s2w", "shape|wall", "texture|cave"],
    },
    {
        "id": "2",
        "blueprint_name": "z s2w wall openforge",
        "tags": [
            "build|s2w",
            "shape|wall",
            "connection|openforge",
            "texture|cave",
        ],
    },
    {
        "id": "3",
        "blueprint_name": "a s2w floor",
        "tags": ["build|s2w", "shape|floor", "texture|cave"],
    },
    {
        "id": "4",
        "blueprint_name": "base square",
        "tags": ["shape|base", "texture|cave"],
    },
    {
        "id": "5",
        "blueprint_name": "m separate wall openlock",
        "tags": [
            "build|separate wall",
            "shape|wall",
            "connection|openforge",
            "connection|side|openlock",
            "texture|dungeon_stone",
        ],
    },
    {
        "id": "6",
        "blueprint_name": "n separate wall plain",
        "tags": [
            "build|separate wall",
            "shape|wall",
            "connection|openforge",
            "texture|dungeon_stone",
        ],
    },
    {
        "id": "9",
        "blueprint_name": "l separate wall openforge only",
        "tags": [
            "build|separate wall",
            "shape|wall",
            "connection|openforge",
            "texture|cave",
        ],
    },
    {
        "id": "8",
        "blueprint_name": "z corner wall",
        "tags": [
            "build|separate wall",
            "shape|wall|corner",
            "connection|openforge",
            "texture|dungeon_stone",
        ],
    },
    {
        "id": "7",
        "blueprint_name": "separate floor",
        "tags": ["build|separate wall", "shape|floor", "texture|cave"],
    },
]


def find_candidates(predicate):
    """Stand-in for tag_search_blueprints, same predicate semantics."""

    def matches(blueprint):
        tags = blueprint["tags"]
        if any(tag not in tags for tag in predicate.get("require", [])):
            return False
        if any(tag in tags for tag in predicate.get("deny", [])):
            return False
        return all(
            any(t == tag or t.startswith(f"{tag}|") for t in tags)
            for tag in predicate.get("accept", [])
        )

    found = [b for b in CATALOG if matches(b)]
    found.sort(key=lambda b: b["blueprint_name"])
    return found


def find_exists(predicate):
    """Stand-in for tag_search_blueprint_exists.

    The real one is an unordered `SELECT EXISTS`; here the distinction
    that matters is only that it answers yes/no over the same
    predicate `find_candidates` uses.
    """
    return bool(find_candidates(predicate))


def find_facets(predicate, namespace):
    """Stand-in for tag_search_namespace_facets.

    The immediate children of `namespace` that the matching pieces
    carry, with how many carry each — which is what a derived question
    offers as its answers.
    """
    depth = len(namespace.split("|"))
    counts: dict[str, int] = {}
    for blueprint in find_candidates(predicate):
        for tag in blueprint["tags"]:
            parts = tag.split("|")
            if len(parts) <= depth or parts[:depth] != namespace.split("|"):
                continue
            child = "|".join(parts[: depth + 1])
            counts[child] = counts.get(child, 0) + 1
    return [{"tag": tag, "count": n} for tag, n in sorted(counts.items())]


@pytest.fixture
def guide():
    return copy.deepcopy(GUIDE)


def parts_by_role(resolved):
    return {part["role"]: part for part in resolved["parts"]}


def test_nothing_selected_resolves_no_parts(guide):
    resolved = resolve(guide, {}, find_candidates)

    assert resolved["parts"] == []
    assert [s["key"] for s in resolved["steps"]] == ["method"]


def test_one_answer_recommends_a_part_for_every_role(guide):
    resolved = resolve(guide, {"method": "s2w-modular"}, find_candidates)

    parts = parts_by_role(resolved)
    assert list(parts) == ["floor", "base", "wall"]
    assert parts["floor"]["blueprint"]["id"] == "3"
    assert parts["base"]["blueprint"]["id"] == "4"
    assert parts["wall"]["blueprint"]["id"] == "2"


def test_the_option_decides_which_roles_exist(guide):
    resolved = resolve(guide, {"method": "separate-wall"}, find_candidates)

    assert list(parts_by_role(resolved)) == ["floor", "wall"]


def test_a_role_carries_what_it_sits_under(guide):
    resolved = resolve(guide, {"method": "s2w-modular"}, find_candidates)

    assert parts_by_role(resolved)["base"]["under"] == "floor"


def test_the_composed_query_is_the_union_of_method_role_and_refinement(guide):
    resolved = resolve(
        guide,
        {"method": "separate-wall", "texture": "texture|dungeon_stone"},
        find_candidates,
    )

    query = parts_by_role(resolved)["wall"]["query"]
    assert query["require"] == [
        "shape|wall",
        "build|separate wall",
        "texture|dungeon_stone",
    ]
    assert query["deny"] == ["shape|base"]


def test_a_wildcard_refinement_reaches_every_role(guide):
    resolved = resolve(
        guide,
        {"method": "s2w-modular", "texture": "texture|cave"},
        find_candidates,
    )

    for part in resolved["parts"]:
        assert "texture|cave" in part["query"]["require"]


def test_prefer_beats_the_name_order(guide):
    """The preferred part wins even though it sorts last.

    Both s2w walls match the query and 'a s2w wall plain' sorts first,
    so a resolver that ignored `prefer` would return it. Ranking is the
    whole reason a shared URL means anything, so this has to be the
    thing under test rather than an accident of the fixture order.
    """
    resolved = resolve(guide, {"method": "s2w-modular"}, find_candidates)

    assert parts_by_role(resolved)["wall"]["blueprint"]["id"] == "2"


def test_prefer_drops_the_least_wanted_tag_until_something_matches(guide):
    # No s2w wall carries texture|dungeon_stone, the second preferred
    # tag, so requiring both matches nothing and the second is dropped.
    # Requiring only connection|openforge then finds one.
    resolved = resolve(guide, {"method": "s2w-modular"}, find_candidates)
    assert parts_by_role(resolved)["wall"]["blueprint"]["id"] == "2"

    # The whole list is required before any of it is dropped. Candidate
    # 9 carries the first preferred tag and not the second and sorts
    # before 5, so requiring only the first would pick it. 5 and 6 then
    # tie on both preferred tags and the name decides — a guarantee the
    # engine cannot make, so it is tested where it lives, against the
    # ORDER BY in tests/test_tags_sql.py.
    resolved = resolve(guide, {"method": "separate-wall"}, find_candidates)
    assert parts_by_role(resolved)["wall"]["blueprint"]["id"] == "5"


def test_a_prefer_list_that_matches_nothing_still_recommends(guide):
    """Dropping runs all the way to the bare query, not to silence."""
    guide["roles"]["wall"]["prefer"] = ["texture|nonesuch"]

    resolved = resolve(guide, {"method": "s2w-modular"}, find_candidates)

    assert parts_by_role(resolved)["wall"]["blueprint"]["id"] == "1"


def test_a_role_that_matches_nothing_says_so(guide):
    guide["roles"]["base"]["query"] = {"require": ["shape|plinth"]}

    resolved = resolve(guide, {"method": "s2w-modular"}, find_candidates)

    assert parts_by_role(resolved)["base"]["blueprint"] is None


def test_a_step_is_unavailable_until_the_step_it_waits_on_is_answered(guide):
    assert [s["key"] for s in resolve(guide, {}, find_candidates)["steps"]] == [
        "method"
    ]

    resolved = resolve(guide, {"method": "s2w-modular"}, find_candidates)
    assert [s["key"] for s in resolved["steps"]] == ["method", "size"]


def test_a_later_answer_narrows_the_roles_it_names(guide):
    resolved = resolve(guide, {"method": "s2w-modular", "size": "two"}, find_candidates)

    assert "size|width|2" in parts_by_role(resolved)["wall"]["query"]["require"]


def test_a_refinement_appears_only_when_its_when_holds(guide):
    resolved = resolve(guide, {"method": "s2w-modular", "size": "two"}, find_candidates)
    assert [r["key"] for r in resolved["refinements"]] == ["texture"]

    # `side-locks` is reachable on this branch, but it is the second
    # question and the first is unanswered — one at a time applies to
    # refinements as much as to steps, so answering the texture is what
    # puts it on the screen.
    resolved = resolve(
        guide, {"method": "separate-wall", "size": "two"}, find_candidates
    )
    assert [r["key"] for r in resolved["refinements"]] == ["texture"]

    answered = resolve(
        guide,
        {"method": "separate-wall", "size": "two", "texture": "texture|cave"},
        find_candidates,
    )
    assert [r["key"] for r in answered["refinements"]] == ["texture", "side-locks"]


def test_a_toggle_applies_on_tags_or_off_tags(guide):
    on = resolve(
        guide,
        {"method": "separate-wall", "side-locks": "on"},
        find_candidates,
    )
    assert parts_by_role(on)["wall"]["blueprint"]["id"] == "5"

    off = resolve(
        guide,
        {"method": "separate-wall", "side-locks": "off"},
        find_candidates,
    )
    assert parts_by_role(off)["wall"]["blueprint"]["id"] == "6"


def test_an_unreachable_refinement_is_ignored_not_an_error(guide):
    resolved = resolve(
        guide,
        {"method": "s2w-modular", "size": "two", "side-locks": "on"},
        find_candidates,
    )

    assert [r["key"] for r in resolved["refinements"]] == ["texture"]
    assert "connection|side|openlock" not in parts_by_role(resolved)["wall"][
        "query"
    ].get("require", [])


def test_a_selection_the_guide_has_no_key_for_is_a_bad_request(guide):
    with pytest.raises(GuideSelectionError, match="colour"):
        resolve(guide, {"method": "s2w-modular", "colour": "red"}, find_candidates)


def test_an_option_the_step_does_not_offer_is_a_bad_request(guide):
    with pytest.raises(GuideSelectionError, match="wall-on-tile"):
        resolve(guide, {"method": "wall-on-tile"}, find_candidates)


def test_a_toggle_takes_on_or_off(guide):
    with pytest.raises(GuideSelectionError, match="'on' or 'off'"):
        resolve(
            guide,
            {"method": "separate-wall", "side-locks": "yes"},
            find_candidates,
        )


def test_a_namespace_refinement_takes_a_tag_from_its_namespace(guide):
    with pytest.raises(GuideSelectionError, match="texture"):
        resolve(
            guide,
            {"method": "s2w-modular", "texture": "shape|wall"},
            find_candidates,
        )


def test_the_same_selections_always_resolve_the_same_way(guide):
    selections = {"method": "separate-wall", "texture": "texture|dungeon_stone"}

    first = resolve(guide, selections, find_candidates)
    second = resolve(copy.deepcopy(GUIDE), dict(selections), find_candidates)

    assert first == second


def test_a_chain_of_whens_composes(guide):
    """Answering the first question again drops everything below it.

    The engine tests each `when` against the answers to steps that are
    themselves reachable. Without that, a stale answer from a shared
    URL keeps a grandchild step alive after its parent has fallen away,
    and its tags go on narrowing the recommendation off a branch nobody
    is on any more.
    """
    guide["steps"] = [
        {
            "key": "a",
            "prompt": "a?",
            "options": [
                {"key": "a1", "title": "A1", "roles": {"wall": None}},
                {"key": "a2", "title": "A2", "roles": {"wall": None}},
            ],
        },
        {
            "key": "b",
            "prompt": "b?",
            "when": {"selected": {"a": ["a1"]}},
            "options": [{"key": "b1", "title": "B1", "roles": {"wall": None}}],
        },
        {
            "key": "c",
            "prompt": "c?",
            "when": {"selected": {"b": ["b1"]}},
            "options": [
                {
                    "key": "c1",
                    "title": "C1",
                    "roles": {"wall": {"require": ["texture|cave"]}},
                }
            ],
        },
    ]
    guide["refinements"] = [
        {
            "key": "side-locks",
            "role": "wall",
            "prompt": "Locks?",
            "when": {"selected": {"b": ["b1"]}},
            "on_tags": {"require": ["connection|side|openlock"]},
        }
    ]
    stale = {"a": "a2", "b": "b1", "c": "c1", "side-locks": "on"}

    resolved = resolve(guide, stale, find_candidates)

    assert [step["key"] for step in resolved["steps"]] == ["a"]
    assert resolved["refinements"] == []
    assert parts_by_role(resolved)["wall"]["query"] == {
        "require": ["shape|wall"],
        "deny": ["shape|base"],
    }


def test_the_answers_come_back_with_the_questions(guide):
    """The page renders from this, and the URL is restored through it."""
    resolved = resolve(
        guide,
        {"method": "s2w-modular", "texture": "texture|cave"},
        find_candidates,
    )

    steps = {step["key"]: step for step in resolved["steps"]}
    assert steps["method"]["selected"] == "s2w-modular"
    assert steps["size"]["selected"] is None
    # No refinements while `size` is outstanding — one question at a
    # time — but the answer to one is still held and still applied, so
    # it comes back the moment the questions are done.
    assert resolved["refinements"] == []

    answered = resolve(
        guide,
        {"method": "s2w-modular", "size": "two", "texture": "texture|cave"},
        find_candidates,
    )
    refinements = {r["key"]: r for r in answered["refinements"]}
    assert refinements["texture"]["selected"] == "texture|cave"


def test_every_part_carries_the_role_title(guide):
    resolved = resolve(guide, {"method": "s2w-modular"}, find_candidates)

    assert parts_by_role(resolved)["wall"]["title"] == "Wall"
    assert parts_by_role(resolved)["base"]["title"] == "Base"


def test_a_tag_asked_for_twice_appears_once(guide):
    """The role and the option can want the same tag."""
    guide["steps"][0]["options"][0]["roles"]["wall"] = {
        "require": ["shape|wall", "build|s2w"]
    }

    resolved = resolve(guide, {"method": "s2w-modular"}, find_candidates)

    assert parts_by_role(resolved)["wall"]["query"]["require"] == [
        "shape|wall",
        "build|s2w",
    ]


def test_a_role_two_options_both_name_is_resolved_once(guide):
    guide["steps"][1]["options"][0]["roles"] = {"wall": None}

    resolved = resolve(guide, {"method": "s2w-modular", "size": "two"}, find_candidates)

    assert [part["role"] for part in resolved["parts"]].count("wall") == 1


def test_accept_matches_a_tag_or_anything_below_it(guide):
    """`accept` is the predicate that reaches into a subtree.

    The corner wall carries `shape|wall|corner` and not `shape|wall`,
    so only an `accept` can see it. Nothing else in the role narrows
    the query, so if `accept` were dropped from the composition the
    role would match every separate wall and pick another part.
    """
    guide["roles"]["wall"]["query"] = {
        "accept": ["shape|wall"],
        "deny": ["shape|wall"],
    }
    guide["roles"]["wall"]["prefer"] = []
    # The floor role accepts a tag its candidates carry exactly, so
    # both halves of `accept` — the exact match and the subtree — are
    # exercised rather than only whichever one the wall needs.
    guide["roles"]["floor"]["query"] = {"accept": ["shape|floor"]}

    resolved = resolve(guide, {"method": "separate-wall"}, find_candidates)

    assert parts_by_role(resolved)["floor"]["blueprint"]["id"] == "7"
    wall = parts_by_role(resolved)["wall"]
    assert wall["query"]["accept"] == ["shape|wall"]
    # Only the corner wall survives: `deny` removes everything carrying
    # `shape|wall` exactly, and `accept` still reaches the one that
    # carries `shape|wall|corner` beneath it. That difference between
    # the two predicates is the whole point, and an exact-tag accept
    # would not have exercised it.
    assert wall["blueprint"]["id"] == "8"


def test_a_selection_that_is_not_a_string_is_a_bad_request(guide):
    """A repeated query parameter arrives as a list.

    Both halves matter: the refinement path and the step path each do
    a lookup that raises TypeError on an unhashable value, which would
    be a 500 where the honest answer is 400.
    """
    with pytest.raises(GuideSelectionError, match="takes a string"):
        resolve(
            guide,
            {"method": "s2w-modular", "texture": ["texture|cave"]},
            find_candidates,
        )

    with pytest.raises(GuideSelectionError, match="takes a string"):
        resolve(guide, {"method": ["s2w-modular"]}, find_candidates)


def test_the_catalog_gets_predicates_in_the_shape_it_understands():
    """Bare strings are silently ignored by the tag search.

    `tag_search_blueprints` looks for `{"tag": ...}` dicts and skips
    anything else, so handing it a guide predicate unconverted drops
    every term: a lost `require` matches everything, a lost `deny`
    matches nothing. This is the one conversion point.
    """
    assert to_tag_query(
        {
            "require": ["shape|wall"],
            "deny": ["shape|base"],
            "deny_children": ["component|wall"],
            "allow": ["component|wall|arch"],
        }
    ) == {
        "accept": [],
        "require": [{"tag": "shape|wall"}],
        "deny": [{"tag": "shape|base"}],
        "deny_children": [{"tag": "component|wall"}],
        "allow": [{"tag": "component|wall|arch"}],
    }

    # All three keys are always present, because the search takes them
    # as required positional arguments and a predicate need not use
    # every one.
    # Every argument the search has no default for, other than the
    # cursor, has to come from here — that is the property that makes
    # the result splattable, and it would not survive `accept` being
    # given a default.
    required = {
        name
        for name, p in inspect.signature(tag_search_blueprints).parameters.items()
        if p.default is inspect.Parameter.empty and name != "curs"
    }
    assert required == {"accept", "require", "deny"}
    assert required <= set(to_tag_query({}))


MATCHING_GUIDE = {
    "key": "matching",
    "title": "A guide whose bases match what they carry",
    "steps": [
        {
            "key": "method",
            "prompt": "How?",
            "options": [
                {
                    "key": "separate",
                    "title": "Separate",
                    # Bases named before the parts they sit under, so
                    # that resolving in the order they are mentioned
                    # would ask a base for a size nobody has chosen
                    # yet. The dependency has to drive the order.
                    "roles": {
                        "floor-base": None,
                        "floor": {"require": ["shape|floor"]},
                        "wall-base": None,
                        "wall": {"require": ["shape|wall"]},
                    },
                },
                {
                    # A base with nothing above it in this branch. Not
                    # a mistake: an option chooses which parts a build
                    # has, and "just the bases" is a build the engine
                    # has to answer rather than refuse.
                    "key": "bases-only",
                    "title": "Bases only",
                    "roles": {"wall-base": None},
                },
            ],
        }
    ],
    "roles": {
        # Declared base-first on purpose: a base has to resolve after
        # the part it copies from, whatever order the document lists
        # them in.
        "floor-base": {
            "title": "Base for the floor",
            "query": {"require": ["shape|base"]},
            "under": "floor",
            "match": ["size|width", "size|depth"],
        },
        "wall-base": {
            "title": "Base for the wall",
            "query": {"require": ["shape|base"]},
            "under": "wall",
            "match": ["size|width"],
        },
        "floor": {"title": "Floor", "query": {"require": ["shape|floor"]}},
        "wall": {"title": "Wall", "query": {"require": ["shape|wall"]}},
    },
}

MATCHING_CATALOG = [
    {
        "id": "f1",
        "blueprint_name": "a floor",
        "tags": ["shape|floor", "size|width|2", "size|depth|2"],
    },
    {
        "id": "w1",
        "blueprint_name": "a wall",
        "tags": ["shape|wall", "size|width|2"],
    },
    {
        "id": "b1",
        "blueprint_name": "a 2x2 base",
        "tags": ["shape|base", "size|width|2", "size|depth|2"],
    },
    {
        "id": "b2",
        "blueprint_name": "b 1x1 base",
        "tags": ["shape|base", "size|width|1", "size|depth|1"],
    },
]


def matching_finder(catalog):
    def find_candidates(predicate):
        def matches(blueprint):
            tags = blueprint["tags"]
            if any(tag not in tags for tag in predicate.get("require", [])):
                return False
            return all(tag not in tags for tag in predicate.get("deny", []))

        found = [b for b in catalog if matches(b)]
        found.sort(key=lambda b: b["blueprint_name"])
        return found

    return find_candidates


def test_a_base_takes_the_size_of_the_part_it_sits_under():
    """A base has to fit the footprint of the piece standing on it.

    The size is not knowable when the guide is written — it depends on
    what the floor turned out to be — so the role copies it from the
    resolved part rather than naming it.
    """
    resolved = resolve(
        MATCHING_GUIDE, {"method": "separate"}, matching_finder(MATCHING_CATALOG)
    )
    parts = {p["role"]: p for p in resolved["parts"]}

    # "b 1x1 base" sorts first, so without matching it would win.
    assert parts["floor-base"]["blueprint"]["blueprint_name"] == "a 2x2 base"
    assert "size|width|2" in parts["floor-base"]["query"]["require"]
    assert "size|depth|2" in parts["floor-base"]["query"]["require"]


def test_a_wall_base_matches_the_width_and_asks_for_no_depth():
    """A wall is a line along an edge: it has a width and no depth.

    Matching `size|depth` against it must add nothing rather than
    requiring a depth no wall carries, which would match no base.
    """
    resolved = resolve(
        MATCHING_GUIDE, {"method": "separate"}, matching_finder(MATCHING_CATALOG)
    )
    parts = {p["role"]: p for p in resolved["parts"]}

    required = parts["wall-base"]["query"]["require"]
    assert "size|width|2" in required
    assert not [tag for tag in required if tag.startswith("size|depth")]
    assert parts["wall-base"]["blueprint"]["blueprint_name"] == "a 2x2 base"


def test_a_base_for_a_part_that_resolved_to_nothing_resolves_to_nothing():
    """Otherwise the size it falls back on is arbitrary.

    A 1x1 base sitting under an absent 3x1 floor reads as an answer
    rather than as the gap it is, and it is the wrong base for the
    floor the person actually asked for.
    """
    without_floor = [b for b in MATCHING_CATALOG if b["id"] != "f1"]

    resolved = resolve(
        MATCHING_GUIDE, {"method": "separate"}, matching_finder(without_floor)
    )
    parts = {p["role"]: p for p in resolved["parts"]}

    assert parts["floor"]["blueprint"] is None
    assert parts["floor-base"]["blueprint"] is None
    # The wall is unaffected: only the base that matches against the
    # missing part goes with it.
    assert parts["wall"]["blueprint"]["blueprint_name"] == "a wall"
    assert parts["wall-base"]["blueprint"] is not None


def test_parts_are_listed_in_the_order_the_options_asked_for_them():
    """Resolution order is a dependency, not a reading order.

    This option names the bases first, so they have to resolve last
    and still be reported first. Getting this wrong is invisible in a
    document that happens to name parts before their bases, which is
    why this one deliberately does not.
    """
    resolved = resolve(
        MATCHING_GUIDE, {"method": "separate"}, matching_finder(MATCHING_CATALOG)
    )

    assert [p["role"] for p in resolved["parts"]] == [
        "floor-base",
        "floor",
        "wall-base",
        "wall",
    ]


GATED_GUIDE = {
    "key": "gated",
    "title": "A guide where one answer rules out some of the next",
    "steps": [
        {
            "key": "method",
            "prompt": "How?",
            "options": [
                {"key": "deep", "title": "Deep", "roles": {"floor": None}},
                {"key": "flat", "title": "Flat", "roles": {"floor": None}},
            ],
        },
        {
            "key": "size",
            "prompt": "What size?",
            "options": [
                {
                    "key": "2x1",
                    "title": "2x1",
                    "when": {"selected": {"method": ["flat"]}},
                    "tags": {"require": ["size|2x1"]},
                },
                {"key": "2x2", "title": "2x2", "tags": {"require": ["size|2x2"]}},
            ],
        },
    ],
    "roles": {"floor": {"title": "Floor", "query": {"require": ["shape|floor"]}}},
}

GATED_CATALOG = [
    {"id": "a", "blueprint_name": "a 2x1", "tags": ["shape|floor", "size|2x1"]},
    {"id": "b", "blueprint_name": "b 2x2", "tags": ["shape|floor", "size|2x2"]},
]


def test_an_option_can_be_ruled_out_by_an_earlier_answer():
    """Gating a whole step is too blunt when it is some of its options.

    The catalog has no s2w tile shallower than it is wide, so the
    depth-1 sizes are not offered once s2w is chosen — but the other
    sizes still are, and the question still needs asking.
    """
    finder = matching_finder(GATED_CATALOG)

    flat = resolve(GATED_GUIDE, {"method": "flat"}, finder)
    deep = resolve(GATED_GUIDE, {"method": "deep"}, finder)

    offered = {
        step["key"]: [o["key"] for o in step["options"]] for step in flat["steps"]
    }
    assert offered["size"] == ["2x1", "2x2"]

    offered = {
        step["key"]: [o["key"] for o in step["options"]] for step in deep["steps"]
    }
    assert offered["size"] == ["2x2"]


def test_an_answer_this_branch_does_not_offer_counts_as_unanswered():
    """Rather than 400ing a URL someone reached by clicking.

    Answer the size, then change the method to one that does not offer
    that size: the question is asked again, and the parts resolve
    without it. A bad *key* is still a bad request — this is a real
    key that this branch does not have.
    """
    finder = matching_finder(GATED_CATALOG)

    resolved = resolve(GATED_GUIDE, {"method": "deep", "size": "2x1"}, finder)

    size = [step for step in resolved["steps"] if step["key"] == "size"][0]
    assert size["selected"] is None
    # ...and the narrowing that option would have applied is not in
    # force: the floor is whatever the catalog offers first.
    parts = {p["role"]: p for p in resolved["parts"]}
    assert "size|2x1" not in parts["floor"]["query"].get("require", [])


def test_a_key_no_step_has_is_still_a_bad_request():
    """The leniency above is narrow, and this is the boundary."""
    finder = matching_finder(GATED_CATALOG)

    with pytest.raises(GuideSelectionError, match="nonesuch"):
        resolve(GATED_GUIDE, {"method": "deep", "size": "nonesuch"}, finder)


SUBSTITUTE_GUIDE = {
    "key": "substituting",
    "title": "A guide where one answer means different tags per part",
    "steps": [
        {
            "key": "method",
            "prompt": "How?",
            "options": [
                {
                    "key": "only",
                    "title": "Only",
                    "roles": {"wall": None, "wall-base": None, "floor-base": None},
                }
            ],
        }
    ],
    "roles": {
        "wall": {"title": "Wall", "query": {"require": ["shape|wall"]}},
        "wall-base": {"title": "Wall base", "query": {"require": ["shape|base|wall"]}},
        "floor-base": {
            "title": "Floor base",
            "query": {"require": ["shape|base|square"]},
        },
    },
    "refinements": [
        {
            "key": "texture",
            "role": "*",
            "prompt": "Texture",
            "from_namespace": "texture",
            # The floor base is structurally plain, so the question does
            # not apply to it; the wall base takes wood for towne,
            # because no towne base exists.
            "except_roles": ["floor-base"],
            "substitute": {"texture|towne": {"wall-base": "texture|wood"}},
        }
    ],
}

SUBSTITUTE_CATALOG = [
    {
        "id": "w",
        "blueprint_name": "a towne wall",
        "tags": ["shape|wall", "texture|towne"],
    },
    {
        "id": "wb",
        "blueprint_name": "b wood wall base",
        "tags": ["shape|base|wall", "texture|wood"],
    },
    {
        "id": "wbt",
        "blueprint_name": "c towne wall base",
        "tags": ["shape|base|wall", "texture|towne"],
    },
    {
        "id": "fb",
        "blueprint_name": "d plain square base",
        "tags": ["shape|base|square", "texture|plain"],
    },
]


def test_a_refinement_can_mean_a_different_tag_for_a_different_part():
    """Choosing towne has to mean wood for the base that carries it.

    The catalog has 441 towne walls and no towne base at all, because a
    towne building stands on a wood base. Without the substitution the
    base role asks for a piece that does not exist.
    """
    resolved = resolve(
        SUBSTITUTE_GUIDE,
        {"method": "only", "texture": "texture|towne"},
        matching_finder(SUBSTITUTE_CATALOG),
    )
    parts = {p["role"]: p for p in resolved["parts"]}

    assert parts["wall"]["blueprint"]["blueprint_name"] == "a towne wall"
    # The towne wall base sorts later but would match; the wood one is
    # what the substitution asked for.
    assert parts["wall-base"]["blueprint"]["blueprint_name"] == "b wood wall base"
    assert "texture|wood" in parts["wall-base"]["query"]["require"]


def test_a_role_can_be_outside_the_question_a_refinement_asks():
    """A floor base is plain whatever the walls are made of.

    Every base carrying `shape|base|square` is `texture|plain`, so this
    is not an exception to substitute — it is a part the question does
    not apply to, and asking it would empty the role.
    """
    resolved = resolve(
        SUBSTITUTE_GUIDE,
        {"method": "only", "texture": "texture|towne"},
        matching_finder(SUBSTITUTE_CATALOG),
    )
    parts = {p["role"]: p for p in resolved["parts"]}

    assert parts["floor-base"]["blueprint"]["blueprint_name"] == "d plain square base"
    assert not [
        tag
        for tag in parts["floor-base"]["query"].get("require", [])
        if tag.startswith("texture|")
    ]


def test_a_role_with_no_substitution_is_asked_for_what_was_chosen():
    """The exception list is an exception, not the rule."""
    resolved = resolve(
        SUBSTITUTE_GUIDE,
        {"method": "only", "texture": "texture|wood"},
        matching_finder(SUBSTITUTE_CATALOG),
    )
    parts = {p["role"]: p for p in resolved["parts"]}

    assert "texture|wood" in parts["wall-base"]["query"]["require"]
    assert "texture|wood" in parts["wall"]["query"]["require"]


def test_a_base_whose_part_is_not_in_play_still_resolves():
    """Not in play and resolved-to-nothing are different answers.

    A role the chosen option never named is not a part that failed —
    it is a part this build does not have. Matching against it can add
    no constraint, so the base resolves on its own query. Conflating
    the two empties every base in an option that names bases alone.
    """
    resolved = resolve(
        MATCHING_GUIDE, {"method": "bases-only"}, matching_finder(MATCHING_CATALOG)
    )
    parts = {p["role"]: p for p in resolved["parts"]}

    assert list(parts) == ["wall-base"]
    # No size came from anywhere, so the first base by name wins.
    assert parts["wall-base"]["blueprint"]["blueprint_name"] == "a 2x2 base"
    assert not [
        tag for tag in parts["wall-base"]["query"]["require"] if tag.startswith("size|")
    ]


def test_matching_a_namespace_stops_at_the_separator():
    """`size|width` is not a prefix of `size|widthwise`.

    Without the separator the match would copy a neighbouring
    namespace's tag into `require`, and since no base carries it the
    base would come back empty — a wrong answer that looks like an
    honest "nothing matches".
    """
    catalog = copy.deepcopy(MATCHING_CATALOG)
    wall = next(b for b in catalog if b["id"] == "w1")
    wall["tags"] = wall["tags"] + ["size|widthwise|9"]

    resolved = resolve(MATCHING_GUIDE, {"method": "separate"}, matching_finder(catalog))
    parts = {p["role"]: p for p in resolved["parts"]}

    assert parts["wall-base"]["query"]["require"] == ["shape|base", "size|width|2"]
    assert parts["wall-base"]["blueprint"] is not None


def test_matching_copies_a_tag_that_is_the_namespace_itself():
    """The other half of the same test: an exact tag is in its own
    namespace, and a match that only looked for children would drop it.
    """
    catalog = copy.deepcopy(MATCHING_CATALOG)
    wall = next(b for b in catalog if b["id"] == "w1")
    wall["tags"] = ["shape|wall", "size|width"]
    base = next(b for b in catalog if b["id"] == "b1")
    base["tags"] = base["tags"] + ["size|width"]

    resolved = resolve(MATCHING_GUIDE, {"method": "separate"}, matching_finder(catalog))
    parts = {p["role"]: p for p in resolved["parts"]}

    assert parts["wall-base"]["query"]["require"] == ["shape|base", "size|width"]


def test_a_refinement_offering_a_closed_list_refuses_anything_else(guide):
    """The buttons and the accepted answers have to be the same set.

    A closed list is a promise about what the answers are, and the URL
    carrying the answer is editable, so the promise has to be enforced
    somewhere other than the markup.
    """
    texture = next(r for r in guide["refinements"] if r["key"] == "texture")
    texture["choices"] = [
        {"tag": "texture|dungeon_stone"},
        {"tag": "texture|cave"},
    ]

    resolved = resolve(
        guide,
        {"method": "s2w-modular", "size": "two", "texture": "texture|cave"},
        find_candidates,
    )
    assert resolved["refinements"][0]["selected"] == "texture|cave"
    # Still in the namespace, so the namespace check passes it; only the
    # list refuses it.
    with pytest.raises(GuideSelectionError, match="does not offer"):
        resolve(
            guide,
            {"method": "s2w-modular", "size": "two", "texture": "texture|towne"},
            find_candidates,
        )


def test_an_open_namespace_refinement_still_takes_any_tag_in_it(guide):
    """`choices` is optional, and its absence is not an empty list."""
    resolved = resolve(
        guide,
        {"method": "s2w-modular", "size": "two", "texture": "texture|anything_at_all"},
        find_candidates,
    )
    assert resolved["refinements"][0]["selected"] == "texture|anything_at_all"


def test_the_choices_reach_the_frontend(guide):
    """They are what it draws the buttons from."""
    texture = next(r for r in guide["refinements"] if r["key"] == "texture")
    texture["choices"] = [
        {"tag": "texture|dungeon_stone", "title": "Dungeon stone"},
        {"tag": "texture|cave"},
    ]

    resolved = resolve(guide, {"method": "s2w-modular", "size": "two"}, find_candidates)

    offered = next(r for r in resolved["refinements"] if r["key"] == "texture")
    assert offered["choices"] == texture["choices"]


def test_an_option_that_names_no_base_leaves_it_out_of_the_build(guide):
    """How a later step removes a part rather than emptying it.

    A role is in play because some chosen option named it, so the
    single-piece print option is simply an option that does not name the
    base. The distinction matters: a part that resolved to nothing says
    "nothing matches" on the page, and a part that is not in the build
    is not drawn at all.
    """
    guide["steps"].append(
        {
            "key": "wall-print",
            "prompt": "How should the wall print?",
            "options": [
                {
                    "key": "with-base",
                    "title": "Wall plus a base",
                    "roles": {"base": None},
                },
                {
                    "key": "single-piece",
                    "title": "One piece",
                    "roles": {"wall": {"deny": ["build|s2w"]}},
                },
            ],
        }
    )
    # `size` comes before the step under test, and an unanswered
    # step stops the wizard there.
    separate = {"method": "separate-wall", "size": "two"}

    with_base = resolve(guide, {**separate, "wall-print": "with-base"}, find_candidates)
    single = resolve(guide, {**separate, "wall-print": "single-piece"}, find_candidates)

    assert "base" in [p["role"] for p in with_base["parts"]]
    assert "base" not in [p["role"] for p in single["parts"]]
    # And the option's own predicate still applies to the piece it named.
    wall = next(p for p in single["parts"] if p["role"] == "wall")
    assert "build|s2w" in wall["query"]["deny"]


def test_one_question_is_offered_at_a_time(guide):
    """Answering a question opens the next one, not all of them.

    The difference between a wizard and a form, and it cannot be
    written as a `when`: the chain is not the same on every branch, and
    `when` ANDs across steps so it cannot say "whichever came before".
    """
    # Three steps, because with two the last one is the next one and
    # truncating changes nothing — the version of this test that had
    # two passed with the rule removed.
    guide["steps"].append(
        {
            "key": "finish",
            "prompt": "Anything else?",
            "options": [{"key": "no", "title": "No", "roles": {"wall": None}}],
        }
    )

    assert [s["key"] for s in resolve(guide, {}, find_candidates)["steps"]] == [
        "method"
    ]
    resolved = resolve(guide, {"method": "s2w-modular"}, find_candidates)
    assert [s["key"] for s in resolved["steps"]] == ["method", "size"]
    # The third waits on the second, even though nothing in the
    # document says so.
    answered = resolve(guide, {"method": "s2w-modular", "size": "two"}, find_candidates)
    assert [s["key"] for s in answered["steps"]] == ["method", "size", "finish"]
    # And the questions after it are not merely collapsed — they are
    # not asked, so nothing downstream narrows on an answer nobody has
    # had the chance to give.
    assert resolved["refinements"] == []


def test_an_answer_this_branch_withholds_stops_the_wizard_there(guide):
    """An answer the branch does not offer counts as no answer.

    So the step is asked again — and the questions after it wait, the
    same as if it had never been answered, rather than running ahead on
    an answer that was discarded.
    """
    guide["steps"][1]["options"][0]["when"] = {
        "selected": {"method": ["separate-wall"]}
    }

    resolved = resolve(guide, {"method": "s2w-modular", "size": "two"}, find_candidates)

    size = next(s for s in resolved["steps"] if s["key"] == "size")
    assert size["selected"] is None
    assert resolved["refinements"] == []


def test_refinements_are_offered_one_at_a_time_too(guide):
    """Answering the wall texture is what puts the next question up.

    The same rule as the steps, and the one I kept applying only to
    them: finishing the questions and being handed every refinement at
    once is the form this stopped being.

    One kind does not queue. A toggle has a valid state before anyone
    touches it, so it is never the thing somebody has not reached
    yet — and holding the questions after it behind an untouched
    checkbox is what this test used to assert. It also made "every
    question is answered" uncomputable by the page: with a toggle that
    is not last, an untouched one hid the questions after it while the
    page, which is told to ignore toggles, called the guide finished.
    """
    guide["refinements"].append(
        {
            "key": "colour",
            "role": "wall",
            "prompt": "Colour?",
            "from_namespace": "colour",
            "choices": [{"tag": "colour|grey"}, {"tag": "colour|brown"}],
        }
    )
    answered = {"method": "separate-wall", "size": "two"}

    first = resolve(guide, answered, find_candidates)
    assert [r["key"] for r in first["refinements"]] == ["texture"]

    # Answering the texture brings up the next question — and the one
    # after it, because `side-locks` is a toggle and a toggle does not
    # hold the queue. Off is an answer before anyone touches it, so
    # waiting for one asks somebody to tick a box to be shown the next
    # thing.
    second = resolve(guide, {**answered, "texture": "texture|cave"}, find_candidates)
    assert [r["key"] for r in second["refinements"]] == [
        "texture",
        "side-locks",
        "colour",
    ]

    # And answering the toggle changes nothing about what is shown,
    # which is the same statement from the other side.
    third = resolve(
        guide,
        {**answered, "texture": "texture|cave", "side-locks": "off"},
        find_candidates,
    )
    assert [r["key"] for r in third["refinements"]] == [
        "texture",
        "side-locks",
        "colour",
    ]


def test_an_untouched_toggle_does_not_hide_the_questions_after_it(guide):
    """The ordering trap the page's "all answered" rule rests on.

    `resolve` reveals refinements one at a time, and the page decides
    the build is finished when every non-toggle question it was given is
    answered — because a checkbox has a valid state before anyone
    touches it. Those two rules only compose if an untouched toggle does
    not hide what comes after it.

    On `wall.yaml` the toggle is last, so the whole arrangement was safe
    by accident. Move it up and, before this rule, the page reported a
    finished build with three questions still unasked — silently, on any
    guide ordered differently from the one that ships.
    """
    # A toggle in the middle, which is the shape `wall.yaml` does not
    # happen to have.
    guide["refinements"].insert(
        0,
        {
            "key": "pegs",
            "role": "wall",
            "prompt": "Multifloor pegs?",
            "on_tags": ["connection|pegs"],
        },
    )

    shown = resolve(guide, {"method": "separate-wall", "size": "two"}, find_candidates)

    # The toggle is on screen, unanswered, and has not swallowed the
    # question after it.
    keys = [r["key"] for r in shown["refinements"]]
    assert keys[0] == "pegs"
    assert "texture" in keys, f"an untouched toggle hid the questions after it: {keys}"


def test_a_hidden_refinement_still_applies(guide):
    """Display only — a shared link resolves to the parts it was shared for.

    The answers are in the URL whether or not their controls are on
    screen, and dropping one would quietly change the build somebody
    sent to somebody else.
    """
    selections = {
        "method": "separate-wall",
        "size": "two",
        # `side-locks` is answered but not yet on offer, because the
        # texture before it is not.
        "side-locks": "on",
    }

    resolved = resolve(guide, selections, find_candidates)

    assert [r["key"] for r in resolved["refinements"]] == ["texture"]
    wall = next(p for p in resolved["parts"] if p["role"] == "wall")
    assert "connection|side|openlock" in wall["query"]["require"]


def test_a_default_builds_the_parts_without_answering_anything(guide):
    """The recommendation is in force until somebody says otherwise.

    The first screen shows a complete, buildable set rather than four
    empty boxes and an instruction to keep clicking.
    """
    # No size default: nothing in this catalog carries a size tag, so
    # requiring one would empty every role and prove nothing.
    guide["steps"][0]["default"] = "s2w-modular"
    guide["refinements"][0]["default"] = "texture|cave"

    resolved = resolve(guide, {}, find_candidates)

    parts = {p["role"]: p for p in resolved["parts"]}
    assert parts["wall"]["blueprint"] is not None
    assert parts["floor"]["blueprint"] is not None
    assert "build|s2w" in parts["floor"]["query"]["require"]
    # The refinement's default reaches the parts as well as the step's.
    assert "texture|cave" in parts["wall"]["query"]["require"]


def test_assuming_is_not_answering(guide):
    """A default must not skip the question it answers.

    The wizard walks from the first question nobody has answered, so a
    defaulted one is still asked — shown with its recommendation
    marked, and the question after it still waiting.
    """
    guide["steps"][0]["default"] = "s2w-modular"

    resolved = resolve(guide, {}, find_candidates)

    assert [s["key"] for s in resolved["steps"]] == ["method"]
    method = resolved["steps"][0]
    assert method["selected"] is None
    assert method["recommended"] == "s2w-modular"
    # And nothing to refine yet, because a question is still open.
    assert resolved["refinements"] == []


def test_an_answer_beats_the_recommendation(guide):
    guide["steps"][0]["default"] = "s2w-modular"

    resolved = resolve(guide, {"method": "separate-wall"}, find_candidates)

    assert resolved["steps"][0]["selected"] == "separate-wall"
    assert resolved["steps"][0]["recommended"] == "s2w-modular"
    floor = next(p for p in resolved["parts"] if p["role"] == "floor")
    assert "build|s2w" not in floor["query"].get("require", [])


def test_a_recommendation_can_depend_on_an_earlier_answer(guide):
    """Some recommendations only make sense per branch.

    A wall on a tile has nothing beside it to clip to, so the clip to
    recommend is none — while every other method wants one. Written as
    a single value, one branch or the other is wrong.
    """
    guide["steps"][1]["options"].append({"key": "any", "title": "Any width"})
    guide["steps"][1]["default"] = [
        {"when": {"selected": {"method": ["separate-wall"]}}, "value": "two"},
        {"value": "any"},
    ]

    separate = resolve(guide, {"method": "separate-wall"}, find_candidates)
    modular = resolve(guide, {"method": "s2w-modular"}, find_candidates)

    assert separate["steps"][1]["recommended"] == "two"
    assert modular["steps"][1]["recommended"] == "any"
    # And it is in force, not merely marked: the parts are built from
    # the branch's own recommendation.
    wall = next(p for p in separate["parts"] if p["role"] == "wall")
    assert "size|width|2" in wall["query"]["require"]


def test_a_recommendation_reads_a_later_answer_the_person_sent(guide):
    """A link that names a later answer keeps the build it was made for.

    Only what was sent: the later question's own recommendation is not
    an answer yet, so with none sent the step's catch-all applies.
    """
    guide["steps"][1]["options"].append({"key": "any", "title": "Any width"})
    guide["steps"][1]["default"] = [
        {"when": {"selected": {"texture": ["texture|cave"]}}, "value": "two"},
        {"value": "any"},
    ]
    guide["refinements"][0]["default"] = "texture|cave"

    def recommended(selections):
        resolved = resolve(guide, selections, find_candidates)
        return resolved["steps"][1]["recommended"]

    sent = {"method": "s2w-modular", "texture": "texture|cave"}
    assert recommended(sent) == "two"
    assert recommended({"method": "s2w-modular"}) == "any"


def test_a_recommendation_reads_an_earlier_answer_that_was_assumed(guide):
    """An earlier default is in force, so a later one can follow it."""
    guide["steps"][0]["default"] = "separate-wall"
    guide["steps"][1]["options"].append({"key": "any", "title": "Any width"})
    guide["steps"][1]["default"] = [
        {"when": {"selected": {"method": ["separate-wall"]}}, "value": "two"},
        {"value": "any"},
    ]

    resolved = resolve(guide, {}, find_candidates)

    # Only the first question is on screen, so the parts say it.
    wall = next(p for p in resolved["parts"] if p["role"] == "wall")
    assert "size|width|2" in wall["query"]["require"]


def test_a_stale_answer_off_the_branch_steers_no_recommendation(guide):
    """Sent for an earlier question this branch skips, it is not read.

    A URL can keep an answer from a branch the person has left; reading
    it would recommend off a build they are no longer looking at.
    """
    guide["steps"][1]["when"] = {"selected": {"method": ["separate-wall"]}}
    guide["refinements"][0]["default"] = [
        {"when": {"selected": {"size": ["two"]}}, "value": "texture|dungeon_stone"},
        {"value": "texture|cave"},
    ]

    resolved = resolve(guide, {"method": "s2w-modular", "size": "two"}, find_candidates)

    texture = {r["key"]: r for r in resolved["refinements"]}["texture"]
    assert texture["recommended"] == "texture|cave"


def test_fallbacks_read_a_later_answer_the_person_sent_too(guide):
    """The fallback list and the recommendation must agree on what a
    clause can read, or a replaced default skips the clause that held.
    """
    guide["steps"][1]["default"] = [
        {"when": {"selected": {"texture": ["texture|cave"]}}, "value": "two"},
        {"value": "any"},
    ]
    sent = {"method": "s2w-modular", "texture": "texture|cave"}

    assert _fallbacks(guide, sent, sent)["size"] == ["two", "any"]


def test_a_recommendation_with_no_matching_clause_recommends_nothing(guide):
    """A clause list that matches nothing is not an error.

    It is how an author says "on this branch I have no advice", and
    the question is asked with nothing marked rather than falling back
    to whichever clause was written first.
    """
    guide["steps"][1]["default"] = [
        {"when": {"selected": {"method": ["separate-wall"]}}, "value": "two"},
    ]

    resolved = resolve(guide, {"method": "s2w-modular"}, find_candidates)

    assert resolved["steps"][1]["recommended"] is None
    assert resolved["steps"][1]["selected"] is None


def test_a_refinement_recommendation_can_read_an_earlier_refinement(guide):
    """The floor to recommend depends on the wall texture.

    Steps are enough for the rest, but not for this: the texture that
    decides it is itself a refinement, so the answers a recommendation
    reads have to include the refinements walked before it.
    """
    guide["refinements"].insert(
        1,
        {
            "key": "floor-texture",
            "role": "floor",
            "prompt": "Floor texture",
            "from_namespace": "texture",
            "default": [
                {
                    "when": {"selected": {"texture": ["texture|cave"]}},
                    "value": "texture|cave",
                },
                {"value": "texture|dungeon_stone"},
            ],
        },
    )
    guide["steps"][0]["default"] = "s2w-modular"
    guide["steps"][1]["default"] = "two"

    def recommended(texture):
        resolved = resolve(
            guide,
            {"method": "s2w-modular", "size": "two", "texture": texture},
            find_candidates,
        )
        return {r["key"]: r for r in resolved["refinements"]}["floor-texture"][
            "recommended"
        ]

    assert recommended("texture|cave") == "texture|cave"
    assert recommended("texture|dungeon_stone") == "texture|dungeon_stone"


def test_a_default_only_applies_where_the_branch_reaches_it(guide):
    """Defaults chain, and stop where the questions stop.

    Defaulting the method is what makes the size question reachable,
    and only then does its own default apply — so a default on a step
    that this branch never offers contributes nothing.
    """
    guide["steps"][1]["when"] = {"selected": {"method": ["separate-wall"]}}
    guide["steps"][0]["default"] = "s2w-modular"
    guide["steps"][1]["default"] = "two"

    resolved = resolve(guide, {}, find_candidates)

    wall = next(p for p in resolved["parts"] if p["role"] == "wall")
    assert "size|width|2" not in wall["query"].get("require", [])


def test_a_browsable_step_is_relaxable_too(guide):
    """Not only refinements. A step can be a preference as well — a low
    wall stands on the same base as a tall one — and the dialog should
    offer to drop it without the engine needing to know which kind of
    question it was.
    """
    guide["steps"][1]["browsable"] = True

    resolved = resolve(guide, {"method": "s2w-modular", "size": "two"}, find_candidates)

    wall = next(p for p in resolved["parts"] if p["role"] == "wall")
    # In force, and droppable from inside the dialog.
    assert "size|width|2" in wall["query"]["require"]
    assert wall["relaxable"] == ["size|width|2"]
    # The method is not a preference, so it stays.
    assert "build|s2w" in wall["query"]["require"]
    assert "build|s2w" not in wall["relaxable"]


def test_nothing_browsable_means_nothing_is_relaxable(guide):
    """A guide that marks nothing gets the behaviour it had: the dialog
    opens on exactly what narrowed the part, with no chips to take off.
    """
    resolved = resolve(
        guide,
        {"method": "s2w-modular", "size": "two", "texture": "texture|cave"},
        find_candidates,
    )

    assert all(part["relaxable"] == [] for part in resolved["parts"])
    # And no `browse` twin of `query`: the dialog opens on `query`
    # itself, and a second predicate nobody read was shipped for two
    # commits before anyone noticed.
    assert all("browse" not in part for part in resolved["parts"])


def test_relaxable_names_the_tags_the_dialog_can_drop(guide):
    """The dialog opens on what the guide resolved, and offers to undo
    the parts of it that were only a preference.

    So the tags a browsable question contributed are listed, and the
    ones the person actually needs are not.
    """
    guide["refinements"][0]["browsable"] = True
    # A second question, of the same shape and not browsable, so the
    # test can tell "every tag" from "the preferred ones".
    guide["refinements"][1]["when"] = None

    resolved = resolve(
        guide,
        {
            "method": "s2w-modular",
            "size": "two",
            "texture": "texture|cave",
            "side-locks": "on",
        },
        find_candidates,
    )

    wall = next(p for p in resolved["parts"] if p["role"] == "wall")
    assert wall["relaxable"] == ["texture|cave"]
    # In force, and not droppable: nobody asked for the side clips to
    # be negotiable.
    assert "connection|side|openlock" in wall["query"]["require"]
    assert "connection|side|openlock" not in wall["relaxable"]
    # The size is not a preference either, so it stays put.
    assert "size|width|2" in wall["query"]["require"]
    assert "size|width|2" not in wall["relaxable"]


def test_an_answer_that_sweeps_is_not_offered_as_a_chip(guide):
    """A combination answer cannot be undone one tag at a time.

    It brings a `deny_children` sweep with it — that is what makes a
    combination exact — and taking its tags off while leaving the
    sweep would *narrow* the set rather than widen it, which is worse
    than not offering the chip at all.
    """
    guide["refinements"].append(
        {
            "key": "clips",
            "role": "*",
            "prompt": "Clips?",
            "browsable": True,
            "from_combination": "connection",
        }
    )

    resolved = resolve(
        guide,
        {
            "method": "s2w-modular",
            "size": "two",
            "clips": "connection|openlock,connection|magnetic",
        },
        find_candidates,
    )

    wall = next(p for p in resolved["parts"] if p["role"] == "wall")
    # It is in force — the sweep and all — and it is not droppable.
    assert "connection|openlock" in wall["query"]["require"]
    assert wall["relaxable"] == []


# A one-piece wall, as the wall, door and corner guides ask for it: the
# role sweeps the connection namespace, and the option names every clip
# a one-piece wall is printed with so the clips question can offer them.
ONE_PIECE_WALL = {"require": ["shape|wall"], "deny_children": ["connection"]}
ONE_PIECE = {
    "roles": {
        "wall": {
            "allow": [
                "connection|openlock",
                "connection|openlock|unsupported",
                "connection|magnetic",
                "connection|magnetic|snap",
            ]
        }
    }
}
WALL_CLIPS = {"key": "wall-clips", "role": "wall", "from_combination": "connection"}
CLIPPED_WALLS = [
    {
        "id": "unsupported",
        "tags": [
            "shape|wall",
            "connection|openlock",
            "connection|openlock|unsupported",
        ],
    },
    {
        "id": "snap",
        "tags": [
            "shape|wall",
            "connection|openlock",
            "connection|openlock|unsupported",
            "connection|magnetic",
            "connection|magnetic|snap",
        ],
    },
]


def test_a_combination_answer_stays_exact_whatever_the_role_allows():
    """OpenLOCK unsupported does not get you the magnetic+snap wall.

    The snap wall carries both OpenLOCK tags as well, so only the sweep
    keeps it out, and the option allows the magnet tags past the sweep
    so that the question can offer them. Answering has to close that
    again.
    """
    unsupported = "connection|openlock,connection|openlock|unsupported"
    predicate = _compose(
        ONE_PIECE_WALL,
        [ONE_PIECE],
        [WALL_CLIPS],
        {"wall-clips": unsupported},
        "wall",
        incompatible=[],
    )

    found = _sweeping_finder(CLIPPED_WALLS)(predicate)

    assert [p["id"] for p in found] == ["unsupported"]


def test_the_clips_question_still_sees_every_clip_the_role_allows():
    """Without its own answer, the predicate lets the snap wall through.

    That is how the question comes to offer magnetic+snap at all.
    """
    predicate = _compose(
        ONE_PIECE_WALL,
        [ONE_PIECE],
        [WALL_CLIPS],
        {"wall-clips": "connection|openlock"},
        "wall",
        incompatible=[],
        without="wall-clips",
    )

    found = _sweeping_finder(CLIPPED_WALLS)(predicate)

    assert sorted(p["id"] for p in found) == ["snap", "unsupported"]


def test_availability_is_worked_out_for_a_yes_no_question_too(guide):
    """A toggle has two answers, and both can be impossible.

    `_offered` yields "on"/"off" for a toggle, and that arm had never
    run in a test — so nothing would have noticed if a toggle stopped
    being asked about at all, and a peg question with no pegged wall
    behind it would have stayed on the page.
    """
    # A yes nothing in the catalog can satisfy, so exactly one arm is
    # dead and the test can tell the two apart.
    guide["refinements"][1]["when"] = None
    guide["refinements"][1]["on_tags"] = {"require": ["connection|side|nonesuch"]}
    # Off this branch, so the questions are done and the refinements
    # are offered — nothing in this catalog carries a size tag, so
    # answering it would empty every part and make both arms dead for
    # a reason that has nothing to do with the toggle.
    guide["steps"][1]["when"] = {"selected": {"method": ["nonesuch"]}}

    resolved = resolve(
        guide,
        # The texture answered too: refinements come one at a time and
        # the toggle is the second of them.
        {"method": "s2w-modular", "texture": "texture|cave"},
        find_candidates,
        exists=find_exists,
    )

    locks = {r["key"]: r for r in resolved["refinements"]}["side-locks"]
    assert locks["unavailable"] == ["on"]


def test_availability_does_not_ask_about_questions_it_will_not_publish(guide):
    """The sweep costs a catalog round trip per offered answer.

    The page asks one question at a time, so asking the catalog about
    every answer of every question in the guide buys nothing — the
    answers to a question that is not published have nowhere to be
    shown. The saving is the whole point of the trim and it is only
    visible as a call count: the response is byte-identical either way,
    by construction, because `on_screen` is built from the very lists
    the response publishes.

    An earlier version of this test asserted that the swept questions
    were a subset of the published ones. That is a property of the
    route's own dict comprehension rather than of the sweep, it is the
    converse of the contract, and it passed with the trim removed
    entirely. Counting is the only thing that can fail.
    """
    # A second refinement, behind the first and so off screen, with
    # answers of its own to be asked about. Without one the guide has
    # nothing off screen that `_offered` yields and the trim has
    # nothing to skip.
    guide["refinements"].append(
        {
            "key": "finish",
            "role": "*",
            "prompt": "What finish?",
            "from_namespace": "finish",
            "choices": [{"tag": f"finish|f{i}"} for i in range(8)],
        }
    )
    lookups = []

    def counting(predicate):
        lookups.append(predicate)
        return find_exists(predicate)

    resolved = resolve(
        guide,
        # Both steps answered, so the refinements begin; the first is
        # unanswered, so it is the last thing published.
        {"method": "s2w-modular", "size": "two"},
        find_candidates,
        exists=counting,
    )

    published = [step["key"] for step in resolved["steps"]]
    published += [r["key"] for r in resolved["refinements"]]
    assert published == ["method", "size", "texture"], (
        "the fixture no longer leaves a question off screen, so there is "
        "nothing for this test to measure"
    )
    # The bound is the number of answers the *published* questions
    # offer. The off-screen refinement's eight are each a distinct
    # predicate, so sweeping them would multiply this several times
    # over — no figure here, for the reason the trim comment in
    # `resolve.py` gives: the ones quoted for the last optimisation
    # rot across refactors.
    assert len(lookups) <= 8, (
        f"{len(lookups)} catalog lookups for three published questions — "
        "the sweep is asking about answers the page will not show"
    )


def test_two_answers_jointly_to_blame_are_not_blamed_one_at_a_time(guide):
    """Blame names one answer or it names none. Never a scapegoat.

    The sweep attributes a dead answer by clearing one other answer at
    a time and seeing whether the part comes back. Two answers can be
    jointly responsible with neither one of them individually to blame,
    and there is no honest single name for that — so the reason comes
    back with the part it would empty and no question attached, and the
    page says only what is missing rather than «it is your "Pegs?"
    answer» about an answer that is not the reason.

    Nothing pinned that. Forcing the revival check to pass — `if True:`
    on `_blame`'s `_holds` line — makes it return the first candidate it
    tries, so every dead answer anywhere in the guide acquires a
    scapegoat, and the whole guide suite stayed green.

    No database here on purpose: the property is `_blame`'s, and
    `resolve` is the smallest thing that reaches it. The blame tests
    next door in `test_guides_routes.py` each upsert a guide and a
    handful of blueprints to say the same kind of thing; this one writes
    nothing and needs nothing written.
    """
    catalog = [
        {"id": "f", "blueprint_name": "a floor", "tags": ["build|s2w", "shape|floor"]},
        {"id": "b", "blueprint_name": "b base", "tags": ["shape|base"]},
        # The build they are standing on: pegged and runed, untextured.
        {
            "id": "w1",
            "blueprint_name": "c wall pegged runed",
            "tags": ["build|s2w", "shape|wall", "connection|peg", "detail|rune"],
        },
        # Rough exists and carries neither peg nor rune, so clearing
        # either answer on its own leaves the other one unsatisfied:
        # both are responsible and neither is to blame.
        {
            "id": "w2",
            "blueprint_name": "d wall rough",
            "tags": ["build|s2w", "shape|wall", "texture|rough"],
        },
        # Slick is runed and unpegged, so clearing the pegs alone
        # revives it. That is the one-culprit case beside the joint one,
        # and it is what makes the `None` below evidence.
        {
            "id": "w3",
            "blueprint_name": "e wall slick runed",
            "tags": ["build|s2w", "shape|wall", "detail|rune", "texture|slick"],
        },
    ]
    # The same finder for the parts and for the sweep: the sweep only
    # reads whether the list it gets back is empty.
    find = matching_finder(catalog)
    # Off this branch, so the steps are done and the refinements are
    # actually offered — and nothing here carries a size tag anyway.
    guide["steps"][1]["when"] = {"selected": {"method": ["nonesuch"]}}
    # Two answers of theirs to be tried and rejected, then the question
    # under test. Both are toggles: clearing a step can truncate the
    # steps after it, which `_blame` discards as collateral, and that
    # would hide the thing being tested behind a different guard.
    guide["refinements"] = [
        {
            "key": "pegs",
            "role": "wall",
            "prompt": "Pegs?",
            "on_tags": {"require": ["connection|peg"]},
        },
        {
            "key": "runes",
            "role": "wall",
            "prompt": "Runes?",
            "on_tags": {"require": ["detail|rune"]},
        },
        {
            "key": "texture",
            "role": "wall",
            "prompt": "Texture",
            "from_namespace": "texture",
            "choices": [{"tag": "texture|rough"}, {"tag": "texture|slick"}],
        },
    ]

    resolved = resolve(
        guide,
        {"method": "s2w-modular", "pegs": "on", "runes": "on"},
        find,
        exists=find,
    )

    texture = {r["key"]: r for r in resolved["refinements"]}["texture"]
    # Both answers are dead, and both are reported. This is the presence
    # side: without it "no question was blamed" would also pass on a
    # sweep that found nothing at all.
    assert texture["unavailable"] == ["texture|rough", "texture|slick"]
    # The control. One answer is to blame here and it is named, so blame
    # demonstrably works on this fixture.
    assert texture["because"]["texture|slick"]["question"] == "pegs"
    assert texture["because"]["texture|slick"]["prompt"] == "Pegs?"
    # And the property: the part is still named, the question is not.
    rough = texture["because"]["texture|rough"]
    assert rough["part"] == "Wall"
    assert (
        "question" not in rough
    ), f"a scapegoat for a joint failure: {rough.get('prompt')}"


#: Two roles, one of which the catalog cannot serve at all, so the only
#: way it has a part is by hand. `BLAME_CATALOG` has no wall in it.
BLAME_GUIDE = {
    "key": "wall",
    "title": "How do I make a wall?",
    "steps": [
        {
            "key": "method",
            "prompt": "How?",
            "options": [
                {
                    "key": "m",
                    "title": "Wall and floor",
                    "roles": {"wall": None, "floor": None},
                }
            ],
        },
        # Names one role and not the other, so answering it re-decides
        # the floor and leaves a wall pin standing — the shape in which
        # a step's exemption differs from a refinement's.
        {
            "key": "finish",
            "prompt": "Finish",
            "options": [
                {"key": "smooth", "title": "Smooth", "roles": {"floor": None}},
                {
                    "key": "rough",
                    "title": "Rough",
                    "roles": {"floor": {"require": ["detail|rough"]}},
                },
            ],
        },
        # Last, and deliberately: blame clears one answer at a time and
        # discards a revival that truncated the answers after it, so a
        # step with anything behind it is never the one named.
        {
            "key": "size",
            "prompt": "Width",
            # Neither option names a role, which is how "how wide?"
            # narrows whatever the earlier answers put in play — the
            # wall included, pinned or not.
            "options": [
                {
                    "key": "four",
                    "title": "4 inch",
                    "tags": {"require": ["size|width|4"]},
                },
                {
                    "key": "two",
                    "title": "2 inch",
                    "tags": {"require": ["size|width|2"]},
                },
            ],
        },
    ],
    "roles": {
        "wall": {"title": "Wall", "query": {"require": ["shape|wall"]}},
        "floor": {"title": "Floor", "query": {"require": ["shape|floor"]}},
    },
    "refinements": [
        {
            "key": "texture",
            "role": "*",
            # The whole point: this question decides the floor and not
            # the wall, so the page keeps a wall pin across it —
            # `releasedBy` in `guide-service.ts` releases only the pins
            # the question `narrows`.
            "except_roles": ["wall"],
            "prompt": "Texture",
            "from_namespace": "texture",
            "choices": [{"tag": "texture|stone"}, {"tag": "texture|towne"}],
        }
    ],
}

BLAME_CATALOG = [
    {
        "id": "1",
        "blueprint_name": "wide stone floor",
        "tags": ["shape|floor", "size|width|4", "texture|stone"],
    },
    # Towne at the wrong width, so the width is the single answer
    # responsible for towne being dead and there is something to name.
    {
        "id": "2",
        "blueprint_name": "narrow towne floor",
        "tags": ["shape|floor", "size|width|2", "texture|towne"],
    },
    # A floor at the other width, so that the *wall* is the only thing
    # the narrow answer would empty.
    {
        "id": "3",
        "blueprint_name": "narrow stone floor",
        "tags": ["shape|floor", "size|width|2", "texture|stone"],
    },
    # Rough at the wrong width too, so the width is again the single
    # answer responsible — this time for a dead answer to a step.
    {
        "id": "4",
        "blueprint_name": "narrow rough stone floor",
        "tags": ["shape|floor", "size|width|2", "texture|stone", "detail|rough"],
    },
]


def test_the_sweep_holds_a_pin_only_where_the_click_would_keep_it():
    """Which pins stand is a question per answer, not per request.

    Answering a question releases the pins on the parts it decides
    (`releasedBy` in `guide-service.ts`; `docs/design/guided-builds.md`),
    so the sweep has to ask about the pins each answer would *leave*,
    and it has to give the same answer to both of the things that read
    it. Four questions, one pin, the wall the catalog cannot serve:

    - `texture` reaches the floor and not the wall, so the wall pin
      stands and blame can see past it to the width;
    - the same, unpinned, where the wall is what every answer empties
      and there is no honest single answer to name;
    - `size` reaches the wall — neither width option names a role — so
      taking the other width is also what lets that pin go, and the
      answer stays dead;
    - `finish` names the floor and not the wall, the step-shaped version
      of the first case.

    `_blame` is where this bites hardest. Its counterfactual is the
    *same click* as the answer it explains, so it needs the same pins.

    Without that, the pinned wall — the one role whose composed
    predicate can never be satisfied, and the one the person settled
    themselves — comes back empty in the counterfactual, every removal
    looks like no revival at all, and the page prints "Leaves no Floor."
    with nothing after it. The pin they made to settle one part silences
    the explanation of another.

    Which is why the assertions are on `because` and in both
    directions. With the pin in place `unavailable` is the same list
    whether or not the pins reach blame — the pin puts the wall in
    `baseline`, so the sweep's own pass skips it either way — and a test
    that asserted on the dead list alone would pass with the exemption
    deleted from `_blame` entirely.

    No database: the property is `_blame`'s and `resolve` is the
    smallest thing that reaches it.
    """
    find = matching_finder(BLAME_CATALOG)
    answered = {
        "method": "m",
        "finish": "smooth",
        "size": "four",
        "texture": "texture|stone",
    }
    handpicked = {"id": "h", "blueprint_name": "a wall they found", "tags": []}

    def swept(selections, find_pinned=None):
        resolved = resolve(
            BLAME_GUIDE, selections, find, exists=find, find_pinned=find_pinned
        )
        questions = [*resolved["steps"], *resolved["refinements"]]
        return {question["key"]: question for question in questions}

    # The control: nothing pinned, and the catalog has no wall, so the
    # wall is what *every* answer would leave empty and there is no
    # honest single answer to blame for it — clearing the width does not
    # conjure a wall.
    unpinned = swept(answered)["texture"]
    assert unpinned["unavailable"] == ["texture|stone", "texture|towne"], (
        "with no wall in the catalog and none pinned, every answer is "
        "dead over the wall, which is what the pin below clears out of "
        "the way"
    )
    bare = unpinned["because"]["texture|towne"]
    assert bare["part"] == "Wall"
    assert "question" not in bare, (
        "the wall is empty in every counterfactual, so no removal can "
        f"revive the build: {bare.get('prompt')}"
    )

    # Pinned, and the wall stops being in the way: the floor is what
    # towne would empty, and the width is why.
    asked = swept(
        {**answered, "part.wall": "a" * 32}, find_pinned=lambda md5: handpicked
    )
    pinned = asked["texture"]
    assert pinned["unavailable"] == ["texture|towne"], (
        "the fixture no longer has one texture the floor can serve and "
        "one it cannot, so there is nothing for blame to explain"
    )
    reason = pinned["because"]["texture|towne"]
    assert reason["part"] == "Floor"
    assert reason.get("question") == "size", (
        "the pinned wall came back empty in the counterfactual, so the "
        f"removal that revives the floor did not look like one: {reason}"
    )
    assert reason.get("prompt") == "Width"

    # And the pin is no help to the question that would re-decide it.
    # Neither width option names a role, so both narrow the wall, so
    # taking the other one is also what lets the wall pin go — and
    # nothing in the catalog is a wall at any width.
    width = asked["size"]
    assert width["unavailable"] == ["two"], (
        "the narrow answer is offered over a pinned wall, and the click "
        "that takes it releases that very pin"
    )
    assert width["because"]["two"]["part"] == "Wall"

    # And a step that names one role and not the other: answering the
    # finish re-decides the floor and says nothing about the wall, so
    # the wall pin stands and the explanation stands with it.
    detail = asked["finish"]
    assert detail["unavailable"] == [
        "rough"
    ], "the fixture no longer has a finish the floor cannot serve at this width"
    rough = detail["because"]["rough"]
    assert rough["part"] == "Floor"
    assert rough.get("question") == "size", (
        "a step that decides nothing about the wall released its pin "
        f"anyway, and the counterfactual came back empty: {rough}"
    )


def test_a_question_offers_nothing_when_the_part_above_is_missing(guide):
    """Derivation reads the resolved part above, and there may not be one.

    A base matches the footprint of the piece standing on it. If that
    piece resolved to nothing the base has no footprint to inherit, so
    offering it the tags every base in the catalog carries would be a
    list of answers that fit nothing — the question comes back empty
    instead.
    """
    # The base matches its floor's texture, and the floor is asked for
    # one nothing has, so there is no part above to copy from.
    guide["roles"]["base"]["match"] = ["texture"]
    guide["roles"]["floor"]["query"] = {"require": ["texture|nonesuch"]}
    guide["refinements"][0]["role"] = "base"
    # Off this branch, so the questions are done and the refinement is
    # actually offered rather than held back behind an open step.
    guide["steps"][1]["when"] = {"selected": {"method": ["nonesuch"]}}

    resolved = resolve(
        guide,
        {"method": "s2w-modular"},
        find_candidates,
        facets=find_facets,
    )

    floor = next(p for p in resolved["parts"] if p["role"] == "floor")
    assert floor["blueprint"] is None
    texture = {r["key"]: r for r in resolved["refinements"]}["texture"]
    assert texture["choices"] == []


def test_an_absent_part_zeroes_a_question_across_every_role_it_reaches(guide):
    """`break`, not `continue`: one empty role empties the question.

    A derived question offers the intersection of what its roles
    carry, because one answer is required of all of them. If any role
    cannot be resolved at all, there is no honest intersection to
    offer — so the question goes empty rather than offering what the
    *other* roles happen to have, which would be answers that leave a
    part blank.

    The earlier test reached only one role, where `continue` and
    `break` produce the same empty list; this one reaches two.
    """
    guide["roles"]["base"]["match"] = ["texture"]
    guide["roles"]["floor"]["query"] = {"require": ["texture|nonesuch"]}
    # Reaches the wall (which resolves) and the base (which cannot,
    # because the floor above it did not).
    guide["refinements"][0]["role"] = "*"
    guide["refinements"][0]["except_roles"] = ["floor"]
    guide["steps"][1]["when"] = {"selected": {"method": ["nonesuch"]}}

    resolved = resolve(
        guide,
        {"method": "s2w-modular"},
        find_candidates,
        facets=find_facets,
    )

    parts = parts_by_role(resolved)
    assert parts["wall"]["blueprint"] is not None, "the wall should resolve"
    assert parts["base"]["blueprint"] is None, "the base should not"
    texture = {r["key"]: r for r in resolved["refinements"]}["texture"]
    # Not the wall's textures: an answer the base cannot honour is not
    # an answer.
    assert texture["choices"] == []


def test_an_off_branch_recommendation_is_not_an_answer_to_read(guide):
    """`_with_defaults` walks reachable questions only.

    A recommendation on a step this branch never offers is not an
    answer to anything, so a later conditional recommendation must not
    see it. Without the `when` gate the unreachable question's default
    lands in `answered`, and the next question is recommended off a
    branch nobody is on.
    """
    guide["steps"][1]["when"] = {"selected": {"method": ["separate-wall"]}}
    guide["steps"][1]["default"] = "two"
    guide["refinements"][0]["default"] = [
        # Reads the step that this branch never reaches.
        {"when": {"selected": {"size": ["two"]}}, "value": "texture|dungeon_stone"},
        {"value": "texture|cave"},
    ]

    resolved = resolve(guide, {"method": "s2w-modular"}, find_candidates)

    texture = {r["key"]: r for r in resolved["refinements"]}["texture"]
    assert texture["recommended"] == "texture|cave"


def test_a_combination_answer_uses_the_titles_the_catalog_cannot_spell(guide):
    """`titles` is how a tag becomes a product name.

    The catalog says `openlock` and the product is OpenLOCK. The map is
    used by the live fixture for three names and was asserted nowhere,
    so a derived answer could have gone back to reading "Openlock"
    without a test noticing.
    """
    guide["refinements"][0] = {
        "key": "clips",
        "role": "*",
        "prompt": "Clips?",
        "from_combination": "connection",
        "titles": {"connection|openlock": "OpenLOCK"},
    }
    guide["steps"][1]["when"] = {"selected": {"method": ["nonesuch"]}}

    def combinations(predicate, namespace, exclude):
        return [{"tags": ["connection|openlock"], "count": 3}]

    resolved = resolve(
        guide,
        {"method": "s2w-modular"},
        find_candidates,
        facets=find_facets,
        combinations=combinations,
    )

    clips = {r["key"]: r for r in resolved["refinements"]}["clips"]
    assert [c["title"] for c in clips["choices"]] == ["OpenLOCK"]


def _clips_guide(guide, default):
    """A guide whose only refinement derives its answers, with a
    default the caller chooses — offered or not."""
    guide["refinements"][0] = {
        "key": "clips",
        "role": "*",
        "prompt": "Clips?",
        "from_combination": "connection",
        "default": default,
    }
    guide["steps"][1]["when"] = {"selected": {"method": ["nonesuch"]}}
    return guide


def _offering(*tags):
    """A catalog that derives exactly these combinations."""

    def combinations(predicate, namespace, exclude):
        return [{"tags": [tag], "count": 1} for tag in tags]

    return combinations


OFFERED = _offering("connection|dragonlock", "connection|openforge")


CLIP_SNAP, CLIP_PLAIN = "connection|magnetic|snap", "connection|openlock"


def _side_locks_guide(guide, side_locks_default=None):
    """Clips whose fallback depends on a later toggle, with an unoffered
    first clause so the fallback list has to choose."""
    guide = _clips_guide(
        guide,
        [
            {"value": "connection|openlock|unsupported"},
            {"when": {"selected": {"side-locks": ["on"]}}, "value": CLIP_SNAP},
            {"value": CLIP_PLAIN},
        ],
    )
    side_locks = {
        "key": "side-locks",
        "role": "*",
        "prompt": "Side locks?",
        "on_tags": {"require": ["connection|side"]},
        "off_tags": {"deny": ["connection|side"]},
    }
    if side_locks_default:
        side_locks["default"] = side_locks_default
    guide["refinements"].insert(1, side_locks)
    return guide


def _clips_recommended(guide, selections):
    resolved = resolve(
        guide,
        selections,
        find_candidates,
        facets=find_facets,
        combinations=_offering(CLIP_SNAP, CLIP_PLAIN),
    )
    return {r["key"]: r for r in resolved["refinements"]}["clips"]["recommended"]


def test_a_fallback_follows_a_later_answer_the_person_sent(guide):
    guide = _side_locks_guide(guide)
    sent = {"method": "separate-wall", "side-locks": "on"}

    assert _clips_recommended(guide, sent) == CLIP_SNAP
    assert _clips_recommended(guide, {**sent, "clips": CLIP_PLAIN}) == CLIP_SNAP


def test_a_fallback_ignores_a_later_answer_only_assumed(guide):
    guide = _side_locks_guide(guide, side_locks_default="on")
    sent = {"method": "separate-wall"}

    assert _clips_recommended(guide, sent) == CLIP_PLAIN
    assert _clips_recommended(guide, {**sent, "clips": CLIP_PLAIN}) == CLIP_PLAIN


def test_a_fallback_reads_an_earlier_answer_only_assumed(guide):
    guide = _clips_guide(
        guide,
        [
            {"value": "connection|openlock|unsupported"},
            {"when": {"selected": {"pre": ["on"]}}, "value": CLIP_SNAP},
            {"value": CLIP_PLAIN},
        ],
    )
    guide["refinements"].insert(
        0,
        {
            "key": "pre",
            "role": "*",
            "prompt": "Pre?",
            "on_tags": {"require": ["connection|side"]},
            "off_tags": {"deny": ["connection|side"]},
            "default": "on",
        },
    )
    sent = {"method": "separate-wall"}

    assert _clips_recommended(guide, sent) == CLIP_SNAP
    assert _clips_recommended(guide, {**sent, "clips": CLIP_PLAIN}) == CLIP_SNAP


def test_a_fallback_reads_an_earlier_answer(guide):
    guide = _clips_guide(
        guide,
        [
            {"when": {"selected": {"method": ["s2w-modular"]}}, "value": "a"},
            {"value": "c"},
        ],
    )
    sent = {"method": "s2w-modular"}

    assert _fallbacks(guide, sent, sent) == {"clips": ["a", "c"]}


def test_resolve_does_not_apply_a_default_the_question_withholds(guide):
    """The 1x1 floor base in miniature. The document asks for a
    combination this build cannot carry, and the role that answer
    decides must not come back empty because of it."""
    guide = _clips_guide(guide, "connection|openforge,connection|magnetic")

    resolved = resolve(
        guide,
        {"method": "s2w-modular"},
        find_candidates,
        facets=find_facets,
        combinations=OFFERED,
    )

    clips = {r["key"]: r for r in resolved["refinements"]}["clips"]
    # Nearest rather than first: openforge shares a tag with what was
    # asked for, dragonlock shares none and sorts ahead of it.
    assert clips["recommended"] == "connection|openforge"
    assert parts_by_role(resolved)["wall"]["blueprint"]


def test_resolve_falls_back_to_the_next_clause_the_question_offers(guide):
    """Snap where the build has it, plain OpenLOCK where it does not —
    not the nearest answer, which would keep the snap tile's other
    tags."""
    snap = "connection|magnetic,connection|openlock,connection|openlock|unsupported"
    guide = _clips_guide(guide, [{"value": snap}, {"value": "connection|openlock"}])

    resolved = resolve(
        guide,
        {"method": "s2w-modular"},
        find_candidates,
        facets=find_facets,
        combinations=_offering(
            "connection|openlock",
            "connection|openlock,connection|openlock|unsupported",
        ),
    )

    clips = {r["key"]: r for r in resolved["refinements"]}["clips"]
    assert clips["recommended"] == "connection|openlock"


def test_availability_judges_a_derived_default_as_the_resolution_would(guide):
    """The Floor guide's 6x6 in miniature. No piece here carries the
    snap default, but every branch carries openforge, and choosing one
    swaps the default for that. The sweep must not hide a branch for an
    answer the page would never apply."""
    snap = "connection|magnetic,connection|magnetic|snap"
    guide = _clips_guide(guide, [{"value": snap}, {"value": "connection|openforge"}])

    resolved = resolve(
        guide,
        {},
        find_candidates,
        exists=find_exists,
        facets=find_facets,
        combinations=OFFERED,
    )

    method = {s["key"]: s for s in resolved["steps"]}["method"]
    assert method["unavailable"] == []


def test_availability_judges_a_derived_answer_they_sent(guide):
    """Their own answer is applied as sent, even one no piece carries."""
    snap = "connection|magnetic,connection|magnetic|snap"
    guide = _clips_guide(guide, "connection|openforge")

    resolved = resolve(
        guide,
        {"clips": snap},
        find_candidates,
        exists=find_exists,
        facets=find_facets,
        combinations=OFFERED,
    )

    method = {s["key"]: s for s in resolved["steps"]}["method"]
    assert method["unavailable"] == ["s2w-modular", "separate-wall"]


def test_blame_judges_a_derived_default_as_the_resolution_would(guide):
    """No separate wall carries the snap default, so judging the blame
    by it would clear no answer and name nothing."""
    snap = "connection|magnetic,connection|magnetic|snap"
    guide = _clips_guide(guide, [{"value": snap}, {"value": "connection|openforge"}])
    guide["refinements"].insert(
        0,
        {
            "key": "finish",
            "role": "wall",
            "prompt": "Finish",
            "from_namespace": "texture",
            "choices": [{"tag": "texture|cave"}, {"tag": "texture|dungeon_stone"}],
        },
    )

    resolved = resolve(
        guide,
        {"method": "separate-wall", "side-locks": "on"},
        find_candidates,
        exists=find_exists,
        facets=find_facets,
        combinations=OFFERED,
    )

    finish = {r["key"]: r for r in resolved["refinements"]}["finish"]
    assert finish["unavailable"] == ["texture|cave"]
    assert finish["because"]["texture|cave"]["question"] == "side-locks"


def test_availability_still_hides_a_branch_with_nothing_in_it(guide):
    """A branch whose parts are empty whatever the clips is still dead."""
    guide = _clips_guide(guide, "connection|openforge")
    guide["refinements"][0]["role"] = "wall"
    guide["steps"][0]["options"][1]["tags"] = {"require": ["size|nonesuch"]}

    resolved = resolve(
        guide,
        {},
        find_candidates,
        exists=find_exists,
        facets=find_facets,
        combinations=OFFERED,
    )

    method = {s["key"]: s for s in resolved["steps"]}["method"]
    assert method["unavailable"] == ["separate-wall"]


def test_resolve_keeps_a_default_the_question_offers(guide):
    guide = _clips_guide(guide, "connection|openforge")

    resolved = resolve(
        guide,
        {"method": "s2w-modular"},
        find_candidates,
        facets=find_facets,
        combinations=OFFERED,
    )

    clips = {r["key"]: r for r in resolved["refinements"]}["clips"]
    assert clips["recommended"] == "connection|openforge"
    assert parts_by_role(resolved)["wall"]["blueprint"]


def test_resolve_never_moves_an_answer_the_person_sent(guide):
    """Theirs to get wrong. An answer that cannot be had is refused
    where answers are validated, not swapped for a different build."""
    guide = _clips_guide(guide, "connection|openforge")

    resolved = resolve(
        guide,
        {"method": "s2w-modular", "clips": "connection|dragonlock"},
        find_candidates,
        facets=find_facets,
        combinations=OFFERED,
    )

    clips = {r["key"]: r for r in resolved["refinements"]}["clips"]
    assert clips["selected"] == "connection|dragonlock"


def test_the_recommendation_is_one_of_the_answers_on_offer(guide):
    """Advice about this question, so it is corrected whether or not
    the question has been answered. A page that marks nothing as
    recommended, because the marked answer is not on the list, is the
    same bug wearing a different hat."""
    guide = _clips_guide(guide, "connection|openforge,connection|magnetic")

    resolved = resolve(
        guide,
        {"method": "s2w-modular", "clips": "connection|dragonlock"},
        find_candidates,
        facets=find_facets,
        combinations=OFFERED,
    )

    clips = {r["key"]: r for r in resolved["refinements"]}["clips"]
    offered = [choice["tag"] for choice in clips["choices"]]
    assert clips["recommended"] in offered
    assert clips["selected"] == "connection|dragonlock"


def _sweeping_finder(pieces):
    """A finder with the SQL's `deny_children`: every tag strictly
    beneath the parent is refused unless required or allowed."""

    def find(predicate):
        spared = set(predicate.get("require", [])) | set(predicate.get("allow", []))

        def swept(tags):
            return any(
                t.startswith(f"{parent}|") and t not in spared
                for parent in predicate.get("deny_children", [])
                for t in tags
            )

        return [
            p
            for p in pieces
            if all(r in p["tags"] for r in predicate.get("require", []))
            and not swept(p["tags"])
        ]

    return find


def _find_with_sweep(predicate):
    """`find_candidates`, plus the SQL's `deny_children` subtree sweep."""
    spared = set(predicate.get("require", [])) | set(predicate.get("allow", []))
    return [
        b
        for b in find_candidates(predicate)
        if not any(
            t.startswith(f"{parent}|") and t not in spared
            for parent in predicate.get("deny_children", [])
            for t in b["tags"]
        )
    ]


def test_a_roles_avoid_reaches_the_recommendation(guide):
    """`avoid` in the guide document, not just in `_recommend`'s signature.

    With no `prefer` and the finder ordering wall 2 first, wall 2 is the
    default — unless the role's `avoid` reaches `_recommend`, since wall
    2 carries `connection|openforge` and wall 1 carries no connection.
    """
    guide["roles"]["wall"]["prefer"] = []

    def wall_2_first(predicate):
        return sorted(_find_with_sweep(predicate), key=lambda b: b["id"] != "2")

    plain = resolve(guide, {"method": "s2w-modular"}, wall_2_first)
    assert parts_by_role(plain)["wall"]["blueprint"]["id"] == "2"

    guide["roles"]["wall"]["avoid"] = ["connection"]
    avoided = resolve(guide, {"method": "s2w-modular"}, wall_2_first)
    assert parts_by_role(avoided)["wall"]["blueprint"]["id"] == "1"


def test_avoid_keeps_a_decorated_piece_from_being_the_default():
    """A carved floor is an option, never the first answer."""
    pieces = [
        {
            "id": "knot",
            "tags": [
                "shape|floor",
                "texture|dungeon_stone",
                "decoration|celtic_knot|straight",
            ],
        },
        {"id": "plain", "tags": ["shape|floor", "texture|towne"]},
    ]
    chosen = _recommend(
        {"require": ["shape|floor"]},
        ["texture|dungeon_stone"],
        _sweeping_finder(pieces),
        ["decoration"],
    )

    # Outranks prefer: the plain towne floor beats the preferred texture.
    assert chosen["id"] == "plain"


def test_avoid_falls_back_when_every_candidate_carries_it():
    pieces = [{"id": "knot", "tags": ["shape|floor", "decoration|symbol|air"]}]
    chosen = _recommend(
        {"require": ["shape|floor"]}, [], _sweeping_finder(pieces), ["decoration"]
    )

    assert chosen["id"] == "knot"


# A corner's right wing, as the corner guide asks for it: the shape
# sweep refuses `shape|option|mirror` unless something names it.
RIGHT_WING = {
    "require": ["shape|wall"],
    "deny_children": ["shape"],
    "allow": ["shape|wall", "shape|square"],
}


def test_prefer_first_takes_the_mirror_of_a_one_bay_wing():
    """A magnetic+snap BA wall has one OpenLOCK bay, on one half.

    The two wings of an s2w corner face each other across the pillar,
    so two of the same hand put their bays on opposite sides of the
    floor's and cannot both clip. The right wing has to be the mirror
    wherever a mirror is made, even though no preference can match.
    """
    pieces = [
        {"id": "snap", "tags": ["shape|wall", "connection|magnetic|snap"]},
        {
            "id": "snap-mirror",
            "tags": ["shape|wall", "shape|option|mirror", "connection|magnetic|snap"],
        },
    ]
    find = _sweeping_finder(pieces)

    plain = _recommend(RIGHT_WING, ["size|width|2"], find)
    mirrored = _recommend(
        RIGHT_WING, ["size|width|2"], find, first=["shape|option|mirror"]
    )

    assert plain["id"] == "snap"
    assert mirrored["id"] == "snap-mirror"


def test_prefer_first_costs_nothing_where_no_mirror_is_made():
    """A plain OpenLOCK wall has bays along its whole length.

    It fits either side of the pillar, so it is made in one hand only,
    and asking for a mirror must not cost it the preferences behind
    the mirror: the right wing of a towne corner keeps the other
    broken stucco finish.
    """
    pieces = [
        {"id": "a", "tags": ["shape|wall", "size|width|2", "texture|towne|stucco-a"]},
        {"id": "b", "tags": ["shape|wall", "size|width|2", "texture|towne|stucco-b"]},
    ]
    chosen = _recommend(
        RIGHT_WING,
        ["size|width|2", "texture|towne|stucco-b"],
        _sweeping_finder(pieces),
        first=["shape|option|mirror"],
    )

    assert chosen["id"] == "b"


def test_prefer_first_outranks_avoid():
    """The piece that fits beats the piece that is merely plainer."""
    pieces = [
        {"id": "plain", "tags": ["shape|wall"]},
        {
            "id": "carved-mirror",
            "tags": ["shape|wall", "shape|option|mirror", "decoration|symbol|air"],
        },
    ]
    chosen = _recommend(
        RIGHT_WING,
        [],
        _sweeping_finder(pieces),
        ["decoration"],
        ["shape|option|mirror"],
    )

    assert chosen["id"] == "carved-mirror"


def test_a_roles_prefer_first_reaches_the_recommendation(guide):
    """`prefer_first` in the guide document, not just in `_recommend`.

    The finder orders wall 1 first, and only wall 2 carries
    `connection|openforge`.
    """
    guide["roles"]["wall"]["prefer"] = []

    def wall_1_first(predicate):
        return sorted(_find_with_sweep(predicate), key=lambda b: b["id"] != "1")

    plain = resolve(guide, {"method": "s2w-modular"}, wall_1_first)
    assert parts_by_role(plain)["wall"]["blueprint"]["id"] == "1"

    guide["roles"]["wall"]["prefer_first"] = ["connection|openforge"]
    first = resolve(guide, {"method": "s2w-modular"}, wall_1_first)
    assert parts_by_role(first)["wall"]["blueprint"]["id"] == "2"


MIRROR_GUIDE = {
    "key": "corner",
    "title": "How do I make a corner?",
    "steps": [
        {
            "key": "method",
            "prompt": "How?",
            "options": [
                {
                    "key": "only",
                    "title": "The one way",
                    "roles": {"left-wing": None, "right-wing": None},
                },
                {
                    "key": "straight",
                    "title": "Two straight walls",
                    "roles": {"left-wing": None, "right-wing": None},
                    "views": {"right-wing": "front-right"},
                },
            ],
        }
    ],
    "roles": {
        "left-wing": {
            "title": "Left wing",
            "query": {"require": ["shape|wall"], "deny": ["shape|corner|right"]},
        },
        "right-wing": {
            "title": "Right wing",
            "view": "back-left",
            "reversible_view": "back-right",
            "reversible_without": "shape|corner|right",
            "query": {"require": ["shape|wall"], "deny": ["shape|corner|left"]},
        },
    },
}

HANDED = [
    {
        "id": "l",
        "blueprint_name": "a left wing",
        "tags": ["shape|wall", "shape|corner|left"],
    },
    {
        "id": "r",
        "blueprint_name": "b right wing",
        "tags": ["shape|wall", "shape|corner|right"],
    },
]

REVERSIBLE = [
    # A corner wing with no side of its own: the same model serves
    # either hand, which is how the catalog carries a reversible wing.
    {"id": "w", "blueprint_name": "a wing", "tags": ["shape|wall", "shape|corner"]},
]


PLAIN = [
    # A straight wall: no corner tag at all, so no hand to lack.
    {"id": "p", "blueprint_name": "a plain wall", "tags": ["shape|wall"]},
]


def test_a_handed_wing_is_drawn_at_its_own_angle():
    resolved = resolve(MIRROR_GUIDE, {"method": "only"}, matching_finder(HANDED))
    parts = parts_by_role(resolved)

    assert parts["right-wing"]["blueprint"]["id"] == "r"
    assert parts["right-wing"]["view"] == "back-left"


def test_the_reversible_piece_is_turned_elsewhere():
    """It is the left wing's model, so at the right wing's own angle
    the two would draw much the same picture."""
    resolved = resolve(MIRROR_GUIDE, {"method": "only"}, matching_finder(REVERSIBLE))
    parts = parts_by_role(resolved)

    assert parts["right-wing"]["blueprint"]["id"] == "w"
    assert parts["right-wing"]["view"] == "back-right"
    # The left wing answers with the same piece and keeps its own
    # angle: only the role that asked for a hand turns what lacks one.
    assert parts["left-wing"]["blueprint"]["id"] == "w"
    assert parts["left-wing"]["view"] is None


def test_a_role_that_resolved_to_nothing_keeps_its_own_angle():
    resolved = resolve(MIRROR_GUIDE, {"method": "only"}, matching_finder([]))

    assert parts_by_role(resolved)["right-wing"]["view"] == "back-left"


def test_a_method_can_draw_a_role_from_its_own_angle():
    """The same role is a corner piece one way and a straight wall another."""
    glued = resolve(MIRROR_GUIDE, {"method": "only"}, matching_finder(HANDED))
    straight = resolve(MIRROR_GUIDE, {"method": "straight"}, matching_finder(HANDED))

    assert parts_by_role(glued)["right-wing"]["view"] == "back-left"
    assert parts_by_role(straight)["right-wing"]["view"] == "front-right"
    # A role the method says nothing about keeps its own angle.
    assert parts_by_role(straight)["left-wing"]["view"] is None


def test_a_piece_outside_the_handed_family_keeps_the_ordinary_angle():
    """A straight wall is not a turned-over corner wing.

    The role asks for a hand within `shape|corner`. A piece carrying no
    corner tag at all was never in that family, so it has no hand to
    lack and nothing to turn.
    """
    resolved = resolve(MIRROR_GUIDE, {"method": "only"}, matching_finder(PLAIN))
    parts = parts_by_role(resolved)

    assert parts["right-wing"]["blueprint"]["id"] == "p"
    assert parts["right-wing"]["view"] == "back-left"


def test_the_parts_come_back_in_the_order_the_document_asks_for():
    """JSONB loses the order the roles were written in.

    Postgres sorts object keys by length and then bytewise, so a stored
    document's role order is gone by the time the engine reads it, and
    `position` is the only thing that puts the parts back.
    """
    guide = copy.deepcopy(MIRROR_GUIDE)
    guide["roles"]["left-wing"]["position"] = 2
    guide["roles"]["right-wing"]["position"] = 1

    resolved = resolve(guide, {"method": "only"}, matching_finder(HANDED))

    assert [p["role"] for p in resolved["parts"]] == ["right-wing", "left-wing"]


def test_the_reversible_angle_outranks_the_method_s_own():
    """Both can name an angle for the same role, and they disagree.

    The method says how it builds the role; the reversible angle is
    about which piece answered. The piece wins, or a method that names
    an angle would draw the turned-over wing at the wrong one.
    """
    guide = copy.deepcopy(MIRROR_GUIDE)
    guide["steps"][0]["options"][0]["views"] = {"right-wing": "front"}

    handed = resolve(guide, {"method": "only"}, matching_finder(HANDED))
    reversible = resolve(guide, {"method": "only"}, matching_finder(REVERSIBLE))

    assert parts_by_role(handed)["right-wing"]["view"] == "front"
    assert parts_by_role(reversible)["right-wing"]["view"] == "back-right"


SLOT_GUIDE = {
    "key": "door",
    "title": "How do I make a door?",
    "steps": [
        {
            "key": "method",
            "prompt": "How?",
            "options": [
                {
                    "key": "separate",
                    "title": "Separate wall",
                    "roles": {"wall": None, "base": None},
                }
            ],
        }
    ],
    "roles": {
        "wall": {
            "title": "Door wall",
            "position": 1,
            "slots": True,
            "query": {"require": ["shape|wall", "component|door"]},
        },
        "base": {"title": "Base", "position": 2, "query": {"require": ["shape|base"]}},
    },
}


def _wall(name, *slots):
    """A door wall carrying the slots named, plus the base every wall has."""
    parts = [
        {"name": slot, "tags": {"require": [{"tag": f"interface|{slot}"}]}}
        for slot in slots
    ]
    parts.append(
        {
            "name": "base",
            "optional": True,
            "tags": {
                "constrain": [{"tag": "texture"}],
                "require": [{"tag": "shape|base"}],
            },
        }
    )
    return {
        "id": name,
        "blueprint_name": name,
        "tags": ["shape|wall", "component|door"],
        # The key the finders actually produce, via `_convert_config`.
        "blueprint_config": {"parts": parts},
    }


BASE = {"id": "b", "blueprint_name": "z base", "tags": ["shape|base"]}


def _resolved(wall):
    return parts_by_role(
        resolve(SLOT_GUIDE, {"method": "separate"}, matching_finder([wall, BASE]))
    )


def test_a_rectangular_door_wall_offers_a_door_and_a_lintel():
    parts = _resolved(_wall("a rectangular wall", "door", "lintel"))

    assert "wall.door" in parts
    assert "wall.lintel" in parts
    assert parts["wall.door"]["query"]["require"] == ["interface|door"]
    assert parts["wall.door"]["title"] == "door"


def test_an_arched_door_wall_offers_only_a_door():
    parts = _resolved(_wall("a arched wall", "door"))

    assert "wall.door" in parts
    assert "wall.lintel" not in parts


def _window_wall():
    wall = _wall("a window wall", "frame")
    wall["blueprint_config"]["parts"].insert(
        0,
        {
            "name": "shutters",
            "optional": True,
            "tags": {"require": [{"tag": "interface|shutters"}]},
        },
    )
    return wall


SHUTTERS = {"id": "s", "blueprint_name": "shutters", "tags": ["interface|shutters"]}
FRAME = {"id": "f", "blueprint_name": "frame", "tags": ["interface|frame"]}


def _window(selections=None):
    finder = matching_finder([_window_wall(), BASE, SHUTTERS, FRAME])
    selections = {"method": "separate", **(selections or {})}
    # Any md5 finds the shutters, so only the left-out guard keeps `none` unpinned.
    pinned = {**SHUTTERS, "id": "pinned shutters"}
    return parts_by_role(
        resolve(SLOT_GUIDE, selections, finder, find_pinned=lambda md5: pinned)
    )


def test_an_optional_fitting_is_recommended_where_one_exists():
    shutters = _window()["wall.shutters"]

    assert shutters["blueprint"]["id"] == "s"
    assert shutters["optional"] is True
    assert shutters["left_out"] is False


def test_an_optional_fitting_can_be_left_out():
    shutters = _window({"part.wall.shutters": "none"})["wall.shutters"]

    assert shutters["blueprint"] is None
    assert shutters["left_out"] is True
    assert shutters["pinned"] is False


def test_an_optional_fitting_can_be_picked_by_hand():
    shutters = _window({"part.wall.shutters": "abc123"})["wall.shutters"]

    assert shutters["blueprint"]["id"] == "pinned shutters"
    assert shutters["pinned"] is True
    assert shutters["left_out"] is False


def test_a_fitting_the_wall_needs_cannot_be_left_out():
    frame = _window({"part.wall.frame": "none"})["wall.frame"]

    assert frame["optional"] is False
    assert frame["left_out"] is False
    assert frame["blueprint"] is not None


def _choice(tag):
    return {"tag": tag}


def test_the_nearest_offered_answer_keeps_what_it_can_of_the_default():
    """A 1x1 base holds one lock on its face, so the combination the
    document asks for is not among the answers the build can carry."""
    wanted = "connection|magnetic,connection|openlock,connection|openlock|topless"
    offered = [
        _choice("connection|dragonlock"),
        _choice("connection|magnetic"),
        _choice("connection|openlock"),
        _choice("connection|openlock,connection|openlock|topless"),
    ]

    assert (
        _closest_offered(wanted, offered)
        == "connection|openlock,connection|openlock|topless"
    )


def test_a_tie_goes_to_the_answer_derived_first():
    wanted = "a,b"
    offered = [_choice("a,z"), _choice("b,z")]

    assert _closest_offered(wanted, offered) == "a,z"


def test_an_answer_sharing_nothing_is_still_better_than_none():
    """Never unanswered: the guide promises a complete build on the
    first screen, so a question with answers gets one of them."""
    assert _closest_offered("x", [_choice("y"), _choice("z")]) == "y"


def test_an_offered_default_is_left_alone():
    derived = {"clips": [_choice("a"), _choice("b")]}

    assert _unofferable({"clips": "a"}, {}, derived) == {}


def test_an_unofferable_default_is_replaced():
    derived = {"clips": [_choice("a,b"), _choice("c")]}

    assert _unofferable({"clips": "a,z"}, {}, derived) == {"clips": "a,b"}


def test_the_first_offered_fallback_wins_over_the_nearest():
    derived = {"clips": [_choice("a,b"), _choice("c"), _choice("d")]}
    fallbacks = {"clips": ["a,z", "d", "c"]}

    assert _unofferable({"clips": "a,z"}, {}, derived, fallbacks) == {"clips": "d"}


def test_with_no_fallback_offered_the_nearest_still_wins():
    derived = {"clips": [_choice("a,b"), _choice("c")]}

    assert _unofferable({"clips": "a,z"}, {}, derived, {"clips": ["x"]}) == {
        "clips": "a,b"
    }


def test_a_fallback_clause_whose_when_fails_is_not_offered(guide):
    guide["refinements"][0] = {
        "key": "clips",
        "role": "*",
        "prompt": "Clips?",
        "from_combination": "connection",
        "default": [
            {"value": "a"},
            {"when": {"selected": {"method": ["nonesuch"]}}, "value": "b"},
            {"value": "c"},
        ],
    }

    sent = {"method": "s2w-modular"}
    assert _fallbacks(guide, sent, sent) == {"clips": ["a", "c"]}


def test_an_answer_to_an_unreached_question_holds_no_fallback(guide):
    """A stale answer left in a shared URL must not satisfy a clause the
    branch never reached, just as it does not satisfy the default."""
    guide["steps"][1]["when"] = {"selected": {"method": ["separate-wall"]}}
    guide["refinements"][0] = {
        "key": "clips",
        "role": "*",
        "prompt": "Clips?",
        "from_combination": "connection",
        "default": [
            {"when": {"selected": {"size": ["two"]}}, "value": "a"},
            {"value": "c"},
        ],
    }

    assumed = {"method": "s2w-modular", "size": "two"}
    assert _fallbacks(guide, assumed, assumed) == {"clips": ["c"]}


def test_the_marked_recommendation_falls_back_too(guide):
    """Once the person has answered, the page still marks a recommended
    answer, and it has to be the fallback rather than the nearest."""
    snap = "connection|magnetic,connection|openlock,connection|openlock|unsupported"
    plain = "connection|openlock"
    unsupported = "connection|openlock,connection|openlock|unsupported"
    guide = _clips_guide(guide, [{"value": snap}, {"value": plain}])

    resolved = resolve(
        guide,
        {"method": "s2w-modular", "clips": unsupported},
        find_candidates,
        facets=find_facets,
        combinations=_offering(plain, unsupported),
    )

    clips = {r["key"]: r for r in resolved["refinements"]}["clips"]
    assert clips["selected"] == unsupported
    assert clips["recommended"] == plain


def test_what_the_person_actually_answered_is_never_moved():
    """Their answer is theirs. An answer that cannot be had is refused
    where answers are validated, not quietly swapped for another."""
    derived = {"clips": [_choice("a"), _choice("b")]}

    assert _unofferable({"clips": "z"}, {"clips": "z"}, derived) == {}


def test_a_question_deriving_nothing_keeps_its_default():
    """A derivation comes back empty when the parts it applies to match
    nothing, which is not a reason to throw the default away."""
    assert _unofferable({"clips": "a"}, {}, {"clips": []}) == {}


def test_a_wide_door_wall_offers_a_leaf_for_each_side():
    """A double door is two standard leaves, so the wall carries a slot
    per side and the hyphen in the name survives into the role."""
    parts = _resolved(_wall("a wide wall", "door-left", "door-right"))

    assert "wall.door-left" in parts
    assert "wall.door-right" in parts
    assert "wall.door" not in parts
    assert parts["wall.door-left"]["query"]["require"] == ["interface|door-left"]
    assert parts["wall.door-right"]["query"]["require"] == ["interface|door-right"]


def test_a_wall_with_the_door_moulded_in_offers_no_fitting():
    """The slots a part carries decide, so a wall with none adds none."""
    parts = _resolved(_wall("a built in wall"))

    assert not [name for name in parts if name.startswith("wall.")]


def test_the_base_slot_is_not_a_fitting():
    """Every wall carries one, the guide names it as a role of its own,
    and it is the slot that uses `constrain`, which guides do not read."""
    parts = _resolved(_wall("a rectangular wall", "door", "lintel"))

    assert "wall.base" not in parts
    assert "base" in parts


def test_a_selector_sits_with_the_part_that_brought_it():
    resolved = resolve(
        SLOT_GUIDE,
        {"method": "separate"},
        matching_finder([_wall("a rectangular wall", "door", "lintel"), BASE]),
    )

    assert [p["role"] for p in resolved["parts"]] == [
        "wall",
        "wall.door",
        "wall.lintel",
        "base",
    ]


def test_a_selector_sits_with_its_part_when_nothing_else_orders_them():
    """The position the selector inherits is not what puts it there.

    With positions, a selector sorts beside its owner whatever order
    it was added in, so a guide that gives none is the case that can
    tell the two apart: here only the order the roles were put in play
    decides, and the selector has to land behind the part that brought
    it rather than at the end.
    """
    guide = copy.deepcopy(SLOT_GUIDE)
    for role in guide["roles"].values():
        del role["position"]

    resolved = resolve(
        guide,
        {"method": "separate"},
        matching_finder([_wall("a rectangular wall", "door", "lintel"), BASE]),
    )

    assert [p["role"] for p in resolved["parts"]] == [
        "wall",
        "wall.door",
        "wall.lintel",
        "base",
    ]


def test_each_selector_sits_behind_its_own_part():
    """Two parts each bring their own, so the place one selector goes
    is not the place the other does."""
    guide = copy.deepcopy(SLOT_GUIDE)
    del guide["roles"]["wall"]["position"]
    del guide["roles"]["base"]["position"]
    guide["roles"]["floor"] = {
        "title": "Floor",
        "slots": True,
        "query": {"require": ["shape|floor"]},
    }
    guide["steps"][0]["options"][0]["roles"] = {
        "wall": None,
        "floor": None,
        "base": None,
    }
    floor = {
        "id": "f",
        "blueprint_name": "a floor",
        "tags": ["shape|floor"],
        "blueprint_config": {
            "parts": [
                {"name": "gate", "tags": {"require": [{"tag": "interface|gate"}]}}
            ]
        },
    }

    resolved = resolve(
        guide,
        {"method": "separate"},
        matching_finder([_wall("a rectangular wall", "door", "lintel"), floor, BASE]),
    )

    assert [p["role"] for p in resolved["parts"]] == [
        "wall",
        "wall.door",
        "wall.lintel",
        "floor",
        "floor.gate",
        "base",
    ]


def test_a_name_says_whether_a_role_is_a_fitting():
    """`isFitting` in `guide-service.ts` is this test, and the page's
    answer and this one have to match."""
    assert _is_fitting("wall.door")
    assert not _is_fitting("wall-base")


def test_a_fitting_leans_the_way_its_owner_says():
    """A slot says what fits, never which of those to recommend.

    A doorway takes any door of its shape, and the catalog carves
    those in several materials, so without the owner saying so the
    recommendation is whichever sorts first.
    """
    guide = copy.deepcopy(SLOT_GUIDE)
    guide["roles"]["wall"]["slot_prefer"] = ["texture|wood"]
    tudor = {
        "id": "t",
        "blueprint_name": "a tudor door",
        "tags": ["interface|door", "texture|tudor"],
    }
    wooden = {
        "id": "w",
        "blueprint_name": "z wooden door",
        "tags": ["interface|door", "texture|wood"],
    }

    parts = parts_by_role(
        resolve(
            guide,
            {"method": "separate"},
            matching_finder([_wall("a wall", "door"), BASE, tudor, wooden]),
        )
    )

    assert parts["wall.door"]["blueprint"]["blueprint_name"] == "z wooden door", (
        "the tudor door sorts first, so a preference is the only thing "
        "that could have chosen the wooden one"
    )


def _door(name, *tags):
    return {"id": name, "blueprint_name": name, "tags": ["interface|door", *tags]}


def test_a_fitting_still_takes_what_fits_when_no_preference_matches():
    """A preference ranks the candidates; it never filters them.

    Read as a requirement instead, a doorway whose doors are all the
    wrong material would come back with no door at all rather than
    with the one that fits.
    """
    guide = copy.deepcopy(SLOT_GUIDE)
    guide["roles"]["wall"]["slot_prefer"] = ["texture|wood"]

    parts = parts_by_role(
        resolve(
            guide,
            {"method": "separate"},
            matching_finder(
                [_wall("a wall", "door"), BASE, _door("a tudor door", "texture|tudor")]
            ),
        )
    )

    assert parts["wall.door"]["blueprint"]["blueprint_name"] == "a tudor door"


def test_a_fitting_narrows_by_every_preference_it_can_satisfy():
    """And every fitting the part brought, not only the first of them."""
    guide = copy.deepcopy(SLOT_GUIDE)
    guide["roles"]["wall"]["slot_prefer"] = ["texture|wood", "build|braced"]

    def pair(kind):
        return [
            _door(f"a plain wooden {kind}", "texture|wood"),
            _door(f"z braced wooden {kind}", "texture|wood", "build|braced"),
        ]

    catalog = [_wall("a wall", "door", "lintel"), BASE]
    for kind in ("door", "lintel"):
        for part in pair(kind):
            part["tags"] = [f"interface|{kind}", *part["tags"][1:]]
            catalog.append(part)

    parts = parts_by_role(
        resolve(guide, {"method": "separate"}, matching_finder(catalog))
    )

    for kind in ("door", "lintel"):
        name = parts[f"wall.{kind}"]["blueprint"]["blueprint_name"]
        assert name == f"z braced wooden {kind}", (
            f"the plain {kind} sorts first, so only the second preference "
            f"could have chosen the braced one, and it has to reach every "
            f"fitting rather than the first"
        )


def test_a_fitting_drops_its_preferences_from_the_end():
    """Which is why the order matters, and why the broad term goes
    first: no candidate here carries both, so the last term is let go
    and the first still decides."""
    guide = copy.deepcopy(SLOT_GUIDE)
    guide["roles"]["wall"]["slot_prefer"] = ["texture|wood", "build|braced"]

    catalog = [
        _wall("a wall", "door"),
        BASE,
        _door("a braced door", "build|braced"),
        _door("z wooden door", "texture|wood"),
    ]

    parts = parts_by_role(
        resolve(guide, {"method": "separate"}, matching_finder(catalog))
    )

    assert parts["wall.door"]["blueprint"]["blueprint_name"] == "z wooden door", (
        "the braced door sorts first and satisfies the second term, so "
        "anything but the wooden one means the terms were not dropped "
        "from the end"
    )


def test_a_fitting_takes_the_first_candidate_when_its_owner_says_nothing():
    """The premise of the test above: without `slot_prefer` the order
    is the catalog's, so the preference is what does the work."""
    tudor = {
        "id": "t",
        "blueprint_name": "a tudor door",
        "tags": ["interface|door", "texture|tudor"],
    }
    wooden = {
        "id": "w",
        "blueprint_name": "z wooden door",
        "tags": ["interface|door", "texture|wood"],
    }

    parts = parts_by_role(
        resolve(
            SLOT_GUIDE,
            {"method": "separate"},
            matching_finder([_wall("a wall", "door"), BASE, tudor, wooden]),
        )
    )

    assert parts["wall.door"]["blueprint"]["blueprint_name"] == "a tudor door"


def test_a_fitting_is_offered_no_chip_for_a_tag_it_never_had():
    """The catalog dialog peels tags off the part's own query, so a
    chip for a tag the fitting was never asked removes nothing."""
    guide = copy.deepcopy(SLOT_GUIDE)
    guide["steps"].append(
        {
            "key": "size",
            "prompt": "How wide?",
            "browsable": True,
            "options": [{"key": "2", "title": "2x2", "tags": {"require": ["size|2"]}}],
        }
    )
    # Both arms: the chips come from the chosen options and from the
    # answered refinements, and each reaches a role by its own test.
    guide["refinements"] = [
        {
            "key": "texture",
            "role": "*",
            "prompt": "Which texture?",
            "browsable": True,
            "from_namespace": "texture",
        }
    ]
    wall = _wall("a rectangular wall", "door")
    wall["tags"] += ["size|2", "texture|dungeon_stone"]

    parts = parts_by_role(
        resolve(
            guide,
            {
                "method": "separate",
                "size": "2",
                "texture": "texture|dungeon_stone",
            },
            matching_finder([wall, BASE]),
        )
    )

    assert parts["wall"]["relaxable"] == ["size|2", "texture|dungeon_stone"]
    assert parts["wall.door"]["relaxable"] == []


def test_a_role_that_does_not_ask_for_its_slots_derives_none():
    guide = copy.deepcopy(SLOT_GUIDE)
    del guide["roles"]["wall"]["slots"]

    parts = parts_by_role(
        resolve(
            guide,
            {"method": "separate"},
            matching_finder([_wall("a rectangular wall", "door", "lintel"), BASE]),
        )
    )

    assert not [name for name in parts if name.startswith("wall.")]


def test_a_selector_names_the_part_that_brought_it_as_its_owner():
    """`under` is what piles the selector with its part in the list."""
    parts = _resolved(_wall("a rectangular wall", "door", "lintel"))

    assert parts["wall.door"]["under"] == "wall"
    assert parts["wall.lintel"]["under"] == "wall"


def test_a_slot_named_in_prose_becomes_a_key_a_url_can_carry():
    parts = _resolved(_wall("a rectangular wall", "grate (right)"))

    assert "wall.grate-right" in parts
    assert parts["wall.grate-right"]["title"] == "grate (right)"


def test_two_slots_whose_names_collapse_alike_offer_one_selector():
    """Both would pin to `part.wall.grate-right`, which names one part."""
    parts = _resolved(_wall("a wall", "grate (right)", "grate right"))

    assert [name for name in parts if name.startswith("wall.")] == ["wall.grate-right"]


def test_a_slot_whose_name_carries_no_key_offers_no_selector():
    """`part.wall.` is a pin the engine cannot answer, so nothing
    should ever hand someone a link holding one."""
    parts = _resolved(_wall("a wall", "()"))

    assert not [name for name in parts if name.startswith("wall.")]


def test_a_role_that_resolves_to_nothing_offers_no_selector():
    parts = parts_by_role(
        resolve(SLOT_GUIDE, {"method": "separate"}, matching_finder([BASE]))
    )

    assert not [name for name in parts if name.startswith("wall.")]


def test_a_fitting_is_not_asked_the_width_the_build_was_asked():
    """An option with no roles narrows every role in play, which would
    reach a fitting the question was never about."""
    guide = copy.deepcopy(SLOT_GUIDE)
    guide["steps"].append(
        {
            "key": "size",
            "prompt": "How wide?",
            "options": [{"key": "2", "title": "2x2", "tags": {"require": ["size|2"]}}],
        }
    )

    wall = _wall("a rectangular wall", "door")
    wall["tags"].append("size|2")

    parts = parts_by_role(
        resolve(
            guide,
            {"method": "separate", "size": "2"},
            matching_finder([wall, BASE]),
        )
    )

    assert parts["wall"]["query"]["require"] == [
        "shape|wall",
        "component|door",
        "size|2",
    ]
    assert parts["wall.door"]["query"]["require"] == ["interface|door"]


def test_a_fitting_is_not_asked_the_texture_the_build_was_asked():
    """A refinement reaching every role would ask a wooden door for
    the wall's stone."""
    guide = copy.deepcopy(SLOT_GUIDE)
    guide["refinements"] = [
        {
            "key": "texture",
            "role": "*",
            "prompt": "Which texture?",
            "from_namespace": "texture",
        }
    ]

    wall = _wall("a rectangular wall", "door")
    wall["tags"].append("texture|dungeon_stone")

    parts = parts_by_role(
        resolve(
            guide,
            {"method": "separate", "texture": "texture|dungeon_stone"},
            matching_finder([wall, BASE]),
        )
    )

    assert "texture|dungeon_stone" in parts["wall"]["query"]["require"]
    assert parts["wall.door"]["query"]["require"] == ["interface|door"]


def test_a_slot_pin_is_a_selection_the_guide_recognises():
    """Rejecting it would answer 400 to a shared link naming a door."""
    handpicked = {
        "id": "h",
        "blueprint_name": "a handpicked door",
        "tags": ["interface|door"],
    }

    parts = parts_by_role(
        resolve(
            SLOT_GUIDE,
            {"method": "separate", "part.wall.door": "a" * 32},
            matching_finder([_wall("a rectangular wall", "door"), BASE, handpicked]),
            find_pinned=lambda md5: handpicked,
        )
    )

    assert parts["wall.door"]["blueprint"]["blueprint_name"] == "a handpicked door"


def test_a_pin_on_a_role_that_offers_no_slots_is_still_refused():
    with pytest.raises(GuideSelectionError) as excinfo:
        resolve(
            SLOT_GUIDE,
            {"method": "separate", "part.base.handle": "a" * 32},
            matching_finder([_wall("a arched wall", "door"), BASE]),
        )

    assert "part.base.handle" in str(excinfo.value)


def _locks_default(guide, on_tags):
    """Side locks defaulted on, falling back to off."""
    locks = guide["refinements"][1]
    locks["on_tags"] = on_tags
    locks["default"] = [{"value": "on"}, {"value": "off"}]
    guide["steps"][1]["when"] = {"selected": {"method": ["nonesuch"]}}
    return guide


def test_a_toggle_default_that_empties_a_part_falls_back(guide):
    """A wall-lock base where the size has one, the magnetic base
    where it has none."""
    guide = _locks_default(guide, {"require": ["connection|side|nonesuch"]})

    resolved = resolve(
        guide,
        {"method": "separate-wall", "texture": "texture|dungeon_stone"},
        find_candidates,
    )

    locks = {r["key"]: r for r in resolved["refinements"]}["side-locks"]
    assert locks["recommended"] == "off"
    assert parts_by_role(resolved)["wall"]["blueprint"]["id"] == "6"


def test_a_toggle_default_that_holds_is_kept(guide):
    guide = _locks_default(guide, {"require": ["connection|side|openlock"]})

    resolved = resolve(
        guide,
        {"method": "separate-wall", "texture": "texture|dungeon_stone"},
        find_candidates,
    )

    locks = {r["key"]: r for r in resolved["refinements"]}["side-locks"]
    assert locks["recommended"] == "on"
    assert parts_by_role(resolved)["wall"]["blueprint"]["id"] == "5"


def test_a_toggle_answer_they_sent_is_not_swapped(guide):
    guide = _locks_default(guide, {"require": ["connection|side|nonesuch"]})

    resolved = resolve(
        guide, {"method": "separate-wall", "side-locks": "on"}, find_candidates
    )

    assert parts_by_role(resolved)["wall"]["blueprint"] is None


def test_availability_judges_a_toggle_default_as_the_resolution_would(guide):
    """The 2x1 floor in miniature: no wall-lock base at that size, so
    the default falls back, and the branch must not be hidden for it."""
    guide = _locks_default(guide, {"require": ["connection|side|nonesuch"]})
    del guide["refinements"][1]["off_tags"]

    resolved = resolve(guide, {}, find_candidates, exists=find_exists)

    method = {s["key"]: s for s in resolved["steps"]}["method"]
    assert method["unavailable"] == []


def test_a_toggle_default_is_kept_when_something_else_emptied_the_part(guide):
    guide = _locks_default(guide, {"require": ["connection|side|openlock"]})

    resolved = resolve(
        guide,
        {"method": "separate-wall", "texture": "texture|nonesuch"},
        find_candidates,
    )

    locks = {r["key"]: r for r in resolved["refinements"]}["side-locks"]
    assert locks["recommended"] == "on"


def test_a_toggle_default_with_nothing_to_fall_back_to_is_kept(guide):
    guide = _locks_default(guide, {"require": ["connection|side|nonesuch"]})
    guide["refinements"][1]["default"] = "on"

    resolved = resolve(
        guide,
        {"method": "separate-wall", "texture": "texture|dungeon_stone"},
        find_candidates,
    )

    locks = {r["key"]: r for r in resolved["refinements"]}["side-locks"]
    assert locks["recommended"] == "on"
    assert parts_by_role(resolved)["wall"]["blueprint"] is None
    # The resolution keeps it, so the sweep must not leave it out.
    unasked = resolve(guide, {}, find_candidates, exists=find_exists)
    method = {s["key"]: s for s in unasked["steps"]}["method"]
    assert "separate-wall" in method["unavailable"]


def test_a_toggle_default_falls_back_for_the_part_it_can_fill(guide):
    """The floor is empty for the texture's sake and the wall for the
    toggle's; the fallback mends the wall, so it is the better advice."""
    guide = _locks_default(guide, {"require": ["connection|side|nonesuch"]})
    guide["refinements"][1]["role"] = "*"

    resolved = resolve(
        guide,
        {"method": "separate-wall", "texture": "texture|dungeon_stone"},
        find_candidates,
    )

    locks = {r["key"]: r for r in resolved["refinements"]}["side-locks"]
    assert locks["recommended"] == "off"
    assert parts_by_role(resolved)["floor"]["blueprint"] is None


def test_a_toggle_default_is_kept_when_the_fallback_only_moves_the_gap(guide):
    """On fills the wall and empties the floor; off the other way round."""
    guide = _locks_default(guide, {"require": ["shape|wall"]})
    locks = guide["refinements"][1]
    locks["role"] = "*"
    locks["off_tags"] = {"require": ["shape|floor"]}

    resolved = resolve(
        guide,
        {"method": "separate-wall", "texture": "texture|cave"},
        find_candidates,
    )

    locks = {r["key"]: r for r in resolved["refinements"]}["side-locks"]
    assert locks["recommended"] == "on"


def test_a_toggle_default_is_kept_when_the_fallback_empties_more(guide):
    """On empties only the floor; off empties the wall too."""
    guide = _locks_default(guide, {"require": ["shape|wall"]})
    locks = guide["refinements"][1]
    locks["role"] = "*"
    locks["off_tags"] = {"require": ["connection|side|nonesuch"]}

    resolved = resolve(
        guide,
        {"method": "separate-wall", "texture": "texture|dungeon_stone"},
        find_candidates,
    )

    locks = {r["key"]: r for r in resolved["refinements"]}["side-locks"]
    assert locks["recommended"] == "on"


def test_a_toggle_falls_back_to_a_wall_whose_fittings_are_missing():
    """The fittings arrive with the wall the fallback finds, and are not
    the toggle's to count."""
    guide = copy.deepcopy(SLOT_GUIDE)
    guide["refinements"] = [
        {
            "key": "locks",
            "role": "wall",
            "prompt": "Wall locks?",
            "on_tags": {"require": ["connection|nonesuch"]},
            "default": [{"value": "on"}, {"value": "off"}],
        }
    ]
    wall = _wall("a rectangular wall", "door", "lintel")

    resolved = resolve(guide, {"method": "separate"}, matching_finder([wall, BASE]))

    locks = {r["key"]: r for r in resolved["refinements"]}["locks"]
    assert locks["recommended"] == "off"
    assert parts_by_role(resolved)["wall.door"]["blueprint"] is None
