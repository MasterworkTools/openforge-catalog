"""Resolution: a guide document plus a selection map in, parts out.

Pure. The only way this module reaches the catalog is `find_candidates`,
a callable the caller injects, so the whole engine is testable against a
list of fake blueprints. See docs/design/guided-builds.md.

The three rules the design settled:

- **Composition.** A role's query is the union of the role's own
  predicate, what each chosen option asks of *that* role, and every
  active refinement that applies to it. An option reaches a role only
  when it names that role, or when it names no roles at all. Lists
  concatenate; `deny` beats `require`, which the tag search already
  enforces, so a role-level deny is absolute — no option can opt back
  in. Nothing here knows about combined
  wall-and-floor prints — a guide that does not want one denies the
  other shape in that role's query.
- **Determinism.** `prefer` is a list of tags, most wanted first. The
  recommendation is the first candidate of the most specific non-empty
  query: require every preferred tag, and drop them from the least
  wanted until something matches. The same selections always produce
  the same part — which is what makes the shareable URL mean anything —
  and that rests on the catalog returning candidates in a *total*
  order. Name alone is not one: 159 blueprint names are shared by two
  or more records, so `tag_search_blueprints` orders by name and id
  together. Without the id, a role's recommendation could change after
  any unrelated write.
- **Silence is visible.** A role whose query matches nothing resolves to
  no part and says so, rather than dropping out of the parts list.

Cost: one candidate query per role, plus one more for each preferred
tag that has to be dropped — at most `len(prefer) + 1` per role, and
twice that for each of `avoid` and `prefer_first` a role sets, each
*returning* a single row. Each one still builds and sorts the whole
matching set first, and `_query_tags_basics` emits a separate anti-join
per denied tag, which `_compose` accumulates from the role, every
chosen option and every active refinement — so the work grows with how
deep someone is into a guide, not with the number of roles. With three
roles and two preferred tags that is nine such queries per resolve,
which is the price of ranking in the database rather than pulling every
candidate's tags into the Lambda to sort them there. If it ever
matters, the upgrade is one query per role that ranks in SQL, not a
cache.
"""

from openforge.guides.validation import reject_bad_recommendations

PREDICATES = ("require", "deny", "accept", "allow", "deny_children")

#: How a selection names a role rather than a question: `part.wall`.
#: Its own part of the key space, which a question key cannot reach —
#: a step or refinement key is a url_key and has no dot in it.
PIN = "part."
LEFT_OUT = "none"

#: How much of a query-string key is worth quoting back. A key is a
#: url_key or a pin; anything longer is a hand-edited URL.
KEY_CHARS = 64

#: How many offenders a message names before it summarises. Sixty
#: unknown keys made a 15KB response body and a 15KB log line out of
#: one URL.
NAMED = 10


def quoted(text: str, cap: int) -> str:
    """A query-string value as it can safely appear in an error body.

    `repr` so a newline or a NUL cannot run off the end of the line,
    and capped so a 200KB key does not come back as a 200KB message.

    The length is stated when it is cut, because the prefix alone is
    identical for every over-long value: `cap` + 1 characters, 200,000
    characters, and `cap` characters followed by something else all
    rendered the same, which said nothing about which rule was broken
    or by how much.
    """
    if len(text) <= cap:
        return repr(text)
    return f"{text[:cap]!r} ({len(text)} characters)"


def listed(keys: list, cap: int) -> str:
    """Several offenders, quoted and bounded in count as well as in
    each item.

    Naming all sixty made a 15KB body out of one hand-edited URL, and
    the first ten say everything the eleventh would.
    """
    named = ", ".join(quoted(key, cap) for key in keys[:NAMED])
    if len(keys) <= NAMED:
        return named
    return f"{named} and {len(keys) - NAMED} more"


class GuideSelectionError(ValueError):
    """A selection this guide cannot act on.

    Selections arrive from a query string someone can edit or share, so
    this is a bad request rather than a bug, and callers catch it to
    answer 400. It subclasses ValueError so a caller catching that
    still works.
    """


def to_tag_query(predicate: dict) -> dict:
    """Convert a guide predicate into the shape the catalog speaks.

    A guide writes tags as plain strings; `tag_search_blueprints` wants
    the `tag_query` shape, `[{"tag": "shape|wall"}]`, and **silently
    ignores an item that is not a dict**. Hand it bare strings and a
    dropped `require` matches everything while a dropped `deny` matches
    nothing — a wrong answer rather than an error. Every caller
    converts here, so there is one place to get it right.

    Every key is always present, so the result can be splatted straight
    into `tag_search_blueprints(curs, **to_tag_query(p))` — that
    function takes `accept`, `require` and `deny` as required
    positional arguments, and omitting the empty ones would make the
    call fail on any predicate that happens not to use one.

    `deny_children` and `allow` are the pair that says "this tag and
    nothing else beneath it". `deny_children: ['component|wall']`
    refuses every tag under `component|wall` — the arrow slits and the
    curved variants — and `allow` names the children that survive it,
    for the cases where one particular child is wanted and the rest are
    not. Anything named in `require` or `allow` is exempt from the
    sweep — by exact tag, not by ordering: every term becomes an AND in
    one WHERE clause, so the sweep is not run *after* the includes, it
    is told about them.
    """
    return {
        name: [{"tag": tag} for tag in predicate.get(name, [])] for name in PREDICATES
    }


def resolve(
    document: dict,
    selections: dict,
    find_candidates,
    exists=None,
    facets=None,
    combinations=None,
    find_pinned=None,
) -> dict:
    """Resolve a guide against a person's selections.

    Args:
        document: A validated guide document.
        selections: Map of step or refinement key to the chosen option
            key (for a step) or tag (for a namespace refinement) or
            "on"/"off" (for a toggle).
        find_candidates: Callable taking a predicate and returning
            matching blueprints, ordered, as dicts. Only the first is
            read — see `_recommend`.

    Returns:
        dict with `steps`, `parts` and `refinements`.

    Raises:
        GuideSelectionError: if a selection names something the guide
            does not offer. Selections come from a query string, so a bad one is
            a bad request rather than something to quietly ignore.
    """
    # Two views of the same answers, and the difference is the whole
    # of how defaults work here.
    #
    # `selections` is what the person actually said, and drives what
    # they are asked: the wizard walks from the first question they
    # have not answered, so a default never counts as an answer and
    # never skips a question.
    #
    # `assumed` fills the rest in with each question's recommendation,
    # and drives the parts: the page shows a complete, buildable set
    # from the first screen rather than four empty boxes and an
    # instruction to keep clicking.
    # Once, at the door. See `reject_bad_recommendations`: it is a
    # property of the document, not of the branch anyone is on.
    reject_bad_recommendations(document)
    assumed, recommended = _with_defaults(document, selections)
    steps, answered = _available_steps(document, assumed)
    chosen = _chosen_options(steps, answered)
    in_play = _roles_in_play(chosen)
    refinements = _available_refinements(document, answered, in_play)
    # The explicit answers that survived the branch. An answer this
    # branch does not offer counts as no answer — so it neither shows
    # as chosen nor opens the question after it.
    given = {key: value for key, value in answered.items() if key in selections}
    _reject_unknown_selections(document, refinements, selections)
    parts = _parts(document, chosen, refinements, assumed, find_candidates, find_pinned)
    # Availability is opt-in, and the default is off.
    #
    # Working out which answers would empty a part means re-composing
    # every role for every offered answer — around thirty-five of them
    # on this guide — and asking the catalog about each. That is a
    # second or two, against a quarter of a second for the parts
    # themselves, and the parts are what the person is waiting to see.
    # So the page asks for them separately and drops the dead answers
    # when the answer arrives.
    # A namespace refinement with no `choices` of its own offers
    # whatever the parts actually carry, so a connector the catalog
    # gains later shows up without a guide being edited.
    derived = (
        _derive_choices(
            document,
            chosen,
            refinements,
            assumed,
            in_play,
            parts,
            facets,
            combinations,
        )
        if facets is not None
        else {}
    )
    refused = _refused_answers(document, refinements, selections, in_play, derived)
    offerable = {
        key: [c for c in choices if c["tag"] not in refused.get(key, {})]
        for key, choices in derived.items()
    }
    # A derived question offers what the build in hand can carry, and
    # the document's default is written for the catalog, so the two
    # part company where the build is narrower. Applying a default the
    # question does not offer empties the roles it decides, against an
    # answer nobody was shown. The parts are recomputed because they
    # were built from the answer being replaced.
    fallbacks = _fallbacks(document, selections, assumed)
    instead = {
        **_unofferable(assumed, selections, offerable, fallbacks),
        **_emptying_toggle_defaults(
            refinements,
            assumed,
            selections,
            parts,
            fallbacks,
            lambda answers: _parts(
                document,
                chosen,
                refinements,
                answers,
                find_candidates,
                find_pinned,
            ),
        ),
    }
    if instead:
        # The whole pass again rather than patching the pieces of it.
        # A corrected answer is an answer like any other, so the
        # questions it could open and the roles they put in play are
        # re-read from it. No guide turns a `when` on a derived answer
        # today, so only the re-defaulting and the parts are covered by
        # a test; the rest is here so that the state is consistent
        # rather than because something is known to need it.
        # `recommended` keeps the corrected value, because what the
        # page marks as recommended has to be an answer it offers.
        assumed, recommended = _with_defaults(document, {**selections, **instead})
        recommended = {**recommended, **instead}
        steps, answered = _available_steps(document, assumed)
        chosen = _chosen_options(steps, answered)
        in_play = _roles_in_play(chosen)
        refinements = _available_refinements(document, answered, in_play)
        given = {key: value for key, value in answered.items() if key in selections}
        parts = _parts(
            document,
            chosen,
            refinements,
            assumed,
            find_candidates,
            find_pinned,
        )

    # The recommendation is advice about what this question offers, so
    # it is corrected whether or not the person has answered. Their
    # answer is left alone — that is the map above — but a page that
    # marks nothing as recommended because the marked answer is not on
    # the list is the same bug wearing a different hat.
    marked = _unofferable(
        recommended, {}, offerable, _fallbacks(document, selections, assumed)
    )
    if marked:
        recommended = {**recommended, **marked}

    # Only the questions the page is about to publish. The sweep asks
    # the catalog about every answer of every question it is given, and
    # the page shows one or two of them, so the rest is bought and
    # thrown away. The response is byte-identical either way — these
    # are the same lists the response publishes — so the saving is only
    # ever visible as a count of catalog round trips, which is what
    # `test_availability_does_not_ask_about_questions_it_will_not_publish`
    # measures. It is a several-fold cut on a guide whose later
    # questions carry `choices` or a toggle's `on_tags`, and nothing at
    # all on one whose refinements are all bare `from_namespace`,
    # because those are the two kinds `_offered` yields. No absolute
    # figures here: the ones quoted for the older optimisation thirty
    # lines down rot across refactors.
    # `offered` inside stays whole, because blame must still be able to
    # name a question that is not on screen.
    shown_steps = _up_to_first_unanswered(steps, given)
    shown_refinements = (
        []
        if _unanswered(steps, given)
        else _up_to_first_unanswered(refinements, selections)
    )
    on_screen = {q["key"] for q in [*shown_steps, *shown_refinements]}
    honoured = _honoured(document, selections)
    dead, because = (
        _unavailable(
            document,
            steps,
            refinements,
            on_screen,
            honoured,
            parts,
            exists,
            find_pinned,
        )
        if exists is not None
        else ({}, {})
    )
    # The sweep never reaches a derived question, so nothing is replaced.
    for key, reasons in refused.items():
        dead[key] = list(reasons)
        because.update({f"{key}:{value}": why for value, why in reasons.items()})
    answered_with = _answered_with(dead, because, recommended)
    return {
        "steps": [
            # What they said, not what was assumed for them: a
            # defaulted question is still being asked, and shows its
            # options with the recommendation marked.
            answered_with(step, given.get(step["key"]))
            for step in shown_steps
        ],
        "parts": parts,
        # Held back until the questions are done, for the same reason
        # the questions come one at a time: answering "how do you want
        # to build it?" should open the next question, not the whole
        # form. They still *apply* while hidden — a texture in the URL
        # is the person's answer whether or not its control is on
        # screen, and silently ignoring it would change the parts they
        # are looking at.
        "refinements": [
            answered_with(
                refinement,
                selections.get(refinement["key"]),
                derived.get(refinement["key"]),
            )
            for refinement in shown_refinements
        ],
    }


