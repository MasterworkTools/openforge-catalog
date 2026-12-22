import copy
import importlib.resources as impresources
import re
from pathlib import Path

import pytest
import yaml

import openforge.db.fixtures.guides as guide_fixtures
from openforge.guides.validation import (
    reject_bad_recommendations,
    validate_guide_document,
)

WALL_GUIDE = {
    "key": "wall",
    "title": "How do I make a wall?",
    "summary": "Three ways, and the difference is where the wall meets the floor.",
    "steps": [
        {
            "key": "method",
            "prompt": "How do you want to build it?",
            "options": [
                {
                    "key": "s2w-modular",
                    "title": "Modular (s2w)",
                    "blurb": "Wall, floor and base print separately.",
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
        }
    ],
    "roles": {
        "wall": {
            "title": "Wall",
            "query": {"require": ["shape|wall"], "deny": ["shape|base"]},
            "prefer": ["connection|openforge"],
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
            "when": {"selected": {"method": ["s2w-modular", "separate-wall"]}},
            "on_tags": {"require": ["connection|side|openlock"]},
            "off_tags": {"deny": ["connection|side|openlock"]},
        },
    ],
}


@pytest.fixture
def guide():
    """A sound guide, for tests to break one way at a time."""
    return copy.deepcopy(WALL_GUIDE)


def test_a_sound_guide_validates_and_comes_back_unchanged(guide):
    """Callers use the document they passed in, so it must survive.

    The loader validates and then writes its own `data`, which is the
    same object; anything this function did to the document on the way
    through would land in the database unnoticed.
    """
    before = copy.deepcopy(guide)

    result = validate_guide_document(guide)

    assert result is guide
    assert result == before


def test_schema_error_names_the_offending_step(guide):
    del guide["steps"][0]["options"][0]["title"]

    with pytest.raises(ValueError) as excinfo:
        validate_guide_document(guide)

    assert "step 'method'" in str(excinfo.value)
    assert "option 's2w-modular'" in str(excinfo.value)
    # And which guide. Two functions embed the guide name in a message
    # independently — `_validate_shape`, which raises this one, and
    # `_raise_invalid`, which raises the cross-reference and
    # recommendation ones. Neither calls the other, so pinning this
    # message says nothing about that one; it is pinned separately in
    # `test_a_malformed_default_clause_names_the_guide_rather_than_crashing`.
    assert "guide 'wall'" in str(excinfo.value)


@pytest.mark.parametrize(
    "questions, singular",
    [("steps", "step"), ("refinements", "refinement")],
)
def test_a_question_may_not_take_the_page_s_own_query_key(guide, questions, singular):
    """`guide` is the page's query key, not a question's.

    The page's URL is `?guide=<key>&<question>=<answer>`, so a question
    named `guide` is handed the guide's own key as its answer on first
    load and the resolve call 400s before anything renders — the guide
    cannot be opened at all, and "Start this guide over" links to the
    same parameter that broke it. Nothing downstream can fix that, so it
    is refused at authoring time.
    """
    guide[questions][0]["key"] = "guide"

    with pytest.raises(ValueError) as excinfo:
        validate_guide_document(guide)

    assert f"{singular} 'guide'" in str(excinfo.value)
    # And which guide: this comes out of `_validate_shape`, which embeds
    # the name itself rather than going through `_raise_invalid`.
    assert "guide 'wall'" in str(excinfo.value)


def test_an_option_may_still_be_named_guide(guide):
    """The constraint is on question keys only, and stops there.

    An option key is an answer, not a query key — `?method=guide` is
    fine — and a role reaches the URL as `part.guide`, whose dot no
    url_key can spell. Pinning that here so the `guide` ban is not
    widened to every key in the document by someone reading only the
    test above.
    """
    guide["steps"][0]["options"][0]["key"] = "guide"
    guide["refinements"][1]["when"] = {"selected": {"method": ["guide"]}}
    guide["roles"]["guide"] = {"title": "Guide", "query": {"require": ["shape|wall"]}}
    guide["steps"][0]["options"][0]["roles"]["guide"] = None

    assert validate_guide_document(guide) is guide


def test_schema_error_names_the_offending_role(guide):
    guide["roles"]["wall"]["query"] = {}

    with pytest.raises(ValueError) as excinfo:
        validate_guide_document(guide)

    assert "role 'wall'" in str(excinfo.value)


def test_an_answer_picture_is_an_absolute_url(guide):
    option = guide["steps"][0]["options"][0]
    option["image"] = "https://objects.openforge.tools/guides/s2w.webp"
    assert validate_guide_document(guide) is guide

    for image in [
        "sets/dungeon_stone.s2w.wall.1.png",
        "http://objects.openforge.tools/guides/s2w.webp",
    ]:
        option["image"] = image
        with pytest.raises(ValueError):
            validate_guide_document(guide)


def test_a_refinement_is_a_namespace_pick_or_a_toggle_not_both(guide):
    guide["refinements"][0]["on_tags"] = {"require": ["texture|cave"]}

    with pytest.raises(ValueError) as excinfo:
        validate_guide_document(guide)

    assert "refinement 'texture'" in str(excinfo.value)


def test_an_option_may_not_name_a_role_that_does_not_exist(guide):
    guide["steps"][0]["options"][0]["roles"] = {"floor": None, "plinth": None}

    with pytest.raises(ValueError) as excinfo:
        validate_guide_document(guide)

    assert "unknown role 'plinth'" in str(excinfo.value)
    assert "option 's2w-modular'" in str(excinfo.value)


def test_an_option_may_not_draw_a_role_that_does_not_exist(guide):
    """A `views` typo drew nothing and said nothing.

    The same typo in `roles` was already refused, so the two halves of
    an option disagreed about whether a misspelt role was an error.
    """
    guide["steps"][0]["options"][0]["views"] = {"plinth": "back-left"}

    with pytest.raises(ValueError) as excinfo:
        validate_guide_document(guide)

    assert "`views` names unknown role 'plinth'" in str(excinfo.value)
    assert "option 's2w-modular'" in str(excinfo.value)


def test_an_option_may_draw_a_role_another_step_puts_in_play(guide):
    """`views` is not scoped to the option's own roles.

    A method names what it builds; a later step can add a base to it,
    and the method may still say which way round that base is drawn.
    The separate wall option is the one that shows this: `base` is a
    role of the guide but not one of that option's own, so scoping the
    check to an option's `roles` would refuse it.
    """
    separate_wall = guide["steps"][0]["options"][1]
    assert "base" not in separate_wall["roles"]
    separate_wall["views"] = {"base": "front-right"}

    assert validate_guide_document(guide) is guide


def test_an_angle_for_the_reversible_piece_needs_the_tag_that_finds_it(guide):
    """One without the other is inert: the angle says how to draw the
    reversible piece and the tag is what decides which piece that is."""
    guide["roles"]["wall"]["reversible_view"] = "back-right"

    with pytest.raises(ValueError) as excinfo:
        validate_guide_document(guide)

    assert "reversible_without" in str(excinfo.value)


def test_a_preference_for_fittings_needs_a_role_that_offers_them(guide):
    """One without the other is inert: the preference ranks the roles
    a slot brings, and only `slots` makes a role bring any."""
    guide["roles"]["wall"]["slot_prefer"] = ["texture|wood"]

    with pytest.raises(ValueError) as excinfo:
        validate_guide_document(guide)

    assert "slots" in str(excinfo.value)


def test_a_preference_for_fittings_is_a_list_of_tags(guide):
    """Same shape as `prefer`, because it becomes one."""
    guide["roles"]["wall"]["slots"] = True

    guide["roles"]["wall"]["slot_prefer"] = "texture|wood"
    with pytest.raises(ValueError, match="not of type 'array'"):
        validate_guide_document(guide)

    guide["roles"]["wall"]["slot_prefer"] = []
    with pytest.raises(ValueError, match="should be non-empty"):
        validate_guide_document(guide)

    guide["roles"]["wall"]["slot_prefer"] = ["texture|wood|"]
    with pytest.raises(ValueError, match="does not match"):
        validate_guide_document(guide)

    # Capped for the same reason `prefer` is: each term costs a query
    # when it has to be dropped.
    guide["roles"]["wall"]["slot_prefer"] = [f"texture|t{n}" for n in range(9)]
    with pytest.raises(ValueError, match="too long"):
        validate_guide_document(guide)

    guide["roles"]["wall"]["slot_prefer"] = ["texture|wood"]
    assert validate_guide_document(guide) is guide


def test_a_role_may_not_sit_under_a_role_that_does_not_exist(guide):
    guide["roles"]["base"]["under"] = "terrace"

    with pytest.raises(ValueError) as excinfo:
        validate_guide_document(guide)

    assert "role 'base'" in str(excinfo.value)
    assert "terrace" in str(excinfo.value)


def test_a_refinement_may_not_name_a_role_that_does_not_exist(guide):
    guide["refinements"][1]["role"] = "parapet"

    with pytest.raises(ValueError) as excinfo:
        validate_guide_document(guide)

    assert "refinement 'side-locks'" in str(excinfo.value)
    assert "parapet" in str(excinfo.value)


def test_a_refinement_role_may_be_the_wildcard(guide):
    guide["refinements"][1]["role"] = "*"

    assert validate_guide_document(guide) is guide


def test_when_may_not_name_a_step_that_does_not_exist(guide):
    guide["refinements"][1]["when"] = {"selected": {"approach": ["a"]}}

    with pytest.raises(ValueError) as excinfo:
        validate_guide_document(guide)

    assert "unknown step 'approach'" in str(excinfo.value)


def test_when_may_not_name_an_option_the_step_does_not_offer(guide):
    guide["refinements"][1]["when"] = {"selected": {"method": ["wall-on-tile"]}}

    with pytest.raises(ValueError) as excinfo:
        validate_guide_document(guide)

    assert "unknown option 'wall-on-tile'" in str(excinfo.value)


def test_a_step_may_not_depend_on_a_later_step(guide):
    guide["steps"].append(
        {
            "key": "finish",
            "prompt": "Finish?",
            "options": [{"key": "plain", "title": "Plain", "roles": {"wall": None}}],
        }
    )
    guide["steps"][0]["when"] = {"selected": {"finish": ["plain"]}}

    with pytest.raises(ValueError) as excinfo:
        validate_guide_document(guide)

    assert "step 'method'" in str(excinfo.value)
    assert "does not come before it" in str(excinfo.value)


def test_duplicate_step_keys_are_rejected(guide):
    guide["steps"].append(copy.deepcopy(guide["steps"][0]))

    with pytest.raises(ValueError) as excinfo:
        validate_guide_document(guide)

    assert "duplicate step key 'method'" in str(excinfo.value)


def test_duplicate_option_keys_within_a_step_are_rejected(guide):
    options = guide["steps"][0]["options"]
    options.append(copy.deepcopy(options[0]))

    with pytest.raises(ValueError) as excinfo:
        validate_guide_document(guide)

    assert "duplicate option in step 'method' key 's2w-modular'" in str(excinfo.value)


def test_every_problem_is_reported_not_just_the_first(guide):
    guide["steps"][0]["options"][0]["roles"] = {"plinth": None}
    guide["refinements"][1]["role"] = "parapet"

    with pytest.raises(ValueError) as excinfo:
        validate_guide_document(guide)

    assert "plinth" in str(excinfo.value)
    assert "parapet" in str(excinfo.value)


def test_a_guide_key_must_be_url_safe(guide):
    guide["key"] = "How To Wall"

    with pytest.raises(ValueError) as excinfo:
        validate_guide_document(guide)

    assert "How To Wall" in str(excinfo.value) or "pattern" in str(excinfo.value)


def test_guides_do_not_use_constrain(guide):
    guide["roles"]["base"]["query"]["constrain"] = ["size|width"]

    with pytest.raises(ValueError) as excinfo:
        validate_guide_document(guide)

    assert "role 'base'" in str(excinfo.value)


def test_the_design_documents_example_guide_is_a_valid_guide():
    """The sketch in the design doc is what people will copy from.

    A reviewer caught it referring to an option key that had been
    renamed, which the loader would reject; this keeps the example and
    the validator honest about each other.
    """
    doc = Path("docs/design/guided-builds.md")
    if not doc.exists():
        pytest.skip("design document not in this checkout")
    block = re.search(r"```yaml\n(.*?)```", doc.read_text(), re.S)
    assert block, "the design document no longer contains a guide example"

    validate_guide_document(yaml.safe_load(block.group(1)))


def test_every_shipped_guide_fixture_is_a_valid_guide():
    """The guides that actually ship, not just the doc's example.

    Nothing validated them. Every other test in this file builds a
    document by hand, and the loader is the only thing that would have
    caught a malformed fixture — at load time, on someone's machine.
    The wall guide is 850 lines and uses every term the format has, so
    it is the one most able to drift away from the schema.
    """
    # Located as a package resource, not by a path relative to the
    # working directory. The first version of this globbed
    # `openforge/db/fixtures/guides` and skipped on an empty result,
    # so run from anywhere but the repo root it reported a green
    # SKIPPED and validated nothing — a guard that guarded nothing.
    fixtures = [
        entry
        for entry in impresources.files(guide_fixtures).iterdir()
        if entry.name.endswith(".yaml")
    ]
    assert fixtures, "no guide fixtures found — this test must not pass quietly"

    for path in fixtures:
        try:
            validate_guide_document(yaml.safe_load(path.read_text()))
        except ValueError as e:
            # The validator names the step or role; this names the file,
            # which matters once there is more than one guide.
            raise AssertionError(f"{path.name}: {e}") from e


def test_a_shipped_guide_carries_a_card_illustration():
    """The entry page's only real content, and nothing asserted it.

    Nine tests reference `hero_image`; none of them reads the file that
    populates it. `a_guide()` is a dict written by the tests, so it
    agrees with the tests' beliefs by construction and carries no
    illustration at all. Deleting the `hero_image:` line from
    `wall.yaml` left 700 backend and 636 frontend tests green.

    What makes that worth a test rather than a shrug is that the
    regression is invisible in the running system. There is one guide,
    so losing the line blanks the entry page entirely — and a blank card
    is the *designed* appearance of an illustration that has not been
    uploaded yet, argued for at length in `CardImage`. The fallback that
    makes a missing upload look deliberate makes missing data look
    deliberate too, so there is no state in which a person could tell
    them apart.

    `additionalProperties: false` catches a *typo'd* key. Deleting the
    line, or commenting it out, is caught by nothing.

    "At least one", not "every": a guide is authorable before anyone has
    rendered it, which the column being nullable is the whole point of.
    """
    fixtures = [
        entry
        for entry in impresources.files(guide_fixtures).iterdir()
        if entry.name.endswith(".yaml")
    ]
    assert fixtures, "no guide fixtures found — this test must not pass quietly"

    with_art = {
        entry.name: yaml.safe_load(entry.read_text()).get("hero_image")
        for entry in fixtures
    }

    assert any(with_art.values()), (
        "no shipped guide carries a `hero_image`, so the entry page has "
        f"nothing to draw: {with_art}"
    )


def test_every_shipped_guide_carries_a_card_summary():
    """The card's other optional field, and the same blind spot.

    `GuideCard` renders exactly three fields — title, summary,
    illustration — and the schema requires only the title. Round 2
    pinned the illustration and left this one, which is the third time
    on this PR that a fix covered some of a set while its comment
    claimed the set. Deleting the `summary:` block from `wall.yaml`
    leaves the whole backend suite green, including the illustration
    test beside this one: that test covers one field of the card, not
    the card.

    Same reason it matters: `{guide.summary && (…)}` has no fallback, so
    a card with no body text is a legitimate authored state and the
    regression is indistinguishable from an authoring choice. The one
    visible effect is that the entry page's card becomes a bare title
    over a picture — and `GuideEntry`'s own docstring argues the
    illustration earns its place *because* two guides "read identically
    as two lines of text". This is the second of those lines.

    `all`, where the illustration test says `any`, and the asymmetry is
    the point rather than an inconsistency. A picture has a real "not
    yet": it comes from a separate rendering pipeline and a separate
    upload, so a guide legitimately exists before one. A summary is
    authored in the same file at the same moment as the title, so its
    absence is never "not yet" — it is a card nobody finished.
    """
    fixtures = [
        entry
        for entry in impresources.files(guide_fixtures).iterdir()
        if entry.name.endswith(".yaml")
    ]
    # `all` is vacuously true of nothing, so the guard is load-bearing
    # here in a way it is not for `any`.
    assert fixtures, "no guide fixtures found — this test must not pass quietly"

    summaries = {
        entry.name: yaml.safe_load(entry.read_text()).get("summary")
        for entry in fixtures
    }

    assert all(
        summaries.values()
    ), f"a shipped guide has no summary, so its card is a bare title: {summaries}"


def test_an_option_need_not_name_any_role(guide):
    """A later step may narrow the build without adding to it."""
    guide["steps"].append(
        {
            "key": "width",
            "prompt": "How wide?",
            "when": {"selected": {"method": ["s2w-modular"]}},
            "options": [
                {
                    "key": "2",
                    "title": "2 inch",
                    "tags": {"require": ["size|width|2"]},
                }
            ],
        }
    )

    assert validate_guide_document(guide) is guide


def test_duplicate_refinement_keys_are_rejected(guide):
    guide["refinements"].append(copy.deepcopy(guide["refinements"][0]))

    with pytest.raises(ValueError) as excinfo:
        validate_guide_document(guide)

    assert "duplicate refinement key 'texture'" in str(excinfo.value)


def test_a_refinement_may_not_reuse_a_step_key(guide):
    """One flat namespace: a selection is <key> = <answer>.

    That is what lets the whole state fit in a query string, so a
    refinement sharing a step's key would collide there — and the
    engine would not know which of the two an answer belongs to.
    """
    guide["refinements"][0]["key"] = "method"

    with pytest.raises(ValueError) as excinfo:
        validate_guide_document(guide)

    assert "a step already uses that key" in str(excinfo.value)


def test_a_role_may_not_sit_under_itself(guide):
    guide["roles"]["base"]["under"] = "base"

    with pytest.raises(ValueError) as excinfo:
        validate_guide_document(guide)

    assert "runs in a circle" in str(excinfo.value)


def test_two_roles_may_not_sit_under_each_other(guide):
    guide["roles"]["base"]["under"] = "wall"
    guide["roles"]["wall"]["under"] = "base"

    with pytest.raises(ValueError) as excinfo:
        validate_guide_document(guide)

    message = str(excinfo.value)
    assert "runs in a circle" in message
    # Once, naming both members — not once per role in the document.
    assert message.count("runs in a circle") == 1
    assert "'wall'" in message and "'base'" in message


def test_a_role_downstream_of_a_cycle_is_not_accused(guide):
    """`floor` sits above a cycle; it is not part of one.

    Reporting per role that *reaches* a cycle would name it, which
    sends the author looking at the wrong role.
    """
    guide["roles"]["floor"]["under"] = "wall"
    guide["roles"]["wall"]["under"] = "base"
    guide["roles"]["base"]["under"] = "wall"

    with pytest.raises(ValueError) as excinfo:
        validate_guide_document(guide)

    message = str(excinfo.value)
    assert message.count("runs in a circle") == 1
    assert "'wall'" in message and "'base'" in message
    assert "'floor'" not in message


def test_a_role_no_option_names_is_rejected(guide):
    """An orphan role is not "nothing matches" — it is never asked."""
    guide["roles"]["plinth"] = {
        "title": "Plinth",
        "query": {"require": ["shape|base"]},
    }

    with pytest.raises(ValueError) as excinfo:
        validate_guide_document(guide)

    assert "role 'plinth': no option names it" in str(excinfo.value)


@pytest.mark.parametrize(
    "break_it",
    [
        pytest.param(lambda g: g["steps"][0].__setitem__("key", "a=b&c"), id="step"),
        pytest.param(
            lambda g: g["steps"][0]["options"][0].__setitem__("key", "a b"),
            id="option",
        ),
        pytest.param(
            lambda g: g["refinements"][0].__setitem__("key", "Texture!"),
            id="refinement",
        ),
        pytest.param(
            lambda g: g["roles"].__setitem__("Wall Role", g["roles"]["wall"]),
            id="role",
        ),
    ],
)
def test_keys_that_go_in_a_url_are_restricted(guide, break_it):
    """Each case must fail on the pattern, not on something else.

    Without the match= this passed for three of the four keys on an
    unrelated cross-reference error — renaming a role, for instance,
    also orphans it. Schema errors short-circuit the cross-reference
    pass, so the pattern error is what every case should produce.
    """
    break_it(guide)

    with pytest.raises(ValueError, match="does not match"):
        validate_guide_document(guide)


def test_a_role_name_may_not_carry_a_dot(guide):
    """The dot is what tells a declared role from a derived one.

    A role a part brought with it is named `<owner>.<slot>`, and both
    the engine and the page read the name to decide which kind they
    have. A declared role admitted with a dot would be classified as a
    fitting, which no question reaches — a build with the wrong parts
    and no error anywhere.
    """
    guide["roles"]["wall.door"] = guide["roles"]["wall"]

    with pytest.raises(ValueError, match="does not match"):
        validate_guide_document(guide)


def test_a_key_may_not_carry_a_trailing_newline(guide):
    """`key: |` in YAML is a block scalar, and yields "wall\n".

    Python's `$` matches before a trailing newline, so the pattern has
    to end with \\Z or a key can arrive with one attached.
    """
    guide["steps"][0]["key"] = "method\n"

    with pytest.raises(ValueError, match="does not match"):
        validate_guide_document(guide)


def test_a_key_may_use_the_underscores_the_catalog_is_full_of(guide):
    """An author names options after tags, and tags are snake_case."""
    guide["steps"][0]["options"][0]["key"] = "wall_on_tile"
    guide["refinements"][1]["when"]["selected"]["method"] = ["wall_on_tile"]

    assert validate_guide_document(guide) is guide


def test_a_namespace_refinement_may_not_also_carry_a_toggle(guide):
    """The schema's oneOf has to forbid the mixture it describes."""
    guide["refinements"][0]["off_tags"] = {"deny": ["texture|cave"]}

    with pytest.raises(ValueError) as excinfo:
        validate_guide_document(guide)

    assert "refinement 'texture'" in str(excinfo.value)


def test_prefer_holds_tags_like_every_other_list(guide):
    guide["roles"]["wall"]["prefer"] = ["not a tag|"]

    with pytest.raises(ValueError) as excinfo:
        validate_guide_document(guide)

    assert "role 'wall'" in str(excinfo.value)


def test_a_choice_must_sit_inside_the_namespace_it_offers(guide):
    """Otherwise it is a button that raises the moment it is clicked.

    Resolve refuses a value from outside `from_namespace`, so a choice
    outside it is offered and then rejected — a fault the author can
    only find by trying every option.
    """
    guide["refinements"][0]["choices"] = [
        {"tag": "texture|cave"},
        {"tag": "connection|pegs"},
    ]

    with pytest.raises(ValueError) as excinfo:
        validate_guide_document(guide)

    assert "refinement 'texture'" in str(excinfo.value)
    assert "connection|pegs" in str(excinfo.value)


def test_choices_need_a_namespace_to_be_choices_of(guide):
    """A toggle already names its own tags, so a list on one reads
    nothing."""
    guide["refinements"][1]["choices"] = [
        {"tag": "connection|pegs"},
        {"tag": "connection|side|openlock"},
    ]

    with pytest.raises(ValueError) as excinfo:
        validate_guide_document(guide)

    assert "`choices` needs `from_namespace`" in str(excinfo.value)


def test_the_same_choice_may_not_be_offered_twice(guide):
    guide["refinements"][0]["choices"] = [
        {"tag": "texture|cave"},
        {"tag": "texture|cave"},
    ]

    with pytest.raises(ValueError) as excinfo:
        validate_guide_document(guide)

    assert "duplicate" in str(excinfo.value)


def test_a_sound_choice_list_validates(guide):
    guide["refinements"][0]["choices"] = [
        {"tag": "texture|cave", "title": "Cave", "blurb": "Rough rock."},
        {"tag": "texture|dungeon_stone"},
    ]

    assert validate_guide_document(guide) is guide


def test_every_clause_of_a_conditional_default_names_a_real_answer(guide):
    """A recommendation is used before anyone clicks anything.

    A conditional one hides its mistakes better than a plain one: the
    misspelled clause is on a branch, so the guide looks right until
    somebody reaches that branch and the parts empty for no visible
    reason. So each clause is checked, not just the first.
    """
    guide["steps"][0]["default"] = [
        {"when": {"selected": {"method": ["separate-wall"]}}, "value": "separate-wall"},
        {"value": "s2w-modualr"},
    ]

    with pytest.raises(ValueError) as excinfo:
        validate_guide_document(guide)

    assert "step 'method'" in str(excinfo.value)
    assert "s2w-modualr" in str(excinfo.value)


def test_except_roles_must_name_a_role_the_guide_has(guide):
    """A misspelled `except_roles` entry excepts nothing.

    Which means the refinement is asked of a part that cannot answer
    it, and that part comes back empty — a blank box on the page, with
    nothing anywhere to say a typo caused it.
    """
    guide["refinements"][0]["except_roles"] = ["flor"]

    with pytest.raises(ValueError) as excinfo:
        validate_guide_document(guide)

    assert "refinement 'texture'" in str(excinfo.value)
    assert "flor" in str(excinfo.value)


def test_substitute_must_name_a_role_the_guide_has(guide):
    """A misspelled `substitute` role gets the chosen tag instead.

    Which is precisely the bug substitution exists to prevent — a
    towne base that does not exist — reappearing under a typo.
    """
    guide["refinements"][0]["substitute"] = {"texture|cave": {"wal": "texture|wood"}}

    with pytest.raises(ValueError) as excinfo:
        validate_guide_document(guide)

    assert "refinement 'texture'" in str(excinfo.value)
    assert "wal" in str(excinfo.value)


def test_match_without_under_is_refused(guide):
    """`match` copies from the role above, so there has to be one.

    Without `under` the role takes no constraint at all, so a base
    meant to match the footprint above it matches every footprint —
    silently, and the parts list looks plausible.
    """
    guide["roles"]["wall"]["match"] = ["size|width"]
    guide["roles"]["wall"].pop("under", None)

    with pytest.raises(ValueError) as excinfo:
        validate_guide_document(guide)

    assert "role 'wall'" in str(excinfo.value)
    assert "under" in str(excinfo.value)


def test_a_malformed_default_clause_names_the_guide_rather_than_crashing(guide):
    """The two shapes `_recommended_values` defends against.

    This runs on documents the loader never saw — `guide_sql.upsert_guide`
    writes whatever it is handed — so a `default` list whose clauses are
    the wrong shape reaches it. A clause missing its `value` used to
    escape as a bare `KeyError: 'value'`, and a clause that is a plain
    string as an `AttributeError`, both out of the one function whose
    whole job is to say which guide and which question are at fault.

    Both arms are defences against a document the loader never saw,
    and neither had a test.
    """
    clause_without_value = [{"when": {"selected": {"method": ["s2w-modular"]}}}]
    for default in (clause_without_value, ["s2w-modular"]):
        document = copy.deepcopy(guide)
        document["steps"][0]["default"] = default
        with pytest.raises(ValueError) as caught:
            reject_bad_recommendations(document)
        # The point is the naming, not the refusal: an unnamed crash
        # would also stop the request.
        assert "'method'" in str(caught.value), (
            f"{default!r} was refused as {caught.value!r}, which does not "
            "say which question to go and look at"
        )
        # And which guide, which is the other half of what the docstring
        # above claims this function's whole job is. `_raise_invalid`
        # carries the name for this path; `_validate_shape` carries its
        # own for the shape path. Dropping it here left all 49 tests
        # green until this line.
        assert "guide 'wall'" in str(caught.value), (
            f"{default!r} was refused as {caught.value!r}, which does not "
            "say which guide to go and look in"
        )


def test_a_toggle_default_takes_on_or_off(guide):
    guide["refinements"].append(
        {
            "key": "pegs",
            "role": "wall",
            "prompt": "Pegs?",
            "on_tags": {"require": ["connection|pegs"]},
            "off_tags": {"deny": ["connection|pegs"]},
            "default": "yes",
        }
    )

    with pytest.raises(ValueError) as excinfo:
        validate_guide_document(guide)

    assert "refinement 'pegs'" in str(excinfo.value)
    assert "'on' or 'off'" in str(excinfo.value)


def test_a_namespace_default_must_be_under_its_namespace(guide):
    guide["refinements"][0]["default"] = "shape|wall"

    with pytest.raises(ValueError) as excinfo:
        validate_guide_document(guide)

    assert "is not under 'texture'" in str(excinfo.value)


def test_a_default_must_be_one_of_the_choices_when_there_are_choices(guide):
    guide["refinements"][0]["choices"] = [
        {"tag": "texture|cave"},
        {"tag": "texture|towne"},
    ]
    guide["refinements"][0]["default"] = "texture|dungeon_stone"

    with pytest.raises(ValueError) as excinfo:
        validate_guide_document(guide)

    assert "is not one of its choices" in str(excinfo.value)


def test_a_valid_default_is_let_through(guide):
    """The other side of the three rules above, which all assert refusal.

    Without this, a validator that started refusing legitimate
    recommendations would ship green and break `bin/fixtures` on a file
    that was always correct — and `wall.yaml` carries a default on both
    kinds of refinement.
    """
    guide["refinements"][0]["choices"] = [
        {"tag": "texture|cave"},
        {"tag": "texture|dungeon_stone"},
    ]
    guide["refinements"][0]["default"] = "texture|dungeon_stone"
    guide["refinements"].append(
        {
            "key": "peg-holes",
            "role": "*",
            "prompt": "Peg holes",
            "on_tags": {"require": ["connection|pegs"]},
            "off_tags": {"deny": ["connection|pegs"]},
            "default": "off",
        }
    )

    validate_guide_document(guide)


def test_substitute_must_name_an_answer_the_question_offers(guide):
    """`substitute` is keyed by the answer given, so an entry for an
    answer the question does not offer can never fire.

    Two of these survived in the wall guide after its texture list
    stopped offering the storeys of a stone brick facade separately.
    Nothing failed; the substitution simply never happened, which is
    the bug substitution exists to prevent.
    """
    guide["refinements"][0]["choices"] = [
        {"tag": "texture|cave"},
        {"tag": "texture|towne"},
    ]
    guide["refinements"][0]["substitute"] = {
        "texture|cave|damp": {"wall": "texture|wood"}
    }

    with pytest.raises(ValueError) as excinfo:
        validate_guide_document(guide)

    assert "refinement 'texture'" in str(excinfo.value)
    assert "texture|cave|damp" in str(excinfo.value)


def test_substitute_is_unchecked_when_the_answers_are_derived(guide):
    """A question with no `choices` has its answers derived from the
    catalog, so there is no list here to check a key against.
    """
    guide["refinements"][0].pop("choices", None)
    guide["refinements"][0]["substitute"] = {"texture|cave": {"wall": "texture|wood"}}

    validate_guide_document(guide)


def test_an_option_when_must_name_an_option_that_exists(guide):
    """An option carries a `when` of its own, read like a step's.

    A misspelled one silently withholds the option on every branch —
    the button is simply never there, with nothing to say why.
    """
    guide["steps"].append(
        {
            "key": "width",
            "prompt": "How wide?",
            "options": [
                {
                    "key": "two",
                    "title": "2 inch",
                    # Names the method step, which does come first —
                    # but an option of it that does not exist.
                    "when": {"selected": {"method": ["s2w-modlar"]}},
                }
            ],
        }
    )

    with pytest.raises(ValueError) as excinfo:
        validate_guide_document(guide)

    assert "s2w-modlar" in str(excinfo.value)


def test_every_offered_texture_says_which_floor_it_wants():
    """A floor default that answers for a texture by saying nothing.

    The floor's texture is recommended by clauses keyed on the texture
    chosen for the walls. A texture that no clause names still gets an
    answer -- the clause with no `when` catches it -- so adding one to
    the list and forgetting its clause is silent, and looks like the
    question simply ignoring the choice. That is exactly how rough
    stone shipped recommending a dungeon stone floor.

    Falling through is allowed; doing it without saying so is not.
    """
    fixtures = [
        entry
        for entry in impresources.files(guide_fixtures).iterdir()
        if entry.name.endswith(".yaml")
    ]
    assert fixtures, "no guide fixtures found — this test must not pass quietly"

    checked = 0
    for path in fixtures:
        document = yaml.safe_load(path.read_text())
        by_key = {r["key"]: r for r in document.get("refinements", [])}
        for refinement in by_key.values():
            default = refinement.get("default")
            if not isinstance(default, list):
                continue
            named, fallback = set(), None
            source_keys = set()
            for clause in default:
                if "when" in clause:
                    for key, values in clause["when"]["selected"].items():
                        source_keys.add(key)
                        named |= set(values)
                else:
                    fallback = clause["value"]
            for source in source_keys:
                choices = by_key.get(source, {}).get("choices") or []
                offered = [c["tag"] for c in choices]
                if not offered:
                    continue
                checked += 1
                silent = [t for t in offered if t not in named and t != fallback]
                assert not silent, (
                    f"{path.name}: {refinement['key']} answers for "
                    f"{silent} by saying nothing. Name them in a clause, even "
                    f"one that repeats the fallback, so the choice is visible."
                )
    assert checked, "found no clause-driven defaults to check"


def _named_toggle():
    return {
        "key": "locks",
        "role": "wall",
        "prompt": "How does the wall attach to the floor?",
        "on_tags": {"require": ["shape|base|wall_locks"]},
        "on_title": "Clips (wall locks)",
        "off_title": "Magnets",
    }


def test_a_toggle_names_its_answers(guide):
    guide["refinements"].append(_named_toggle())
    assert validate_guide_document(guide) is guide


@pytest.mark.parametrize("field", ["on_title", "off_title"])
@pytest.mark.parametrize(
    "asked_from",
    [{"from_namespace": "texture"}, {"from_combination": "connection"}],
)
def test_only_a_toggle_names_its_answers(guide, field, asked_from):
    guide["refinements"][0] = {
        "key": "q",
        "role": "*",
        "prompt": "Q",
        **asked_from,
        field: "Clips",
    }
    with pytest.raises(ValueError):
        validate_guide_document(guide)


@pytest.mark.parametrize("field", ["on_title", "off_title"])
@pytest.mark.parametrize("title", ["", 1])
def test_a_toggle_answer_name_is_words(guide, field, title):
    guide["refinements"].append({**_named_toggle(), field: title})
    with pytest.raises(ValueError):
        validate_guide_document(guide)
