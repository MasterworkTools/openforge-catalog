'use client';

import React, { useState } from 'react';
import {
  GuideChoice,
  GuideRefinement,
  GuideStep,
  askedOf,
  deadAnswers,
  MissingReason,
  nameFor,
  reaches,
  Selections,
} from '@/services/guide-service';

/**
 * The questions. A step is a set of options, one of which is chosen; a
 * refinement is either a toggle or a tag picked from a namespace.
 * Answering either one re-resolves the parts.
 */

/**
 * Which answers are dead, keyed by question.
 *
 * Arrives separately from the resolution and a moment later, because
 * working it out costs several times what the parts cost. Null until
 * it lands, and null means "nothing known to be dead" rather than
 * "nothing is" — so every answer stays clickable in the meantime and
 * the worst case is the honest "nothing matches" on the part itself.
 */
type Unavailable = Record<string, string[]> | null;

/** Why answers are missing, by question then by answer. */
type Because = Record<string, Record<string, MissingReason>> | null;

/**
 * Why one dead answer is dead, in one sentence.
 *
 * Three places need it — the open list's chosen answer, a folded step,
 * and a folded refinement. One renderer rather than three copies,
 * because a test asserting the sentence looks like coverage for every
 * copy of it, so the copies drift and the tests do not say so.
 *
 * `answer` is the answer's label, which only the open list needs —
 * beside a folded one the answer is directly above, so repeating it
 * reads as a stutter. The margin follows from it: the list needs the
 * extra space, the folded callers do not.
 */
function DeadAnswer({ why, answer }: { why?: MissingReason; answer?: string }) {
  if (why?.conflict) {
    return (
      <p className={`${answer ? 'mt-2' : 'mt-1'} text-xs text-red-700`}>
        {answer ? `Your answer, ${answer}, doesn't` : "Doesn't"}{' '}
        {connects(why.conflict)}.
      </p>
    );
  }
  return (
    <p className={`${answer ? 'mt-2' : 'mt-1'} text-xs text-red-700`}>
      {answer ? `Your answer, ${answer}, leaves` : 'Leaves'} no{' '}
      {why?.part ?? 'match'}
      {blame(why, ' — it is')}.
    </p>
  );
}

function connects(conflict: { with: string; part: string }): string {
  return `connect to a ${conflict.with} ${conflict.part.toLowerCase()}`;
}

/**
 * Which answer is responsible, when one is.
 *
 * Shared by the sentence above and the list below, which word it
 * differently — "leaves no wall base — it is your … answer" against
 * "cave — no wall base for your … answer" — but must not disagree
 * about whose answer it was. It is always the person's: blame only ever
 * names a question they answered themselves, because the counterfactual
 * is derived from what they sent, so removing a question still sitting
 * on its recommendation changes nothing and it can never be named. See
 * `_blame` in `openforge/guides/resolve.py`.
 */
function blame(why: MissingReason | undefined, lead: string): string {
  return why?.prompt ? `${lead} your "${why.prompt}" answer` : '';
}

/**
 * What is not on offer, and why.
 *
 * Missing answers are not drawn at all — an answer you cannot pick is
 * not an answer. But "no rough stone floor" is baffling on its own and
 * obvious once you know which choice did it, so the list says what it
 * would have left empty and, where one answer is responsible, which.
 */