def _closest_offered(wanted: str, choices: list) -> str | None:
    """The offered answer nearest the one the document asked for.

    Nearest means sharing the most tags with it, ties going to
    whichever the catalog derived first. A document default is written
    for the catalog as a whole, and a derived question offers only what
    the build in hand can carry, so the two disagree wherever the build
    is narrower than the catalog: a 1x1 base holds one lock on its
    face, and the default asks for magnets and topless OpenLOCK
    together. Taking the nearest keeps the half of the answer that can
    be had rather than whatever sorts first.
    """
    tags = [c["tag"] for c in choices if c.get("tag")]
    if not tags:
        return None
    asked = set(wanted.split(","))
    return max(tags, key=lambda tag: len(asked & set(tag.split(","))))


def _fallbacks(document: dict, selections: dict, assumed: dict) -> dict:
    """Each reached clause-list default's values whose `when` holds.

    Walked like `_with_defaults`, reading what `_readable` allows.
    """
    fallbacks: dict = {}
    answered: dict = {}
    walked: set = set()
    for question in [*document["steps"], *document.get("refinements", [])]:
        key = question["key"]
        walked.add(key)
        if not _when_holds(question.get("when"), answered):
            continue
        if isinstance(question.get("default"), list):
            readable = _readable(selections, answered, walked)
            fallbacks[key] = [
                clause["value"]
                for clause in question["default"]
                if _when_holds(clause.get("when"), readable)
            ]
        if key in assumed:
            answered[key] = assumed[key]
    return fallbacks


def _readable(selections: dict, answered: dict, walked: set) -> dict:
    """What a recommendation may read: the branch's answers so far, and
    what the person sent for a question not walked yet.

    Never a sent answer to an earlier question the branch skipped: a
    stale one left in the URL would steer a default on a branch it is
    not part of.
    """
    later = {k: v for k, v in selections.items() if k not in walked}
    return {**later, **answered}


def _unofferable(
    assumed: dict,
    selections: dict,
    derived: dict,
    fallbacks: dict | None = None,
) -> dict:
    """Assumed answers their own question does not offer.

    Only the assumed ones. An answer the person actually sent is their
    business and is refused elsewhere if it cannot be had; silently
    moving it would change the build they are looking at.

    The replacement is the default's first offered clause that holds,
    and only failing that the nearest offered answer.
    """
    fixed = {}
    for key, choices in derived.items():
        if key in selections or key not in assumed:
            continue
        offered = {c["tag"] for c in choices if c.get("tag")}
        if not offered or assumed[key] in offered:
            continue
        clauses = (fallbacks or {}).get(key, [])
        instead = next((v for v in clauses if v in offered), None)
        if instead is None:
            instead = _closest_offered(assumed[key], choices)
        if instead is not None:
            fixed[key] = instead
    return fixed


def _emptying_toggle_defaults(
    refinements: list,
    assumed: dict,
    selections: dict,
    parts: list,
    fallbacks: dict,
    compose,
) -> dict:
    """Assumed toggle answers that leave a part they reach with nothing,
    each with the next default clause to take instead, if that leaves
    fewer of those parts empty.

    The toggle's counterpart of `_unofferable`: a toggle offers both
    answers everywhere, so the catalog says the default cannot be had
    only by emptying a part. Composed again to be sure, because the
    part may be empty for some other answer's sake. Only the parts it
    reaches are counted: a fallback wall can bring fittings of its own.
    """
    fixed = {}
    for refinement in refinements:
        key = refinement["key"]
        if "on_tags" not in refinement or key in selections or key not in assumed:
            continue

        def gaps(composed: list, refinement=refinement) -> int:
            return sum(
                p["blueprint"] is None and _reaches(refinement, p["role"])
                for p in composed
            )

        before = gaps(parts)
        if not before:
            continue
        instead = next((v for v in fallbacks.get(key, []) if v != assumed[key]), None)
        if instead is not None and gaps(compose({**assumed, key: instead})) < before:
            fixed[key] = instead
    return fixed


def _honoured(document: dict, selections: dict) -> dict:
    """What the availability sweep is allowed to reason from.

    Everything the person sent, except a step answer naming an option
    that step does not have.

    Validity, not reachability, and the difference is the whole of it.
    `resolve` ignores an answer this branch has not reached — a shared
    URL whose first answer changed should lose the later ones, not
    break. The sweep re-derives on hypothetical branches, though, and on
    one of those the ignored answer becomes reachable, so passing the
    raw map let the counterfactual refuse what the resolution had
    allowed. Dropping every unreached answer instead is the opposite
    mistake and the quieter one: `selectAll` merges, so clicking a
    candidate carries that answer along, and judging the candidate
    without it offers answers that empty every part the moment they are
    taken.

    A list rather than a set, and the reason is narrower than it looks.
    Nothing from the route can be unhashable — `to_dict()` yields
    strings and a repeated parameter is refused before this — so it is
    direct callers of `resolve` that matter, and for them
    `value in {...}` would be a `TypeError` where a list treats the
    value as an answer no step offers. `_chosen_options` has the same
    guard for the same reason, but it only ever sees the *reachable*
    steps; this map covers every step in the document, so it is the one
    place an odd value for an unreached key arrives unchecked.

    Only step keys, note. An odd value under a refinement key is not a
    step answer, so it passes through untouched and reaches
    `_refinement_predicate`, where it raises. Not reachable from either
    endpoint today — this is about what the filter does and does not
    promise, not a live fault.

    Nothing pins the list: swapping it for a set leaves the suite green.
    """
    options = {
        step["key"]: [option["key"] for option in step["options"]]
        for step in document["steps"]
    }
    return {
        key: value
        for key, value in selections.items()
        if key not in options or value in options[key]
    }


def _up_to_first_unanswered(refinements: list, selections: dict) -> list:
    """The refinements to show: answered ones, then the next.

    One at a time, exactly as the steps are. Answering the wall texture
    is what puts the floor texture on the screen, and so on — the
    alternative is finishing the questions and being handed four more
    all at once, which is the form this stopped being.

    Display only. Every refinement still *applies*, answered or hidden,
    because a texture in the URL is the person's answer whether or not
    its control is on screen — a shared link has to resolve to the
    parts it was shared for.

    A toggle does not stop the queue. It has a valid state before anyone
    touches it — off is an answer — so leaving one alone is not the same
    as not having reached it, and holding the rest of the questions
    behind an untouched checkbox asks someone to tick a box to be shown
    the next thing. Steps have no toggles, so this only ever affects
    refinements.

    That is also what makes "every question is answered" computable by
    the page. It reads the questions it was given, and if an untouched
    toggle hid the ones after it, a guide whose toggle is not last would
    report itself finished while three questions were still unasked —
    silently, and only on guides ordered differently from `wall.yaml`.
    """
    shown = []
    for refinement in refinements:
        shown.append(refinement)
        if refinement["key"] not in selections and not refinement.get("on_tags"):
            break
    return shown


def _unavailable(
    document: dict,
    steps: list,
    refinements: list,
    on_screen: set,
    sent: dict,
    parts: list,
    find_candidates,
    find_pinned=None,
) -> dict:
    """For each question, the answers that would empty a part — and
    which earlier answer is responsible for each.

    An answer that matches nothing is not shown at all. It is worth
    saying *why* it is not there, though: "no rough stone floor"
    is baffling on its own and obvious once you know it is the
    separate-wall choice that did it. So each missing answer is
    attributed by removing one other answer at a time and seeing
    whether it comes back — the first removal that revives it is what
    is blamed.

    `sent` is what the person sent *minus any step answer naming an
    option its step does not have* — `resolve` calls it `honoured` and
    builds it there. Not the raw map: the sweep re-derives on
    hypothetical branches, and on one of those such an answer becomes
    reachable, so handing it the raw map made the counterfactual refuse
    what the resolution had let through. An answer this branch has
    merely not *reached* is kept, and has to be: `selectAll` merges, so
    clicking a candidate carries it along. Not the defaulted map either;
    that is derived here.

    Three maps, then, and the names are load-bearing: confusing any two
    of them is the shape both of this function's bugs have taken.

    `on_screen` is which questions to sweep; `steps` and `refinements`
    stay whole because blame reaches past the screen. A question the
    page is not publishing has nowhere to show a dead answer, and
    asking the catalog about it anyway is most of what this costs.

    Optimistic where it is unsure. A role that copies a size from the
    part above it is not checked against that size, because knowing it
    would mean recommending the part above first. So an answer is
    dropped only when it is empty on its own terms, never on a guess,
    and the failure mode is an answer that is offered and turns out
    thin — not one that vanishes and should not have.
    """
    # Derived here rather than arriving as a parameter — see the
    # docstring. Not quite `resolve`'s own `assumed`: that one is
    # derived from the raw selections and this one from `honoured`, so
    # they differ exactly when an answer names an option its step does
    # not have. `resolve` keeps such an answer and lets
    # `_available_steps` stop at it; the sweep drops it, because the
    # counterfactual would otherwise refuse what the resolution let
    # through.
    #
    # Neither is pinned by the suite: replacing this with `dict(sent)`
    # leaves everything green, because no fixture reaches a state where
    # the two disagree.
    assumed, _ = _with_defaults(document, sent)
    # The roles someone nailed down by hand. A pin outranks every
    # predicate the guide composes, so a pinned role is never what
    # makes an answer dead — and asking the catalog about its composed
    # predicate anyway reported the one piece they had chosen as
    # missing, which is the opposite of what pinning is for.
    #
    # True only of an answer that leaves the pin alone, which is why
    # this is cut down per question below rather than applied whole:
    # answering a question releases the pins on the parts that question
    # decides (`releasedBy` in `guide-service.ts`, and the contract in
    # `docs/design/guided-builds.md`), or the answer would appear to do
    # nothing. Held whole, the sweep judges a state the click cannot
    # produce, and judges it optimistically — offering an answer
    # because a pin props a role up when taking that answer is what
    # drops the pin.
    #
    # Read from `sent` over every role the document has, not from
    # `parts[*]["pinned"]`: `parts` holds only the roles in play for
    # these answers, and a hypothetical answer can put one in play that
    # the baseline never resolved. `wall-base` is the live case — in
    # play under `wall-print: with-base`, absent under `single-piece` —
    # so a pin on it would be invisible here exactly when the sweep is
    # asking what `with-base` would do.
    nailed = frozenset(
        name
        for name in document["roles"]
        if _pinned(name, sent, find_pinned) is not None
    )
    # The pins the page can release are the pins the page can see, and
    # it reads them off `resolved.parts` (`guide-page.tsx`), which holds
    # only the roles in play. A pin on a role that is not in play
    # reaches no click, so nothing releases it and the sweep goes on
    # holding it — `wall-base` again, and any guide whose first step has
    # no `default`.
    in_play_now = [part["role"] for part in parts]
    baseline = {
        part["role"]: _predicate_key(part["query"])
        for part in parts
        if part["blueprint"] is not None
    }
    cache: dict = {}
    dead: dict = {}
    because: dict = {}
    offered = list(_offered(steps, refinements))
    # The questions themselves, to ask which roles each one narrows and
    # what to call it. Named to the person by their prompt, not their
    # key, and as tolerant as the reader below — a strict build here
    # made a question with no `prompt` a 500 from the sweep and a 200
    # from `/resolve`, which is the endpoint disagreement `_honoured`
    # exists to prevent, arriving by another door. A key is a worse name
    # than a prompt and a better one than a blank page.
    by_key = {q["key"]: q for q in [*steps, *refinements]}
    for question, values in offered:
        if question not in on_screen:
            continue
        # The pins this question's answers would leave standing. Both
        # consumers below get the same one: `_blame`'s `hypothetical` is
        # `{**without, question: value}`, the same click as the
        # candidate it is explaining, so it releases the same pins.
        held = nailed - {
            name for name in in_play_now if _narrows(by_key[question], name)
        }
        empty = {}
        for value in values:
            # Derived, not overlaid. Putting the candidate on top of
            # `selections` keeps every *other* defaulted answer at the
            # value derived for the branch being left, so a conditional
            # recommendation stays stale and the answer is judged
            # against a build the page can never show — which reported
            # live answers dead and hid them. Re-deriving from what the
            # person sent is what clicking the answer would really do.
            clicked = {**sent, question: value}
            if_taken, _ = _with_defaults(document, clicked)
            role = _first_empty_role(
                document,
                _without_derived_defaults(document, if_taken, clicked),
                baseline,
                cache,
                find_candidates,
                held,
            )
            if role is not None:
                empty[value] = (role, if_taken)
        if not empty:
            continue
        dead[question] = list(empty)
        for value, (role, if_taken) in empty.items():
            # What it would empty is always knowable and always useful:
            # "no wall base in that texture" says what is missing. Which
            # answer is responsible is knowable only when one answer is
            # responsible, so it is the extra rather than the point.
            reason = {"part": document["roles"][role]["title"]}
            blamed = _blame(
                document,
                assumed,
                sent,
                if_taken,
                question,
                value,
                [other for other, _ in offered if other != question],
                baseline,
                cache,
                find_candidates,
                held,
            )
            if blamed:
                reason["question"] = blamed
                reason["prompt"] = by_key[blamed].get("prompt", blamed)
            because[f"{question}:{value}"] = reason
    return dead, because