function Missing({
  hidden,
  chosen,
  because,
  labels,
}: {
  hidden: string[];
  /**
   * The answer in force, when it is one of the dead ones.
   *
   * It is kept out of `hidden` because its button is still drawn — that
   * is what the section is for — but its *reason* is the one the person
   * most needs. In the state where the build is broken by an answer
   * already given, every other line on screen points somewhere else:
   * the other questions each say "no Wall for your size answer" while
   * the answer actually responsible sits there unremarked.
   */
  chosen?: string | null;
  because?: Record<string, MissingReason>;
  labels: (value: string) => string;
}) {
  // `chosen` is passed only when the answer in force is itself dead, so
  // it is the whole condition for the line below. It used to also
  // require a blame or an empty list, which was unreachable —
  // `_unavailable` writes a `because` entry for every dead value,
  // blamed or not — and wrong if it ever fired, since it tied this
  // line to how many *other* answers were hidden.
  const why = chosen ? because?.[chosen] : undefined;
  if (hidden.length === 0 && !chosen) return null;
  return (
    <>
      {chosen && (
        <DeadAnswer why={why} answer={labels(chosen)} />
      )}
      {hidden.length > 0 && (
        <ul className="mt-2 text-xs text-gray-500 list-none">
          {hidden.map((value) => {
            const reason = because?.[value];
            return (
              <li key={value}>
                {reason?.conflict ? (
                  <>
                    {labels(value)} — doesn&apos;t {connects(reason.conflict)}
                  </>
                ) : (
                  <>
                    {labels(value)} — no {reason?.part ?? 'match'}
                    {blame(reason, ' for')}
                  </>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </>
  );
}

/**
 * The answer in force for one question, preferring the URL over the
 * resolution.
 *
 * A click rewrites the URL immediately and the resolution lands a round
 * trip later, so highlighting from the resolution alone leaves a click
 * looking ignored for as long as the catalog takes. Only the highlight
 * reads this: whether a question counts as answered still comes from the
 * resolution, or clicking would fold the question away as you answered
 * it.
 */
function pickedValue(
  key: string,
  selected: string | null,
  picked?: Selections | null
): string | null {
  return picked && key in picked ? (picked[key] ?? null) : selected;
}

interface GuideStepsProps {
  steps: GuideStep[];
  /** The URL's answers, which lead the resolution between click and response. */
  picked?: Selections | null;
  unavailable?: Unavailable;
  because?: Because;
  /**
   * Which answered question has been reopened, if any.
   *
   * Lifted out of the section that owns it because the column beside
   * it has to know as well: reopening a question puts its explanation
   * back, and a section keeping that to itself could not say so.
   */
  opened?: string | null;
  onOpenChange?: (key: string | null) => void;
  onSelect: (key: string, value: string | null) => void;
}

export function GuideSteps({
  steps,
  picked,
  unavailable,
  because,
  opened,
  onOpenChange,
  onSelect,
}: GuideStepsProps) {
  return (
    <div className="guide-steps">
      {steps.map((step) => {
        const dead = deadAnswers(step, unavailable);
        const why = because?.[step.key] ?? step.because;
        return step.selected === null ? (
          <OpenStep
            key={step.key}
            step={step}
            dead={dead}
            because={why}
            inForce={pickedValue(step.key, step.selected, picked)}
            onSelect={onSelect}
          />
        ) : (
          <AnsweredStep
            key={step.key}
            step={step}
            dead={dead}
            because={why}
            open={opened === step.key}
            inForce={pickedValue(step.key, step.selected, picked)}
            onOpenChange={onOpenChange}
            onSelect={onSelect}
          />
        );
      })}
    </div>
  );
}

/**
 * A question still being asked: every answer, laid out to be read.
 */
function OpenStep({
  step,
  dead,
  because,
  inForce,
  onSelect,
}: {
  step: GuideStep;
  dead: string[];
  because?: Record<string, MissingReason>;
  /** The answer the URL holds, which leads the resolution. */
  inForce: string | null;
  onSelect: (key: string, value: string | null) => void;
}) {
  const live = step.options.filter((option) => !dead.includes(option.key));
  return (
    <section className="mb-8">
      <h2 id={`step-${step.key}`} className="text-xl font-bold mb-3">
        {step.prompt}
      </h2>
      {/* Tied to the heading so a screen reader announces which
          question these buttons answer. */}
      <div
        role="group"
        aria-labelledby={`step-${step.key}`}
        className="flex flex-col gap-2"
      >
        {live.map((option) => (
          <Answer
            key={option.key}
            label={option.title}
            image={option.image}
            chosen={inForce === option.key}
            recommended={step.recommended === option.key}
            // Recommended and in force only while nothing has been
            // picked; once it has, it is a choice rather than a guess.
            assumed={inForce === null && step.recommended === option.key}
            onPick={() => onSelect(step.key, option.key)}
          />
        ))}
      </div>
      <Missing
        hidden={dead}
        because={because}
        labels={(value) =>
          step.options.find((o) => o.key === value)?.title ?? value
        }
      />
    </section>
  );
}

/**
 * A question already answered, collapsed to one line.
 *
 * The wizard is a column of questions and it grows as you go, so a
 * question that is settled keeps only what it settled. Clicking it
 * reopens it — the answer is the control, which is why it is a button
 * rather than a heading with an edit link beside it.
 */
function AnsweredStep({
  step,
  dead,
  because,
  open,
  inForce,
  onOpenChange,
  onSelect,
}: {
  step: GuideStep;
  dead: string[];
  because?: Record<string, MissingReason>;
  open: boolean;
  /** The answer the URL holds, which leads the resolution. */
  inForce: string | null;
  onOpenChange?: (key: string | null) => void;
  onSelect: (key: string, value: string | null) => void;
}) {
  // From the answer in force rather than the resolved one, or changing an
  // answer folds the question back showing the answer you just replaced.
  const chosen = step.options.find((option) => option.key === inForce);
  // The answer in force is always drawn, dead or not: it is the one
  // thing this section is here to show, and hiding it would leave a
  // reopened question looking as though it was never answered.
  const live = step.options.filter(
    (option) => option.key === step.selected || !dead.includes(option.key)
  );
  // The answer in force, when it is the one that broke the build, and
  // null otherwise. Both branches of this component ask it — the
  // reopened one to explain the answer beside the choices, the folded
  // one to explain it under the label — and they must not be able to
  // disagree. Named for the value it holds rather than the question it
  // answers, because one branch indexes `because` with it.
  const deadSelection =
    step.selected && dead.includes(step.selected) ? step.selected : null;

  if (open) {
    return (
      <section className="mb-8">
        <h2 id={`step-${step.key}`} className="text-xl font-bold mb-3">
          {step.prompt}
        </h2>
        <div
          role="group"
          aria-labelledby={`step-${step.key}`}
          className="flex flex-col gap-2"
        >
          {live.map((option) => (
            <Answer
              key={option.key}
              label={option.title}
              image={option.image}
              chosen={inForce === option.key}
              recommended={step.recommended === option.key}
              onPick={() => {
                onOpenChange?.(null);
                // Re-picking the current answer would rewrite the same
                // URL and re-resolve it for no change.
                if (step.selected !== option.key) {
                  onSelect(step.key, option.key);
                }
              }}
            />
          ))}
        </div>
        <Missing
          hidden={dead.filter((value) => value !== step.selected)}
          chosen={deadSelection}
          because={because}
          labels={(value) =>
            step.options.find((o) => o.key === value)?.title ?? value
          }
        />
      </section>
    );
  }

  return (
    <section className="mb-3">
      <button
        type="button"
        onClick={() => onOpenChange?.(step.key)}
        aria-expanded={false}
        className="w-full text-left rounded border border-gray-200 px-3 py-2 hover:border-gray-400"
      >
        <span className="block text-xs uppercase tracking-wide text-gray-500">
          {step.prompt}
        </span>
        <span className="block font-semibold">
          {chosen?.title ?? inForce}
        </span>
      </button>
      {/* Same as a folded refinement, and for the same reason: an
          answer that emptied a part folded to a tidy label while every
          *other* question listed its absent answers and blamed
          something else. A step was the case actually reported. */}
      {deadSelection && (
        <DeadAnswer why={because?.[deadSelection]} />
      )}
    </section>
  );
}

/**
 * How an answer is outlined: chosen, assumed, or neither.
 *
 * Dashed for assumed, not solid — that is what the parts are being
 * built from, but nobody has said so yet, and drawing it like a
 * choice someone made would be a lie about the state.
 */
function answerBorder(chosen: boolean, assumed?: boolean): string {
  if (chosen) return 'border-blue-600 bg-blue-50 font-semibold';
  if (assumed) return 'border-blue-400 border-dashed bg-blue-50/40';
  return 'border-gray-300';
}

/**
 * One answer to one question, whatever kind of question it is.
 *
 * Every answer drawn here is one you can pick. The ones the catalog
 * has nothing for never reach this — see `Missing`.
 */
function Answer({
  label,
  hint,
  image,
  chosen,
  recommended,
  assumed,
  onPick,
}: {
  label: string;
  /** What this answer is, when the catalog has something to say. */
  hint?: string;
  image?: string;
  chosen: boolean;
  /** Marked as the one to pick if you have no opinion. */
  recommended?: boolean;
  /** Recommended *and* in force, because nothing else was chosen. */
  assumed?: boolean;
  onPick: () => void;
}) {
  return (
    <button
      type="button"
      aria-pressed={chosen}
      title={hint}
      onClick={onPick}
      className={`border rounded p-3 text-left ${answerBorder(chosen, assumed)}`}
    >
      {image && <AnswerImage key={image} src={image} />}
      {label}
      {recommended && (
        <span className="ml-2 text-xs font-normal text-blue-700">
          Recommended
        </span>
      )}
    </button>
  );
}

/** Gone rather than a broken icon when the file is not on the host yet. */
function AnswerImage({ src }: { src: string }) {
  const [broken, setBroken] = useState(false);
  if (broken) return null;
  return (
    <img
      src={src}
      alt=""
      loading="lazy"
      className="mb-2 block aspect-square w-32 rounded object-cover bg-gray-100"
      onError={() => setBroken(true)}
    />
  );
}

/** A hand-picked part, and the role it fills. */
interface Override {
  /** What the undo clears, which may not be the question's own role. */
  role: string;
  /** The role's own name, since one question can admit several. */
  title: string;
  part: string;
}

/** The pins a question admits, and whether they are all it decided. */
interface Admission {
  pins: Override[];
  /** It admits a pin and has nothing else left to decide. */
  overridden: boolean;
}

/**
 * The pins each question admits — the first to reach a role owns it —
 * and whether they leave it nothing else to decide.
 */
function overrides(
  asked: GuideRefinement[],
  pinnedByRole: Record<string, string>,
  roles: Record<string, string>
): (refinement: GuideRefinement) => Admission {
  const owned = new Map<string, Override[]>();
  for (const [role, part] of Object.entries(pinnedByRole)) {
    const owner = asked.find((refinement) => reaches(refinement, role));
    if (!owner) continue;
    const pin = { role, title: roles[role], part };
    owned.set(owner.key, [...(owned.get(owner.key) ?? []), pin]);
  }
  return (refinement) => {
    const pins = owned.get(refinement.key) ?? [];
    const decides = Object.keys(roles).filter((role) =>
      reaches(refinement, role)
    );
    return {
      pins,
      // An answer greys only beside a pin that replaced it.
      overridden:
        pins.length > 0 && decides.every((r) => Object.hasOwn(pinnedByRole, r)),
    };
  };
}

interface GuideRefinementsProps {
  refinements: GuideRefinement[];
  /** The URL's answers, which lead the resolution between click and response. */
  picked?: Selections | null;
  unavailable?: Unavailable;
  because?: Because;
  /** The one answered question reopened, shared with the steps. */
  opened?: string | null;
  onOpenChange?: (key: string | null) => void;
  onSelect: (key: string, value: string | null) => void;
  /** Hand-picked parts: the role each fills, to the blueprint's name. */
  pinnedByRole: Record<string, string>;
  /** The roles this build has parts for, by their own names. */
  roles: Record<string, string>;
  onUnpin: (role: string) => void;
}

export function GuideRefinements({
  refinements,
  picked,
  unavailable,
  because,
  pinnedByRole,
  roles,
  onUnpin,
  opened,
  onOpenChange,
  onSelect,
}: GuideRefinementsProps) {
  const deadFor = (refinement: GuideRefinement) =>
    deadAnswers(refinement, unavailable);
  const becauseFor = (refinement: GuideRefinement) =>
    because?.[refinement.key] ?? refinement.because;
  // A section left with nothing is never headed.
  const asked = askedOf(refinements, unavailable);
  if (asked.length === 0) return null;
  const overrideFor = overrides(asked, pinnedByRole, roles);
  // A section each, in document order. A question is its own section
  // headed by its own prompt — "Change anything" over the lot of them
  // said nothing and made four unrelated questions look like one.
  //
  // A `group` joins several into one section under a shared heading,
  // for the ones that really are a single decision: which clip the
  // bases use, and then its variants.
  const sections: {
    id: string;
    name: string;
    grouped: boolean;
    of: GuideRefinement[];
  }[] = [];
  for (const refinement of asked) {
    const last = sections[sections.length - 1];
    if (refinement.group && last?.grouped && last.name === refinement.group) {
      last.of.push(refinement);
      continue;
    }
    sections.push({
      // Keyed by the first question in it, not by the heading: two
      // groups can legitimately carry the same name, and two ungrouped
      // questions can share a prompt. No shipped guide does either
      // today — `wall.yaml` has one "Other options" — so the case lives
      // in the fixtures rather than in a fixture file. A name-keyed
      // section meant a duplicate React key and a duplicate DOM id, so
      // `aria-labelledby` pointed at whichever heading rendered first.
      id: refinement.key,
      name: refinement.group ?? refinement.prompt,
      grouped: Boolean(refinement.group),
      of: [refinement],
    });
  }
  return (
    <>
      {sections.map((section) => (
        <RefinementGroup
          key={section.id}
          id={section.id}
          name={section.name}
          // A lone question's prompt is already the heading, so
          // repeating it inside would ask it twice.
          showPrompts={section.grouped}
          refinements={section.of}
          picked={picked}
          deadFor={deadFor}
          becauseFor={becauseFor}
          overrideFor={overrideFor}
          onUnpin={onUnpin}
          opened={opened}
          onOpenChange={onOpenChange}
          onSelect={onSelect}
        />
      ))}
    </>
  );
}

/** A hand-picked part filling a role, and the way back. */
function PinnedOverride({
  part,
  title,
  onUndo,
}: {
  part: string;
  /** The role's own name, since one question can admit several. */
  title: string;
  onUndo: () => void;
}) {
  return (
    <div className="mt-1 rounded border border-blue-200 bg-blue-50 px-2 py-1.5">
      {/* The label takes the prompt's treatment so the role keeps the
          full width; together on one line the role is what wraps. */}
      <span className="block text-xs uppercase tracking-wide text-blue-700">
        Custom Selection
      </span>
      <div className="flex items-baseline justify-between gap-2">
        <span className="font-semibold text-blue-700">{title}</span>
        <button
          type="button"
          onClick={onUndo}
          aria-label={`undo ${title}`}
          className="underline text-blue-700 shrink-0 text-xs"
        >
          undo
        </button>
      </div>
      {/* A filename is one long token, so it breaks anywhere. */}
      {/* Darker than muted text elsewhere: on this panel's blue it is
          the difference between 4.44 and 6.94 against AA's 4.5. */}
      <div className="mt-0.5 break-all leading-snug text-xs text-gray-600">
        {part}
      </div>
    </div>
  );
}

function RefinementGroup({
  id,
  name,
  showPrompts,
  refinements,
  picked,
  deadFor,
  becauseFor,
  overrideFor,
  onUnpin,
  opened,
  onOpenChange,
  onSelect,
}: {
  /** Unique per section; the heading text is not, so it cannot key the id. */
  id: string;
  name: string;
  showPrompts: boolean;
  refinements: GuideRefinement[];
  /** The URL's answers, which lead the resolution. */
  picked?: Selections | null;
  deadFor: (refinement: GuideRefinement) => string[];
  becauseFor: (
    refinement: GuideRefinement
  ) => Record<string, MissingReason> | undefined;
  /** The pins this question admits, and what it has left to decide. */
  overrideFor: (refinement: GuideRefinement) => Admission;
  onUnpin: (role: string) => void;
  opened?: string | null;
  onOpenChange?: (key: string | null) => void;
  onSelect: (key: string, value: string | null) => void;
}) {
  const headingId = `refinements-${id}`;
  // Only an answer that is dead needs explaining; a live one speaks.
  const whyFor = (refinement: GuideRefinement) =>
    refinement.selected && deadFor(refinement).includes(refinement.selected)
      ? becauseFor(refinement)?.[refinement.selected]
      : undefined;
  return (
    <section className="guide-refinements mb-8">
      <h2 id={headingId} className="text-xl font-bold mb-3">
        {name}
      </h2>
      <div className="flex flex-col gap-3">
        {refinements.map((refinement) => {
          const { pins, overridden } = overrideFor(refinement);
          const note = pins.map((pin) => (
            <PinnedOverride
              key={pin.role}
              part={pin.part}
              title={pin.title}
              onUndo={() => onUnpin(pin.role)}
            />
          ));
          const wrap = (question: React.ReactNode) => (
            <div key={refinement.key}>
              {question}
              {note}
            </div>
          );
          // Answering closes whatever was open, so the next question is.
          const answer = (key: string, value: string | null) => {
            onOpenChange?.(null);
            onSelect(key, value);
          };
          // A yes/no is a box whether or not it has been answered, so it
          // never folds and never opens — the click is the answer.
          if (refinement.on_tags) {
            return wrap(
              <Toggle
                refinement={refinement}
                showPrompt={showPrompts}
                why={whyFor(refinement)}
                inForce={pickedValue(
                  refinement.key,
                  refinement.selected,
                  picked
                )}
                onSelect={answer}
              />
            );
          }
          // Answered and not reopened: folded to its answer, exactly
          // as a settled step is. Clicking it opens it again.
          if (refinement.selected !== null && opened !== refinement.key) {
            return wrap(
              <AnsweredRefinement
                refinement={refinement}
                showPrompt={showPrompts}
                why={whyFor(refinement)}
                inForce={pickedValue(refinement.key, refinement.selected, picked)}
                overridden={overridden}
                onOpen={() => onOpenChange?.(refinement.key)}
              />
            );
          }
          // A closed list is a question you can answer by looking at
          // it, so it gets buttons like a step. The open namespace has
          // no list to show and stays a text box.
          return wrap(
            refinement.choices?.length ? (
              <ChoicePicker
                refinement={refinement}
                showPrompt={showPrompts}
                labelledBy={headingId}
                dead={deadFor(refinement)}
                because={becauseFor(refinement)}
                inForce={pickedValue(refinement.key, refinement.selected, picked)}
                displaced={pins.length > 0}
                onSelect={answer}
              />
            ) : (
              <NamespacePicker
                refinement={refinement}
                showPrompt={showPrompts}
                onSelect={answer}
              />
            )
          );
        })}
      </div>
    </section>
  );
}

/**
 * What a settled refinement reads as, folded to one line.
 *
 * A choice from a list carries its own label; a raw tag from the open
 * namespace box is the best there is until that box is retired.
 */
function answerLabel(
  refinement: GuideRefinement,
  chosen: GuideChoice | undefined
): string {
  if (chosen) return labelFor(chosen);
  return refinement.selected ?? '';
}

/**
 * A settled question, folded to its answer.
 *
 * The same shape as a settled step, and for the same reason: the
 * column grows as you go, and a question that is answered keeps only
 * what it answered. Clicking it opens it again, which is also how you
 * clear it — the answers inside toggle.
 */
function AnsweredRefinement({
  refinement,
  showPrompt,
  why,
  inForce,
  overridden,
  onOpen,
}: {
  refinement: GuideRefinement;
  showPrompt: boolean;
  /** This question admits a pin and has nothing else left to decide. */
  overridden: boolean;
  /** The answer the URL holds, which leads the resolution. */
  inForce: string | null;
  /**
   * Why this answer empties a part, when it does.
   *
   * A settled question folds to its answer, so an answer that broke the
   * build folded to a tidy label with nothing beside it — while every
   * *other* question listed its own absent answers and blamed something
   * else. This is the one line that points at the answer responsible.
   */
  why?: MissingReason;
  onOpen: () => void;
}) {
  const chosen = refinement.choices?.find((choice) => choice.tag === inForce);
  const answer = answerLabel(refinement, chosen);
  return (
    <div>
      <button
        type="button"
        onClick={onOpen}
        aria-expanded={false}
        className="w-full text-left rounded border border-gray-200 px-3 py-2 hover:border-gray-400"
      >
        {showPrompt && (
          <span className="block text-xs uppercase tracking-wide text-gray-500">
            {refinement.prompt}
          </span>
        )}
        <span
          className={`block font-semibold ${
            overridden ? 'text-gray-500' : ''
          }`}
        >
          {answer}
        </span>
      </button>
      {why && <DeadAnswer why={why} />}
    </div>
  );
}

/**
 * A refinement with a closed list of answers, drawn as the step
 * options are drawn — because to the person answering it is the same
 * kind of question, and the only reason it is a refinement is that it
 * applies to whatever parts happen to be in play.
 *
 * Picking the selected answer again clears it, which is how you get
 * back to "no preference" without a separate control — unless a pin is
 * displacing it, where that click means "undo my pick" and clearing the
 * answer would leave the question with nothing to fold to.
 */
function ChoicePicker({
  refinement,
  showPrompt,
  labelledBy,
  dead,
  because,
  inForce,
  displaced,
  onSelect,
}: {
  refinement: GuideRefinement;
  /** False when the section heading is already this question. */
  showPrompt: boolean;
  /** A pin is standing in for this answer, so re-picking releases it. */
  displaced: boolean;
  /** The section heading, to name the group by when it is. */
  labelledBy: string;
  dead: string[];
  because?: Record<string, MissingReason>;
  /** The answer the URL holds, which leads the resolution. */
  inForce: string | null;
  onSelect: (key: string, value: string | null) => void;
}) {
  // Named by its own prompt when it has one, and by the section
  // heading when the heading *is* its prompt — rather than a hidden
  // copy of the same words, which a screen reader would read twice.
  const heading = showPrompt ? `refinement-${refinement.key}` : labelledBy;
  const live = (refinement.choices ?? []).filter(
    (choice) => choice.tag === refinement.selected || !dead.includes(choice.tag)
  );
  return (
    <section aria-labelledby={heading}>
      {showPrompt && (
        <h3 id={heading} className="font-semibold mb-2">
          {refinement.prompt}
        </h3>
      )}
      <div role="group" aria-labelledby={heading} className="flex flex-col gap-1">
        {live.map((choice) => {
          const chosen = inForce === choice.tag;
          return (
            <Answer
              key={choice.tag}
              label={labelFor(choice)}
              hint={choice.blurb}
              chosen={chosen}
              recommended={refinement.recommended === choice.tag}
              assumed={
                inForce === null && refinement.recommended === choice.tag
              }
              onPick={() =>
                onSelect(
                  refinement.key,
                  chosen && !displaced ? null : choice.tag
                )
              }
            />
          );
        })}
      </div>
      <Missing
        hidden={dead.filter((tag) => tag !== refinement.selected)}
        chosen={
          refinement.selected && dead.includes(refinement.selected)
            ? refinement.selected
            : null
        }
        because={because}
        labels={(tag) => {
          const choice = refinement.choices?.find((c) => c.tag === tag);
          return choice ? labelFor(choice) : tag;
        }}
      />
    </section>
  );
}

/**
 * An answer's name, and the count behind it.
 *
 * The count separates two answers that otherwise look equally good. A
 * curated title is the whole label without one: the author wrote what
 * they wanted the button to say.
 */
function labelFor(choice: GuideChoice): string {
  if (choice.title) return choice.title;
  const pretty = nameFor(choice);
  return choice.count === undefined ? pretty : `${pretty} (${choice.count})`;
}

function Toggle({
  refinement,
  showPrompt,
  why,
  inForce,
  onSelect,
}: {
  refinement: GuideRefinement;
  /** False when the section heading is already this question. */
  showPrompt: boolean;
  /** The answer the URL holds, which leads the resolution. */
  inForce: string | null;
  why?: MissingReason;
  onSelect: (key: string, value: string | null) => void;
}) {
  // Unanswered means the recommendation, or no, so it is drawn as
  // answered: a yes/no question with no answer yet still has one. A
  // question the catalog cannot answer yes to is dropped by the caller
  // rather than shown as a no nobody can change.
  const value = inForce ?? refinement.recommended ?? 'off';
  const on = value === 'on';
  const title = on
    ? (refinement.on_title ?? 'Yes')
    : (refinement.off_title ?? 'No');
  return (
    <div>
      <button
        type="button"
        aria-pressed={on}
        aria-label={showPrompt ? undefined : `${refinement.prompt}: ${title}`}
        onClick={() => onSelect(refinement.key, on ? 'off' : 'on')}
        className="w-full text-left rounded border border-gray-200 px-3 py-2 hover:border-gray-400"
      >
        {showPrompt && (
          <span className="block text-xs uppercase tracking-wide text-gray-500">
            {refinement.prompt}
          </span>
        )}
        <span className="block font-semibold">
          {title}
          {value === refinement.recommended && (
            <span className="ml-2 text-xs font-normal text-blue-700">
              Recommended
            </span>
          )}
        </span>
      </button>
      {why && <DeadAnswer why={why} />}
    </div>
  );
}

/**
 * A namespace refinement with no answers to show, as a text box.
 *
 * The fallback, not the norm. The catalog *does* now answer "which of
 * these tags do the candidates carry" — `_derive_choices` does it for
 * every namespace refinement, and the answer usually goes to
 * `ChoicePicker` instead. Usually, not always: a derivation comes
 * back empty when the parts it applies to match nothing, and the wall
 * fixture reaches that — a one-piece wall with DragonLock side clips
 * has no clip combinations to offer, because no such wall exists.
 *
 * So it is deliberately plain, and typing a tag here is a long shot
 * rather than the intended route. The backend rejects a tag from the
 * wrong namespace.
 */
function NamespacePicker({
  refinement,
  showPrompt,
  onSelect,
}: {
  refinement: GuideRefinement;
  /** False when the section heading is already this question. */
  showPrompt: boolean;
  onSelect: (key: string, value: string | null) => void;
}) {
  const box = (
    <input
      type="text"
      // Named either by the visible label or by `aria-label`, never
      // by a hidden copy of the heading above it.
      aria-label={showPrompt ? undefined : refinement.prompt}
      className="border border-gray-300 rounded px-2 py-1"
      // A combination refinement has no `from_namespace`, and reaching
      // here at all means its derivation found nothing — so the
      // placeholder read "undefined|..." on the one path where this
      // box is most likely to be seen.
      placeholder={`${refinement.from_namespace ?? refinement.from_combination ?? 'tag'}|...`}
      defaultValue={refinement.selected ?? ''}
      onBlur={(e) => onSelect(refinement.key, e.target.value.trim() || null)}
      // Enter commits, by handing the work to the blur above. There is
      // no form here to submit, so without this the only way to apply
      // what you typed is to click somewhere else — which is not what
      // a text box in a wizard leads you to expect.
      onKeyDown={(e) => {
        if (e.key === 'Enter') e.currentTarget.blur();
      }}
    />
  );
  if (!showPrompt) return box;
  return (
    <label className="flex items-center gap-2">
      <span>{refinement.prompt}</span>
      {box}
    </label>
  );
}