def _blame(
    document: dict,
    assumed: dict,
    sent: dict,
    if_taken: dict,
    question: str,
    value: str,
    others: list,
    baseline: dict,
    cache: dict,
    find_candidates,
    held: frozenset[str],
) -> str | None:
    """Which other answer is stopping this one, if any single one is.

    One at a time, and the first that works is the answer: "rough
    stone is not there because of the method you chose" is useful
    where "some combination of your five answers" is not. Two answers
    can be jointly responsible with neither one to blame, and then
    this says nothing rather than pick a scapegoat.

    `sent` is `_unavailable`'s: what the person sent, minus any step
    answer naming an option its step does not have. Everything in it is
    still an answer of theirs, which is what the page's "your answer"
    rests on.
    """
    in_play = _roles_in_play(_chosen_options(*_available_steps(document, assumed)))
    # Which step answers actually count if they picked this. Compared
    # per candidate below, because a step is reachable only once every
    # step before it is answered — so dropping one key from the map can
    # silently drop every answer after it as well.
    #
    # `if_taken` is the map the caller already derived for this
    # candidate — the answers as they would be if this one were taken —
    # passed in rather than derived a second time. Keep the two names
    # apart when editing here: `hypothetical` below is a *different*
    # counterfactual, the one with `other` un-answered. Naming them
    # alike across this boundary is the mistake the distinct names are
    # preventing.
    #
    # Only its *keys* are read below, so the defaulted map looks
    # identical here on any guide whose later questions do not move when
    # an earlier answer changes — which is most of them.
    # `test_blame_reads_the_survivors_off_the_candidate_s_own_answers`
    # is the one that can tell them apart.
    _, would_answer = _available_steps(document, if_taken)
    for other in others:
        # Their own answers only. A question sitting on its
        # recommendation cannot be blamed even if it is tried —
        # `without` is built from `sent`, so removing a key that was
        # never sent leaves the map unchanged and `hypothetical` comes
        # out equal to `if_taken`, which the caller already found a
        # role empty in. Written against `sent` the
        # invariant the page relies on ("your answer") is structural
        # rather than emergent, and the seven candidates a fresh page
        # used to try and discard are not tried.
        if other not in sent:
            continue
        # Un-answering `other`, not deleting it. On screen, clearing a
        # question re-applies the recommendation below it rather than
        # dropping the lot — `resolve` runs `_with_defaults` on every
        # request — so deleting the key outright asks about a state the
        # page cannot be in, and every step but the last one came back
        # unblameable because removing it truncated the ones after it.
        without = {k: v for k, v in sent.items() if k != other}
        # The candidate goes in *before* the defaults are derived, not
        # after. `_with_defaults` walks the questions in order and reads
        # the answers so far, so a conditional default branches on them
        # — overlaying `question` afterwards would compute the chain
        # from the answer being replaced and default a later question
        # for the wrong branch.
        clicked = {**without, question: value}
        hypothetical, _ = _with_defaults(document, clicked)
        # Only a removal that still builds the same parts is evidence.
        # Dropping the method unbuilds everything, and a question about
        # no parts is satisfied by any answer — so without this the
        # first question is blamed for every missing answer in the
        # guide, which is both useless and wrong.
        available, answered_after = _available_steps(document, hypothetical)
        if _roles_in_play(_chosen_options(available, answered_after)) != in_play:
            continue
        # And only a change that took nothing else with it. Every
        # answer but `other`'s own has to survive: `other` itself may
        # legitimately be gone, because a question with no
        # recommendation cannot be re-answered — but if clearing it
        # also truncated the questions after it, the part comes back
        # for a reason that has nothing to do with `other`, which is
        # how the earliest removable question came to be named for
        # almost every dead answer. Extra answers are fine; the
        # recommendation that replaces `other` is one.
        if not set(would_answer) - {other} <= set(answered_after):
            continue
        if _holds(
            document,
            _without_derived_defaults(document, hypothetical, clicked),
            baseline,
            cache,
            find_candidates,
            held,
        ):
            return other
    return None


def _offered(steps: list, refinements: list):
    """Every question paired with the answers it is offering."""
    for step in steps:
        yield step["key"], [option["key"] for option in step["options"]]
    for refinement in refinements:
        if "on_tags" in refinement:
            yield refinement["key"], ["on", "off"]
        elif refinement.get("choices"):
            yield refinement["key"], [c["tag"] for c in refinement["choices"]]


def _holds(
    document: dict,
    selections: dict,
    baseline: dict,
    cache: dict,
    find_candidates,
    held: frozenset[str],
) -> bool:
    """Whether every part has something. See `_first_empty_role`."""
    return (
        _first_empty_role(document, selections, baseline, cache, find_candidates, held)
        is None
    )


def _without_derived_defaults(document: dict, assumed: dict, sent: dict) -> dict:
    """`assumed` minus the defaulted answers the resolution may swap.

    A derived question's default is swapped for an answer the build
    offers (`_unofferable`), a toggle's clause-list default for its next
    clause (`_emptying_toggle_defaults`), and the sweep cannot tell
    when. Left unanswered, the question narrows nothing, which is the
    optimistic side.
    """
    derived = {
        r["key"]
        for r in document.get("refinements", [])
        if (
            (r.get("from_namespace") or r.get("from_combination"))
            and not r.get("choices")
        )
        or ("on_tags" in r and isinstance(r.get("default"), list))
    }
    return {k: v for k, v in assumed.items() if k in sent or k not in derived}


def _first_empty_role(
    document: dict,
    selections: dict,
    baseline: dict,
    cache: dict,
    find_candidates,
    held: frozenset[str],
) -> str | None:
    """The first part these answers would leave with nothing.

    `None` when every part has something.

    Predicates only: no `prefer`, which costs a search per tag it
    drops, and no `match`, which costs the part above. Two more things
    keep the count down, because this runs once per offered answer and
    a guide offers around thirty:

    - a role whose predicate is the one the real resolution already
      used, and already found something for, is not asked again
    - identical predicates are asked once, and most answers leave most
      roles untouched, so the same few recur constantly

    `held` is the roles someone pinned by hand that *these* answers
    would leave pinned — `_unavailable` cuts it down per question,
    because answering a question releases the pins on the parts it
    decides. A pin beats every predicate the guide composes — that is
    what pinning is, and `_chosen_blueprint` honours it — so composing
    one anyway and finding nothing said the piece they had nailed down
    was missing. Required rather than defaulted: every caller has one to
    pass, and a default made dropping it at a call site silent, which is
    how it came to be passed to `_blame` and never read there.

    `baseline` cannot stand in for it: it records the predicate a part
    resolved under, not who chose it. A pinned part carries the
    composed predicate in `query` like any other — the pin replaces
    only the blueprint — so as soon as a hypothetical answer changes
    that predicate, the baseline entry stops matching and the pin is
    invisible. Which is why most of the work `held` does is in the
    counterfactuals: on the sweep's own pass the predicate usually has
    not changed, and `baseline` skips the role first.
    """
    steps, answered = _available_steps(document, selections)
    chosen = _chosen_options(steps, answered)
    in_play = _roles_in_play(chosen)
    refinements = _available_refinements(document, answered, in_play)
    for name in in_play:
        if name in held:
            continue
        role = document["roles"][name]
        predicate = _compose(
            role["query"],
            chosen,
            refinements,
            selections,
            name,
            incompatible=document.get("incompatible", []),
        )
        key = _predicate_key(predicate)
        if baseline.get(name) == key:
            continue
        if key not in cache:
            cache[key] = bool(find_candidates(predicate))
        if not cache[key]:
            return name
    return None


def _derive_choices(
    document: dict,
    chosen: list[dict],
    refinements: list[dict],
    selections: dict,
    in_play: list[str],
    parts: list,
    facets,
    combinations=None,
) -> dict:
    """What each open-ended namespace refinement can actually offer.

    A guide that lists its own answers goes stale: the catalog gains a
    connection system and every guide has to be edited to mention it.
    So a namespace refinement with no `choices` of its own offers
    whatever the parts it applies to actually carry — which is what
    `from_namespace` always meant, and what the free-text box was
    standing in for.

    Derived **per role and intersected**, because the roles it applies
    to are not alike: a 2x2 floor base, a 2x2 s2w base and a 2-wide
    dungeon stone wall base do not offer the same connectors. One
    answer is required of all of them, so offering something only one
    of them has would empty the others.

    Its own answer is excluded from the predicate first — see
    `_compose(without=...)` — or the only answer on offer would be the
    one already chosen.

    `substitute` and derivation do not mix, and a refinement that uses
    one should list its `choices`: substitution means the roles are
    asked for *different* tags, so intersecting what they carry
    describes nothing. The texture question is the live example.
    """
    parts_by_role = {part["role"]: part for part in parts}
    derived = {}
    for refinement in refinements:
        namespace = refinement.get("from_namespace") or refinement.get(
            "from_combination"
        )
        if not namespace or refinement.get("choices"):
            continue
        # Whole combinations rather than one tag at a time. Some
        # pairings simply do not exist — nothing is both topless and
        # unsupported — and asking about each tag separately cannot
        # say so, while asking which combination you want cannot
        # express it in the first place.
        whole = "from_combination" in refinement
        roles = [name for name in in_play if _reaches(refinement, name)]
        # Defensive, and known to be: `_available_refinements` has
        # already dropped every refinement that reaches no in-play
        # role, using this same test. Deleting it passes the suite.
        #
        # What it actually buys is the shape of the answer, not its
        # content: with no roles the loop below never runs, `offered`
        # stays `None`, and `sorted(offered or ())` yields nothing
        # either way. The difference is `choices` absent — meaning "no
        # derived list, use whatever the guide authored" — versus
        # `choices: []`, which says the catalog offers nothing. Kept
        # because a new caller reaching this function directly should
        # get the first of those, not the second.
        if not roles:
            continue
        offered: set | None = None
        counts: dict = {}
        for name in roles:
            role = document["roles"][name]
            predicate = _compose(
                role["query"],
                chosen,
                refinements,
                selections,
                name,
                # Kept on offer so the sweep can show it unavailable,
                # with the other piece's answer as the reason.
                incompatible=[],
                without=refinement["key"],
            )
            # The size a base copies from the piece it sits under is
            # part of what narrows it, and a 1-inch wall base has four
            # clip combinations where a 2-inch one has seven. Without
            # this the question offers answers the chosen size does not
            # have.
            inherited = _matched(role, parts_by_role)
            if inherited is None:
                offered = set()
                break
            predicate = _union([predicate, inherited])
            answers = (
                combinations(predicate, namespace, refinement.get("exclude", []))
                if whole
                else facets(predicate, namespace)
            )
            found = {_answer_key(a, whole): a for a in answers}
            offered = set(found) if offered is None else offered & set(found)
            for tag, facet in found.items():
                # The smallest count across the roles, because that is
                # how many builds this answer really leaves you.
                seen = counts.get(tag)
                if seen is None or facet["count"] < seen["count"]:
                    counts[tag] = facet
        derived[refinement["key"]] = [
            {
                "tag": tag,
                "count": counts[tag]["count"],
                **(
                    {
                        "title": _combination_title(
                            counts[tag]["tags"],
                            namespace,
                            refinement.get("titles", {}),
                        )
                    }
                    if whole
                    else {}
                ),
                **({"blurb": counts[tag]["blurb"]} if counts[tag].get("blurb") else {}),
            }
            for tag in sorted(offered or ())
        ]
    return derived


def _answer_key(answer: dict, whole: bool) -> str:
    """One string for one answer, because a URL carries strings.

    A combination is several tags, joined — it has to survive a round
    trip through a query string and come back as the same answer.
    """
    return ",".join(sorted(answer["tags"])) if whole else answer["tag"]


def _combination_title(tags: list[str], namespace: str, titles: dict) -> str:
    """A combination, said out loud.

    A tag whose child is also in the set is dropped, because the child
    already names it: OpenLOCK *and* OpenLOCK topless is one clip, and
    "openlock + openlock topless" reads as two.

    `titles` names the parts the catalog cannot spell. A tag says
    `openlock` and the product is OpenLOCK; a tag with no entry falls
    back to its own words, so a new sibling still appears.
    """
    names = titles
    kept = [t for t in tags if not any(o.startswith(f"{t}|") for o in tags)]
    depth = len(namespace.split("|"))
    words = []
    for tag in sorted(kept):
        # The parent's display name carries the family, and the child
        # adds what it is: "OpenLOCK topless", not "openlock topless".
        parts = tag.split("|")
        pieces = []
        for i in range(depth, len(parts)):
            head = "|".join(parts[: i + 1])
            pieces.append(names.get(head, parts[i].replace("_", " ")))
        words.append(" ".join(pieces))
    title = " + ".join(words)
    return title[:1].upper() + title[1:]


def _predicate_key(predicate: dict):
    """A predicate's identity, for comparing and for caching.

    Terms are lists whose order carries no meaning, so two predicates
    that ask the same thing have to hash the same however they were
    composed.
    """
    return tuple(
        sorted((term, tuple(sorted(tags))) for term, tags in predicate.items())
    )


def _with_defaults(document: dict, selections: dict) -> tuple[dict, dict]:
    """The person's answers, with each question's recommendation for
    the rest — and the recommendations themselves.

    Walked in document order: defaulting the method to s2w is what
    makes the wall-print question reachable, and only then does its own
    default apply. A recommendation that reads an earlier answer reads
    the assumed one, so the chain follows the build actually on screen.

    Refinements join the answers as they are walked, which steps do
    not need but they do: the floor to recommend depends on the wall
    texture, and the wall texture is a refinement.

    An explicit answer always wins, including one that happens to
    equal the recommendation — the difference is invisible in the
    parts and very visible in the wizard, where answering is what
    opens the next question.

    A recommendation can also read what the person sent for a later
    question, so a link that names an answer the recommended one cannot
    be had with keeps its build. See `_readable`.
    """
    assumed = dict(selections)
    answered: dict = {}
    recommended: dict = {}
    walked: set = set()
    for question in [*document["steps"], *document.get("refinements", [])]:
        key = question["key"]
        walked.add(key)
        if not _when_holds(question.get("when"), answered):
            continue
        value = _recommendation(question, _readable(selections, answered, walked))
        if value is not None:
            recommended[key] = value
            assumed.setdefault(key, value)
        if key in assumed:
            answered[key] = assumed[key]
    return assumed, recommended


def _recommendation(question: dict, answered: dict):
    """What to recommend for this question, given what it may read.

    A plain value recommends the same thing whatever else was chosen.
    A list of clauses recommends by branch, the first whose `when`
    holds winning and a clause without one catching the rest. Some
    recommendations simply are conditional — a wall on a tile has
    nothing beside it to clip to, and a wooden wall wants a wooden
    floor — and writing that as one value would mean recommending the
    wrong thing on some branch.
    """
    default = question.get("default")
    if not isinstance(default, list):
        return default
    for clause in default:
        if _when_holds(clause.get("when"), answered):
            return clause["value"]
    return None


def _unanswered(steps: list, answered: dict) -> bool:
    """Is there still a question on the table?

    Reads the answers map rather than the steps, because `selected` is
    put on a step when the response is assembled and these are the
    steps as the engine has them.
    """
    return any(step["key"] not in answered for step in steps)


def _available_steps(document: dict, selections: dict):
    """The reachable steps, and the answers that actually count.

    Steps are walked in document order, and a step's `when` is tested
    against the answers to *reachable* steps only, not against the raw
    selection map. Otherwise a chain does not compose: with `c` waiting
    on `b` and `b` waiting on `a`, changing the answer to `a` drops `b`
    but would leave a stale answer to `c` alive — offering a question
    nobody can see, and narrowing the parts off a branch nobody is on.

    One question at a time, too. A reachable step is offered only if
    every step before it has been answered, so answering one opens the
    next rather than all of them at once. That is the difference
    between a wizard and a form, and it cannot be written as a `when`:
    the chain is not the same on every branch — wall-on-tile has no
    print questions, so its size question follows the method directly,
    while a separate wall's follows two print questions — and `when`
    ANDs across steps, so it cannot say "whichever of these came
    before".

    Returns the reachable steps and the selections belonging to them.
    """
    available = []
    answered = {}
    for step in document["steps"]:
        if not _when_holds(step.get("when"), answered):
            continue
        offered = _with_available_options(step, answered)
        available.append(offered)
        if step["key"] not in selections:
            # Offered, unanswered, and the last one anybody sees: the
            # questions after it depend on this answer, and asking them
            # first invites an answer that this one then throws away.
            break
        # An answer naming an option this branch does not offer counts
        # as no answer, and the step is asked again. It is not a bad
        # request: the key is one this step really has, it is just not
        # on offer here — s2w has no tile shallower than it is wide, so
        # choosing 4x1 and then choosing s2w leaves the size unanswered
        # rather than 400ing a URL the person reached by clicking.
        #
        # Anything else stays in `answered` so that `_chosen_options`
        # can refuse it: a value no option has is still a bad request.
        if _gated_off(selections[step["key"]], step, offered):
            # Answered with something this branch does not offer, which
            # counts as unanswered — so this is where the wizard stops.
            break
        answered[step["key"]] = selections[step["key"]]
    return available, answered


def _gated_off(chosen, step: dict, offered: dict) -> bool:
    """Is this a real answer to this step that this branch withholds?

    Deliberately narrow. A value that is not a string, or that names no
    option this step has at all, is not gated off — it is wrong, and
    has to reach the check that says so.
    """
    if not isinstance(chosen, str):
        return False
    if chosen not in {option["key"] for option in step["options"]}:
        return False
    return chosen not in {option["key"] for option in offered["options"]}


def _with_available_options(step: dict, answered: dict) -> dict:
    """The step, carrying only the options this branch offers.

    An option's `when` reads exactly like a step's, and for the same
    reason: some answers rule out some of the next answers. Gating the
    whole step is too blunt when it is three of its eight options that
    do not apply.
    """
    offered = [
        option
        for option in step["options"]
        if _when_holds(option.get("when"), answered)
    ]
    if len(offered) == len(step["options"]):
        return step
    return {**step, "options": offered}


def _available_refinements(
    document: dict, answered: dict, in_play: list[str]
) -> list[dict]:
    """The refinements worth asking about, given what is being built.

    Two filters. `when` is the author's: this question only makes
    sense on that branch. The second is structural — a refinement that
    applies to no part in the build is a question about nothing, and
    asking "how do the bases clip together?" of a build with no bases
    invites an answer that changes nothing and rules out nothing, because
    every choice fits a set of no roles equally well.
    """
    offered = [
        refinement
        for refinement in document.get("refinements", [])
        if _when_holds(refinement.get("when"), answered)
    ]
    return [r for r in offered if _applies_to_any(r, in_play)]


def _applies_to_any(refinement: dict, in_play: list[str]) -> bool:
    """Does this refinement reach any role that is actually in play?

    Same test `_compose` applies per role, asked across all of them.
    """
    return any(_reaches(refinement, name) for name in in_play)


def _is_fitting(role_name: str) -> bool:
    """Is this a role a part brought with it, rather than one the guide names?

    A derived name is `<role>.<slot>` and a declared one is a `url_key`,
    which has no dot, so the name says which kind it is. `isFitting` in
    `guide-service.ts` is the same test and has to stay that way.
    """
    return "." in role_name


def _reaches(refinement: dict, role_name: str) -> bool:
    """Does this refinement ask anything of that role?

    `reaches` in `guide-service.ts` is the same test, and the page's is
    the contract: it decides which pins a click lets go of, so a
    disagreement here offers an answer the click cannot deliver.
    """
    if _is_fitting(role_name):
        return False
    if refinement["role"] not in ("*", role_name):
        return False
    return role_name not in refinement.get("except_roles", [])


def _narrows(question: dict, role_name: str) -> bool:
    """Does this question narrow that role — step or refinement?

    `narrows` in `guide-service.ts`, and the page's is the contract: it
    is what decides which pins answering a question releases, so the
    sweep has to ask it exactly the same way.

    A step says it per option, and `None` rather than falsy for the
    same reason `_option_predicates` reads it that way: an option with
    no `roles` of its own — "how wide?" — narrows whatever the earlier
    answers put in play, while an option that names roles says nothing
    about the ones it leaves out.
    """
    if _is_fitting(role_name):
        return False
    if "options" not in question:
        return _reaches(question, role_name)
    return any(
        option.get("roles") is None or role_name in option["roles"]
        for option in question["options"]
    )


def _when_holds(when: dict | None, selections: dict) -> bool:
    if not when:
        return True
    return all(
        selections.get(step_key) in option_keys
        for step_key, option_keys in when.get("selected", {}).items()
    )


def _chosen_options(steps: list[dict], selections: dict) -> list[dict]:
    """The option each answered step names, as dicts the parts can use.

    Everything reaching here is the person's answer as far as this
    function can tell — by this point their answers and the engine's
    recommendations are merged and indistinguishable. The
    recommendations are checked before the merge is ever built, once
    per request, by `reject_bad_recommendations` at the top of
    `resolve`; they used to be checked as each one entered the map,
    which made a fault on an unvisited branch findable only by the
    counterfactual.
    """
    chosen = []
    for step in steps:
        selected = selections.get(step["key"])
        if selected is None:
            continue
        options = {option["key"]: option for option in step["options"]}
        if not isinstance(selected, str):
            # An unhashable value would raise TypeError from the lookup
            # below — a 500 where the answer is "bad request". Not
            # reachable through the route, which hands on
            # `request.args.to_dict()`, so this is for a caller reaching
            # `resolve` directly.
            raise GuideSelectionError(
                f"step {step['key']!r} takes a string, not {selected!r}"
            )
        if selected not in options:
            raise GuideSelectionError(
                f"step {step['key']!r} has no option {selected!r}"
            )
        # Carrying which question it answered, so that composing a
        # predicate can leave out the questions that are only a
        # preference. The option dicts belong to the document, so this
        # is a copy rather than a mark on the guide itself.
        chosen.append({**options[selected], "step": step["key"]})
    return chosen


def _reject_unknown_selections(
    document: dict, refinements: list[dict], selections: dict
) -> None:
    """Fail on a selection this guide has no key for.

    A selection whose key the guide does not define is a bad request. A
    selection for a key the guide does define but that the current
    answers have not made reachable is not: someone who shares a URL and
    then changes the first answer should see the later ones fall away,
    not a broken page. Those are ignored, and only the reachable ones
    are validated and composed.
    """
    known = {step["key"] for step in document["steps"]}
    known |= {r["key"] for r in document.get("refinements", [])}
    # A pin names a role rather than a question, so it lives in its own
    # part of the key space — `part.wall` — where it cannot collide
    # with a step: a question key is a url_key and has no dot in it.
    known |= {f"{PIN}{name}" for name in document["roles"]}
    # A selector derived from a slot is a role the document never
    # names, so its pin is recognised by shape instead: the role it
    # hangs off, a dot, and the slot.
    known |= {
        key
        for key in selections
        if key.startswith(PIN) and _owner_of_slot(key, document) is not None
    }
    unknown = sorted(set(selections) - known)
    if unknown:
        # `repr` and bounded, like every other message that echoes a
        # query-string key: this was the fourth and the only one still
        # sending a real newline back in the body, and it named every
        # offender at once, so sixty of them made a 15KB response.
        raise GuideSelectionError(
            f"guide {document['key']!r} has no {listed(unknown, KEY_CHARS)}"
        )
    for refinement in refinements:
        _reject_bad_refinement_value(refinement, selections)


def _owner_of_slot(key: str, document: dict) -> str | None:
    """The role a slot pin hangs off, if the document offers its slots.

    `part.wall.door` is the door slot of the wall role.
    """
    owner, _, slot = key[len(PIN) :].partition(".")
    if not slot:
        return None
    role = document["roles"].get(owner)
    return owner if role and role.get("slots") else None


def _reject_bad_refinement_value(refinement: dict, selections: dict) -> None:
    value = selections.get(refinement["key"])
    if value is None:
        return
    if not isinstance(value, str):
        raise GuideSelectionError(
            f"refinement {refinement['key']!r} takes a string, not {value!r}"
        )
    if "on_tags" in refinement and value not in ("on", "off"):
        raise GuideSelectionError(
            f"refinement {refinement['key']!r} takes 'on' or 'off', not {value!r}"
        )
    namespace = refinement.get("from_namespace") or refinement.get("from_combination")
    # A combination arrives as its tags joined, so each one is checked.
    if namespace and not all(
        part.startswith(f"{namespace}|") for part in value.split(",")
    ):
        raise GuideSelectionError(
            f"refinement {refinement['key']!r} takes a {namespace!r} tag, not {value!r}"
        )
    choices = [choice["tag"] for choice in refinement.get("choices", [])]
    if choices and value not in choices:
        # A closed list is a promise about what the answers are, and a
        # URL is editable. Refusing here is what keeps the offered
        # buttons and the accepted answers the same set.
        raise GuideSelectionError(
            f"refinement {refinement['key']!r} does not offer {value!r}"
        )


def _parts(
    document: dict,
    chosen: list[dict],
    refinements: list[dict],
    selections: dict,
    find_candidates,
    find_pinned=None,
) -> list[dict]:
    in_play = _roles_in_play(chosen)
    parts = {}
    # A role that offers its slots adds more roles as it resolves, so
    # the list is walked rather than iterated.
    roles = dict(document["roles"])
    order = list(_resolution_order(in_play, document["roles"]))
    position = 0
    while position < len(order):
        name = order[position]
        position += 1
        role = roles[name]
        predicate = _compose(
            role["query"],
            chosen,
            refinements,
            selections,
            name,
            incompatible=document.get("incompatible", []),
        )
        inherited = _matched(role, parts)
        if inherited is not None:
            predicate = _union([predicate, inherited])
        left_out = _left_out(name, role, selections)
        pinned = None if left_out else _pinned(name, selections, find_pinned)
        blueprint = (
            None
            if left_out
            else _chosen_blueprint(pinned, inherited, predicate, role, find_candidates)
        )
        reversible = _reversible(role, blueprint)
        # A selector sits with the part that brought it, so it takes
        # that part's position and its place in the list just behind.
        after = in_play.index(name)
        for offset, (slot_name, slot_role) in enumerate(
            _slot_roles(name, role, blueprint)
        ):
            slot_role["position"] = role.get("position")
            roles[slot_name] = slot_role
            order.insert(position + offset, slot_name)
            in_play.insert(after + 1 + offset, slot_name)
        parts[name] = {
            "role": name,
            "title": role["title"],
            "under": role.get("under"),
            # The angle this piece reads best from, when it is not the
            # one the list is turned to. Held as an offset by the page.
            "view": _view(role, chosen, name, reversible),
            "query": predicate,
            # Which of those terms the catalog dialog may take off
            # again, so that browsing starts inside the family you
            # chose rather than outside it.
            "relaxable": _relaxable(document, chosen, refinements, selections, name),
            "pinned": pinned is not None,
            "optional": bool(role.get("optional")),
            "left_out": left_out,
            "blueprint": blueprint,
        }
    # Reported in the order the options called for them, not the order
    # they had to be resolved in: a parts list reads floor, wall, base.
    # Ordered by what the document asks for, not by what survives being
    # stored: JSONB sorts object keys by length then bytewise, so the
    # order the roles were written in is gone by the time this reads
    # them. A role without a position keeps its place after the ones
    # that have one.
    at = {name: roles[name].get("position") for name in in_play}
    return sorted(
        (parts[name] for name in in_play),
        key=lambda part: (
            at[part["role"]] is None,
            at[part["role"]] or 0,
            in_play.index(part["role"]),
        ),
    )


def _answered_with(dead: dict, because: dict, recommended: dict):
    """How a question is handed to the page, for both kinds of question.

    Steps and refinements differ in what they narrow and not at all in
    how they are reported, so the four fields the page reads are
    assembled once here rather than twice in the response.
    """

    def described(question: dict, selected, choices=None) -> dict:
        key = question["key"]
        missing = dead.get(key, [])
        return {
            **question,
            **({"choices": choices} if choices is not None else {}),
            "selected": selected,
            "recommended": recommended.get(key),
            "unavailable": missing,
            "because": {
                value: because[f"{key}:{value}"]
                for value in missing
                if f"{key}:{value}" in because
            },
        }

    return described


def _view(
    role: dict, chosen: list[dict], role_name: str, reversible: bool
) -> str | None:
    """The angle a role is drawn from, with the method having the say.

    A role names the angle it usually reads from, and a method that
    builds it out of something else may name another: the same wing
    role is a corner piece glued to a tile under one method and a
    straight wall standing beside it under the others.

    The reversible piece gets its own angle where the role names one.
    It is the other side's model, so drawn from the angle its own side
    uses it shows the face that ends up inward.
    """
    if reversible and role.get("reversible_view"):
        return role["reversible_view"]
    view = role.get("view")
    for option in chosen:
        named = (option.get("views") or {}).get(role_name)
        if named is not None:
            view = named
    return view


def _reversible(role: dict, blueprint) -> bool:
    """Whether the piece here is the one that serves either side.

    A role names the tag that marks the hand it asks for, and the
    namespace above that tag is the family the hand belongs to. Within
    the family, a piece without the tag is the reversible one: the
    same model, turned over on the bench to serve this side.

    A piece outside the family has no hand to lack. The same role
    answers with a straight wall under the methods that stand two
    walls beside a pillar, and a straight wall is not a turned-over
    anything.
    """
    tag = role.get("reversible_without")
    if tag is None or blueprint is None:
        return False
    family = tag.rsplit("|", 1)[0]
    tags = blueprint.get("tags") or []
    if not any(t == family or t.startswith(f"{family}|") for t in tags):
        return False
    return tag not in tags


def _chosen_blueprint(pinned, inherited, predicate, role, find_candidates):
    """Which blueprint a role lands on, in order of who decided it.

    A part someone chose by hand wins outright. They were looking at
    it when they chose it, so no predicate this guide composes is a
    better answer — and the piece beneath still matches its size,
    because `_matched` reads the tags of whatever landed here rather
    than what was asked for.

    A role matching against a part that resolved to nothing resolves
    to nothing too. Recommending here would mean sizing a base to fit
    a piece nobody has: the size it fell back on would be arbitrary,
    and a 1x1 base under an absent 3x1 floor reads as an answer rather
    than as the gap it is.
    """
    if pinned is not None:
        return pinned
    if inherited is None:
        return None
    return _recommend(
        predicate,
        role.get("prefer", []),
        find_candidates,
        role.get("avoid", []),
        role.get("prefer_first", []),
    )


def _browsable(document: dict) -> set[str]:
    """Questions whose answer is a preference, not a fit.

    Their answers come off the predicate the catalog dialog opens on,
    so that someone looking for an odd texture or an unusual clip can
    find one — while the answers that decide whether a piece fits the
    rest of the build stay on.
    """
    questions = [*document["steps"], *document.get("refinements", [])]
    return {q["key"] for q in questions if q.get("browsable")}


def _relaxable(
    document: dict,
    chosen: list[dict],
    refinements: list[dict],
    selections: dict,
    role_name: str,
) -> list[str]:
    """Which of this role's tags the catalog dialog may take off.

    The dialog opens on what the guide actually resolved — your wall,
    not a wider set — and these are the restrictions it will let you
    peel away one at a time. So looking for another towne wall starts
    inside towne, and leaving towne is a deliberate click rather than
    the default.

    Only the questions marked browsable, and only the ones whose whole
    contribution to this role is plain tags. A combination answer
    brings a `deny_children` sweep with it, and removing its tags
    while leaving the sweep would narrow the set rather than widen it
    — worse than not offering the chip. So a combination answer is not
    offered as a chip at all, and the way past one is to answer the
    question differently rather than to drop it in the dialog.
    """
    relax = _browsable(document)
    tags: list[str] = []
    predicates = [
        predicate
        for option in chosen
        if option.get("step") in relax
        for predicate in _option_predicates(option, role_name)
    ]
    predicates += [
        _refinement_predicate(refinement, selections[refinement["key"]], role_name)
        for refinement in refinements
        if refinement["key"] in relax
        and refinement["key"] in selections
        and _reaches(refinement, role_name)
    ]
    for predicate in predicates:
        if any(predicate.get(name) for name in ("deny_children", "allow", "accept")):
            continue
        for tag in predicate.get("require", []) + predicate.get("deny", []):
            if tag not in tags:
                tags.append(tag)
    return tags


def _left_out(role_name: str, role: dict, selections: dict) -> bool:
    return bool(role.get("optional")) and (
        selections.get(f"{PIN}{role_name}") == LEFT_OUT
    )


def _pinned(role_name: str, selections: dict, find_pinned) -> dict | None:
    """The part someone chose by hand for this role, if they did.

    Pinned by md5 rather than by id, because md5 is what the catalog
    is addressed by: the file keeps it across a move or a rename, and
    a shared guide URL keeps pointing at the piece rather than at a
    row that a rescan may have replaced.
    """
    if find_pinned is None:
        return None
    md5 = selections.get(f"{PIN}{role_name}")
    if not isinstance(md5, str) or not md5:
        return None
    return find_pinned(md5)


#: A blueprint's slot is a fitting rather than a part of the build when
#: it asks for an interface. The base slot every wall carries asks for a
#: shape, and the guide has a role for that already.
INTERFACE = "interface|"


def _slot_roles(role_name: str, role: dict, blueprint) -> list[tuple[str, dict]]:
    """The selectors a resolved part brings with it, one per fitting.

    Which selectors belong on the page is a property of the piece that
    landed rather than of the guide, so they are built here, from the
    blueprint, and resolved on the same pass.

    Only slots asking for an `interface` tag. The base slot is the
    thing the wall stands in, which the guide names as a role of its
    own, and it is the one slot that uses `constrain`, which guides do
    not read.
    """
    if not role.get("slots") or blueprint is None:
        return []
    derived = {}
    # `blueprint_config`, not `config`: every finder hands the engine a
    # blueprint that has been through `_convert_config`, which renames
    # that column and deletes the original.
    for slot in (blueprint.get("blueprint_config") or {}).get("parts") or []:
        tags = slot.get("tags") or {}
        query = {
            term: [t["tag"] for t in tags.get(term, []) if "tag" in t]
            for term in PREDICATES
            if tags.get(term)
        }
        if not any(t.startswith(INTERFACE) for t in query.get("require", [])):
            continue
        # Prose names collapse to the same key — `grate (right)` and
        # `grate right` both give `grate-right` — and a name of nothing
        # but punctuation gives none at all. A pin names one slot, so
        # the key is what there is one selector per.
        key = _slot_key(slot.get("name") or "")
        if not key:
            continue
        derived[key] = {
            "title": slot["name"],
            "query": query,
            "under": role_name,
        }
        if slot.get("optional"):
            derived[key]["optional"] = True
        # A slot's own predicate says what fits, never which of those
        # to recommend: a doorway takes any door of its shape and size,
        # and the catalog has them in several materials. The owner says
        # what its fittings should lean towards, because the slot
        # cannot.
        if role.get("slot_prefer"):
            derived[key]["prefer"] = role["slot_prefer"]
    return [(f"{role_name}.{key}", slot) for key, slot in derived.items()]


def _slot_key(name: str) -> str:
    """A slot's name as a role name, which is half of a query key.

    Slot names are prose — `grate (right)`, `grate flange` — and a pin
    is `part.<role>`, so what survives here ends up in a URL someone
    shares.
    """
    key = "".join(c if c.isalnum() else "-" for c in name.lower())
    return "-".join(part for part in key.split("-") if part)


def _roles_in_play(chosen: list[dict]) -> list[str]:
    """Role names the chosen options call for, first mention first."""
    names = []
    for option in chosen:
        for name in option.get("roles") or {}:
            if name not in names:
                names.append(name)
    return names


def _resolution_order(in_play: list[str], roles: dict) -> list[str]:
    """In-play roles, each after the role it matches against.

    Only `match` creates a dependency. `under` alone is a statement
    about where a piece sits, which the frontend uses for layout and
    which does not affect what is chosen.

    The validator refuses `under` cycles, so following the chain
    terminates. A role that matches against one not in play is simply
    unblocked — `_matched` has nothing to copy.
    """
    ordered = []

    def visit(name, seen):
        if name in ordered or name in seen:
            return
        role = roles.get(name)
        above = role.get("under") if role else None
        if role and role.get("match") and above in in_play:
            visit(above, seen | {name})
        ordered.append(name)

    for name in in_play:
        visit(name, frozenset())
    return ordered


def _matched(role: dict, resolved: dict) -> dict | None:
    """What this role has to copy from the part it sits under.

    A base has to match the footprint of the piece standing on it, and
    that piece's size is not known until it is chosen. So the namespaces
    named in `match` become `require` tags taken from the resolved part.

    `None` means this role cannot be resolved at all, because the part
    it matches against resolved to nothing. An empty dict means it can,
    with nothing extra required — either the role does not match, or the
    part above carries no tag in any named namespace, which is the
    ordinary case for a base matching `size|depth` against a wall, since
    a wall is a line along an edge and has a width and no depth.
    """
    namespaces = role.get("match")
    if not namespaces:
        return {}
    above = resolved.get(role.get("under"))
    if above is None:
        # Matching against a role that is not in play constrains
        # nothing, the same as not matching at all.
        return {}
    if not above["blueprint"]:
        return None
    tags = above["blueprint"].get("tags") or []
    wanted = [tag for tag in tags if _in_namespace(tag, namespaces)]
    return {"require": wanted} if wanted else {}


def _in_namespace(tag: str, namespaces: list[str]) -> bool:
    return any(
        tag == namespace or tag.startswith(f"{namespace}|") for namespace in namespaces
    )


def _option_predicates(option: dict, role_name: str) -> list[dict]:
    """What a chosen option asks of one role.

    An option carries a predicate for every role it names, because a
    build method is not a single tag: the s2w floor requires
    `build|s2w` while the base under it denies exactly that. `tags` is
    the shorthand for the part that is true of every role the option
    names, and an option says nothing about a role it does not name.
    """
    if _is_fitting(role_name):
        return []
    roles = option.get("roles")
    if roles is None:
        # An option with no roles of its own narrows whatever the
        # earlier answers put in play: "how wide?" applies to every
        # part, without knowing which parts the method needs.
        return [option["tags"]] if "tags" in option else []
    if role_name not in roles:
        return []
    predicates = []
    if "tags" in option:
        predicates.append(option["tags"])
    if roles[role_name]:
        predicates.append(roles[role_name])
    return predicates


def _compose(
    query: dict,
    chosen: list[dict],
    refinements: list[dict],
    selections: dict,
    role_name: str,
    *,
    incompatible: list[dict],
    without: str | None = None,
) -> dict:
    """Everything asked of one role, optionally minus one refinement.

    `without` is for working out what a refinement could offer. Its own
    answer has to come out of the predicate first, or the only answer
    on offer is the one already given and no one could ever change
    their mind.
    """
    predicates = [query]
    for option in chosen:
        predicates += _option_predicates(option, role_name)
    answered_anywhere = [
        refinement
        for refinement in refinements
        if refinement["key"] in selections and refinement["key"] != without
    ]
    answered = [r for r in answered_anywhere if _reaches(r, role_name)]
    predicates += [
        _refinement_predicate(refinement, selections[refinement["key"]], role_name)
        for refinement in answered
    ]
    predicates.append(
        _incompatible_predicate(incompatible, answered_anywhere, selections, role_name)
    )
    composed = _union(predicates)
    for refinement in answered:
        if refinement.get("from_combination"):
            composed = _exact(composed, refinement, selections[refinement["key"]])
    return composed


def _incompatible_predicate(
    rules: list[dict], answered: list[dict], selections: dict, role_name: str
) -> dict:
    """The tags this role may not carry because of the other piece's answer."""
    refusals = _refusals(rules, answered, selections, role_name)
    return {"deny": [refusal["refused"] for refusal in refusals]}


def _refusals(
    rules: list[dict], answered: list[dict], selections: dict, role_name: str
) -> list[dict]:
    """Each tag the other piece's answer refuses this role, and why.

    Each rule pairs two groups of roles and two tags: an answer reaching
    one group that carries one tag refuses the other tag to every role in
    the other group. An answer that also reaches this role is this
    role's own, and is left alone.
    """
    found = []
    for rule in rules:
        mine, theirs = _sides(rule["between"], role_name)
        if mine is None:
            continue
        for wanted, refused in (rule["tags"], rule["tags"][::-1]):
            found += [
                {"refused": refused, "wanted": wanted, "by": r, "other": other}
                for r, other in _their_answers(answered, role_name, theirs)
                if wanted in selections[r["key"]].split(",")
            ]
    return found


def _their_answers(answered: list[dict], role_name: str, theirs: list):
    """Each answer for the other group and not this role, with the role
    of the other group it reaches first."""
    for r in answered:
        other = next((o for o in theirs if _reaches(r, o)), None)
        if other is not None and not _reaches(r, role_name):
            yield r, other


def _refused_answers(
    document: dict, refinements: list, sent: dict, in_play: list, derived: dict
) -> dict:
    """The derived answers another piece's sent answer rules out, and why.

    Choices are derived without the rule so that these stay on the page,
    shown unavailable with the answer to blame. A combination is exact,
    so an answer carrying a refused tag leaves its part with nothing.
    """
    rules = document.get("incompatible", [])
    answered = [r for r in refinements if r["key"] in sent]
    refused: dict = {}
    for refinement, role_name in _reaching(refinements, in_play):
        choices = derived.get(refinement["key"], [])
        for refusal in _refusals(rules, answered, sent, role_name):
            reason = _refusal_reason(document, role_name, refusal)
            for tag in _carrying(choices, refusal):
                refused.setdefault(refinement["key"], {}).setdefault(tag, reason)
    return refused


def _reaching(refinements: list, in_play: list):
    """Each refinement with each role in play that it reaches."""
    return [(r, n) for r in refinements for n in in_play if _reaches(r, n)]


def _carrying(choices: list[dict], refusal: dict) -> list[str]:
    """The choices that carry the refused tag."""
    return [c["tag"] for c in choices if refusal["refused"] in c["tag"].split(",")]


def _refusal_reason(document: dict, role_name: str, refusal: dict) -> dict:
    """What `because` says about an answer the rule refuses."""
    by, wanted = refusal["by"], refusal["wanted"]
    namespace = by.get("from_combination") or by.get("from_namespace")
    return {
        "part": document["roles"][role_name]["title"],
        "question": by["key"],
        "prompt": by.get("prompt", by["key"]),
        "conflict": {
            "with": _combination_title([wanted], namespace, by.get("titles", {})),
            "part": document["roles"][refusal["other"]]["title"],
        },
    }


def _sides(between: list[list[str]], role_name: str):
    """This role's group and the other one, or `(None, None)`."""
    first, second = between
    if role_name in first:
        return first, second
    if role_name in second:
        return second, first
    return None, None


def _exact(predicate: dict, refinement: dict, value: str) -> dict:
    """The predicate with an answered combination's namespace closed.

    A combination is exact, and the sweep that makes it so spares every
    tag anything allows. A role or option that allows the namespace's
    other tags, so that they can be offered, would otherwise let them
    through the answer: OpenLOCK unsupported would match the
    magnetic+snap walls, which carry it too.
    """
    namespace = refinement["from_combination"]
    kept = set(value.split(","))
    spared = refinement.get("exclude", [])

    def closed(tag: str) -> bool:
        return (
            tag.startswith(f"{namespace}|")
            and tag not in kept
            and not any(tag == s or tag.startswith(f"{s}|") for s in spared)
        )

    allow = [tag for tag in predicate.get("allow", []) if not closed(tag)]
    return {**predicate, "allow": allow}


def _refinement_predicate(refinement: dict, value: str, role_name: str) -> dict:
    """What a refinement asks of one role, given the chosen value.

    A namespace refinement normally asks every role it applies to for
    the tag the person picked. `substitute` is the exception list, and
    it exists because the answer is not always the same tag for every
    part: the catalog has 441 towne walls and no towne base at all,
    because a towne building stands on a wood base. Substituting is
    what makes "towne" mean the right thing for each role rather than
    emptying the ones that have no piece of that name.
    """
    if "on_tags" in refinement:
        key = "on_tags" if value == "on" else "off_tags"
        return refinement.get(key, {})
    namespace = refinement.get("from_combination")
    if namespace:
        # A combination is exact, or it is not a combination: asking
        # for OpenLOCK without magnets has to exclude the magnetic
        # ones. Requiring the set and sweeping the rest of the
        # namespace says that without needing to know what the rest
        # is — the required tags are exempt from the sweep, and
        # `exclude` names the ones that were too noisy to offer and so
        # must not be swept either.
        return {
            "require": value.split(","),
            "deny_children": [namespace],
            "allow": refinement.get("exclude", []),
        }
    substitute = refinement.get("substitute", {}).get(value, {})
    return {"require": [substitute.get(role_name, value)]}


def _union(predicates: list[dict]) -> dict:
    composed = {}
    for predicate in predicates:
        for name in PREDICATES:
            for tag in predicate.get(name, []):
                tags = composed.setdefault(name, [])
                if tag not in tags:
                    tags.append(tag)
    return composed


def _recommend(
    predicate: dict,
    prefer: list[str],
    find_candidates,
    avoid: list[str] = (),
    first: list[str] = (),
):
    """The best candidate, or None when the query matches nothing.

    Preferred tags are required outright and then dropped one at a time
    from the least wanted, so the recommendation is the most preferred
    part that exists rather than the best of an arbitrary page of
    candidates.

    Avoided tags outrank every preference: the whole search runs first
    with them denied, and only if nothing at all survives does it run
    again without. So a decorated floor stays one of the options — it
    matches the role — but is never the default while a plain one
    exists, even a plain one of the wrong texture.

    `first` outranks both, and is not a ranking: a candidate carrying
    all of it wins whenever one exists, and otherwise the search runs
    as if it were not there. It is for the version of a piece that is
    the only one that fits where one exists — the mirror of a one-bay
    wing — so it must not cost the preferences behind it anything when
    the piece has no such version.
    """
    tiers = [_union([predicate, {"require": list(first)}])] if first else []
    for tier in [*tiers, predicate]:
        found = _recommend_within(tier, prefer, find_candidates, avoid)
        if found is not None:
            return found
    return None


def _recommend_within(predicate: dict, prefer: list[str], find_candidates, avoid):
    """`_recommend` without `first`: avoid, then prefer from the end."""
    # `deny` is an exact-tag test and pieces carry the leaves
    # (`decoration|symbol|air`), so the subtree goes through the sweep.
    searches = [_union([predicate, {"deny_children": list(avoid)}])] if avoid else []
    for base in [*searches, predicate]:
        for kept in range(len(prefer), -1, -1):
            narrowed = _union([base, {"require": prefer[:kept]}])
            candidates = find_candidates(narrowed)
            if candidates:
                return candidates[0]
    return None
