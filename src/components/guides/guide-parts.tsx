'use client';

import React, { useCallback, useRef, useState } from 'react';
import {
  GuidePart,
  GuideRefinement,
  impliedBy,
  isFitting,
  LEFT_OUT,
  pinKey,
} from '@/services/guide-service';
import {
  START_VIEW,
  stepView,
  useDragRotation,
  viewFor,
} from '@/hooks/use-drag-rotation';
import { ConfigTags } from '@/types';
import { downloadFiles, downloadUrl } from '@/utils/blueprint-utils';
import { downloadOnePiece, OnePiece, onePieceParts } from '@/utils/one-piece';
import PartSelectionModal from '../part-selection-modal';
import { GuideSprite } from './guide-sprite';
import { SpriteControls } from '../sprite-controls';

interface GuidePartsProps {
  parts: GuidePart[];
  /**
   * The questions, so that picking a part by hand can bring the ones
   * it answers into line with what was picked.
   */
  refinements?: GuideRefinement[];
  /**
   * How many pieces each role could have been, when it is known.
   * Arrives with availability, a moment after the parts.
   */
  options?: Record<string, number> | null;
  /**
   * Whose catalog dialog is open, by role.
   *
   * Held by the page rather than here, because the questions on the
   * left open it too: answering "towne" is where you find out there
   * are six of them, so that is one of the places to offer them.
   *
   * A role and not a part: the part is re-read from this list on every
   * render, so the dialog cannot go on describing a resolution that
   * has been replaced underneath it.
   */
  inspecting?: string | null;
  onInspect: (role: string | null) => void;
  /** Roles with a hand-picked part, per `admissions()`. */
  pinnedRoles: string[];
  /** Pinned roles a question admits: the card shows no undo for these. */
  admitted: string[];
  onUnpin: (role: string) => void;
  /**
   * Several answers at once. Picking a part settles the pin and the
   * questions that part answers, and those have to be one write — the
   * URL is the state, and two writes would lose the first.
   */
  onSelectAll: (changes: Record<string, string | null>) => void;
}

/**
 * The answer: the pieces to print, stacked the way they stack.
 *
 * A base sits under the piece it carries, so it is drawn under it —
 * `under` says which. Everything is drawn from the same angle, because
 * the question a parts list has to answer at a glance is whether these
 * pieces go together, and you cannot see that if each one is turned a
 * different way.
 *
 * Drag anywhere in the list to turn them, and they all turn together
 * for the same reason — a list where one piece faced a different way
 * would be answering a different question. The angle is shared by
 * name, so sheets that order their frames differently still line up.
 *
 * Every piece shows its tags. A guide recommending the wrong thing is
 * far easier to diagnose from the tags than from the filename, and
 * while the guides are being written that is most of what this page is
 * for.
 */
export function GuideParts({
  parts,
  refinements = [],
  options,
  inspecting = null,
  onInspect,
  pinnedRoles,
  admitted,
  onUnpin,
  onSelectAll,
}: GuidePartsProps) {
  // `string` rather than the ring's own type: this also holds `top` and
  // `bottom`, which are not on the ring, and `SpriteControls` hands
  // angle names back as plain strings.
  // front-left, not front: a wall or a floor tile seen face-on is close
  // to a flat rectangle, and the three-quarter view shows the top face
  // and one side, which is what tells you what you are printing.
  const [view, setView] = useState<string>(START_VIEW);
  // Where the drag began, so each move is measured from there rather
  // than accumulating rounding as the pointer travels.
  const viewAtStart = useRef(view);
  // Whether this gesture turned anything. The picture is also a button
  // that opens the tag search, and letting go after a drag must not
  // count as a click on it.
  const turned = useRef(false);

  const onStart = useCallback(() => {
    viewAtStart.current = view;
    turned.current = false;
  }, [view]);
  const onHorizontal = useCallback((steps: number) => {
    if (steps !== 0) turned.current = true;
    setView(stepView(viewAtStart.current, steps));
  }, []);
  const onVertical = useCallback((face: 'top' | 'bottom') => {
    turned.current = true;
    setView(face);
  }, []);
  const { handleMouseDown, isDragging } = useDragRotation({
    onStart,
    onHorizontal,
    onVertical,
  });

  const swallowDragClick = useCallback((e: React.MouseEvent) => {
    if (!turned.current) return;
    e.stopPropagation();
    e.preventDefault();
    turned.current = false;
  }, []);

  // A corner's two wings can be the same file: download it once.
  const urls = [
    ...new Set(
      parts.flatMap((part) =>
        part.blueprint ? [downloadUrl(part.blueprint.id)] : []
      )
    ),
  ];
  const repeats = repeatsOf(parts);
  const joined = onePieceParts(parts);
  // Re-read every render, so the dialog describes the resolution on
  // screen rather than the one it was opened on.
  const inspected = parts.find((part) => part.role === inspecting) ?? null;
  if (parts.length === 0) return null;

  return (
    <section className="guide-parts mb-8">
      <h2 className="text-xl font-bold mb-3">What to print</h2>
      {/* Pieces and controls side by side, and stacked when there is
          not room for both — `flex-wrap` rather than a breakpoint,
          because what matters is whether *this column* is wide enough
          and the column's width depends on the window, the questions
          beside it and how many pieces the build has. */}
      <div className="flex flex-wrap items-start gap-6">
        {/* The whole list is the handle, not each picture: you are
            turning the build, not a piece of it. */}
        <div
          onMouseDown={handleMouseDown}
          onClickCapture={swallowDragClick}
          className={`flex flex-wrap gap-6 items-start select-none ${
            isDragging ? 'cursor-grabbing' : 'cursor-grab'
          }`}
        >
          {stacks(parts).map((stack) => (
            <div key={stack[0].role} className="flex flex-col gap-1">
              {stack.map((part) => (
                <Part
                  key={part.role}
                  part={part}
                  view={view}
                  options={options?.[part.role]}
                  repeat={repeats.get(part.role)}
                  onInspect={onInspect}
                  pinned={pinnedRoles.includes(part.role)}
                  onUndo={
                    admitted.includes(part.role)
                      ? undefined
                      : () => onUnpin(part.role)
                  }
                  onLeaveOut={() =>
                    onSelectAll({ [pinKey(part.role)]: LEFT_OUT })
                  }
                  onPutBack={() => onUnpin(part.role)}
                />
              ))}
            </div>
          ))}
        </div>
        {/* The widget is here to be seen as much as used: dragging is
            not discoverable, and a flattened cube offering "front,
            left, top" says the pictures turn without anyone reading a
            line of help text. */}
        <div className="flex flex-col gap-3">
          <SpriteControls view={view} onView={setView} />
          <p className="text-xs text-gray-500 max-w-[10rem]">
            Pick a side, or drag the pieces. They all turn together.
          </p>
          {joined && (
            <OnePieceButton
              // A new build starts without the last one's error.
              key={Object.values(joined).map((file) => file.url).join()}
              joined={joined}
              parts={parts}
            />
          )}
          {urls.length > 0 && (
            <button
              type="button"
              className="border border-gray-300 rounded px-3 py-2 text-sm"
              onClick={() => downloadFiles(urls)}
            >
              Download{' '}
              {urls.length === 1 ? 'the file' : `all ${urls.length} files`}
            </button>
          )}
        </div>
      </div>
      <PartSelectionModal
        isOpen={inspected !== null}
        onClose={() => onInspect(null)}
        partName={inspected ? `${inspected.title} (${inspected.role})` : ''}
        // What the guide actually resolved, not a wider set. Opening
        // on your own wall is the useful place to start looking for
        // another one — and the restrictions that are only a
        // preference come off from inside, a chip at a time.
        configValues={inspected ? asConfigTags(inspected.query) : null}
        removable={inspected?.relaxable ?? []}
        // Open on the piece that was clicked. You were looking at it;
        // the dialog should not make you find it again.
        initialMd5={inspected?.blueprint?.file_md5 ?? null}
        onPartSelected={
          inspected
            ? (_name, blueprint) => {
                onSelectAll({
                  [pinKey(inspected.role)]: blueprint.file_md5,
                  // What was picked is now the answer to the questions
                  // it answers, or the page would show a rough stone
                  // wall beside the word "dungeon stone".
                  ...impliedBy(blueprint, inspected.role, refinements),
                });
                onInspect(null);
              }
            : undefined
        }
      />
    </section>
  );
}

/**
 * Saves the floor, wall and base joined into one STL, and every other
 * part (a door, a pane) as its own file beside it.
 */
function OnePieceButton({
  joined,
  parts,
}: {
  joined: OnePiece;
  parts: GuidePart[];
}) {
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const rest = [
    ...new Set(
      parts.flatMap((part) =>
        part.blueprint && !(part.role in joined)
          ? [downloadUrl(part.blueprint.id)]
          : []
      )
    ),
  ];
  const download = async () => {
    // Before the await, while the click still counts as the user's.
    if (rest.length > 0) downloadFiles(rest);
    setBusy(true);
    setFailed(false);
    try {
      await downloadOnePiece(joined);
    } catch (e) {
      console.error('Error joining the one-piece print:', e);
      setFailed(true);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="flex flex-col gap-1 max-w-[10rem]">
      <button
        type="button"
        disabled={busy}
        className="border border-blue-700 bg-blue-50 rounded px-3 py-2 text-sm font-semibold"
        onClick={download}
      >
        {busy ? 'Joining…' : 'Download as one piece'}
      </button>
      {failed && (
        <p role="alert" className="text-xs text-red-700">
          The parts could not be joined. Download them separately instead.
        </p>
      )}
    </div>
  );
}

/**
 * A role's predicate, in the shape the part-selection modal seeds its
 * tag search from.
 *
 * Every term the search can act on — four of the five. `accept` is
 * the exception and the body says why. The tag tree can only add and
 * remove exact tags, so a sweep stays as it arrived while you explore
 * around it, which is the right way round: the sweep is what keeps
 * the arrow slits and the curved corners out, and those are their own
 * builds rather than alternatives to this one.
 */
function asConfigTags(query: GuidePart['query']): ConfigTags {
  const tags = (names?: string[]) => (names ?? []).map((tag) => ({ tag }));
  // `accept` is deliberately not passed. The tag search has no subtree
  // predicate — `processConfigValues` reads require, deny,
  // deny_children and allow, and drops anything else — so sending it
  // would seed the modal wider than intended. No guide uses `accept`
  // yet; the day one does, the search needs the predicate before this
  // line changes.
  return {
    require: tags(query.require),
    deny: tags(query.deny),
    deny_children: tags(query.deny_children),
    allow: tags(query.allow),
  };
}

/**
 * Parts grouped into the piles they physically make.
 *
 * A part with `under: floor` belongs beneath the floor, so it joins
 * that pile rather than starting its own. Order within a pile is
 * top-down, which is the order they are drawn in. A part whose `under`
 * names a role not in this list stands on its own rather than
 * disappearing.
 *
 * A fitting is the exception, and `under` means something else for it:
 * a door is not a layer beneath the wall, it is the piece that goes in
 * it. So it takes a pile of its own, which the walked order puts
 * beside the wall rather than between the wall and its base.
 */
function stacks(parts: GuidePart[]): GuidePart[][] {
  const byRole = new Map(parts.map((part) => [part.role, part]));
  const piles = new Map<string, GuidePart[]>();

  for (const part of parts) {
    const owner = isFitting(part.role) ? undefined : part.under;
    const top = owner && byRole.has(owner) ? owner : part.role;
    if (!piles.has(top)) piles.set(top, [byRole.get(top)!]);
    if (top !== part.role) piles.get(top)!.push(part);
  }
  return [...piles.values()];
}

/**
 * For each part whose file another part also uses: how many to print
 * on the first of them, and which part it copies on the rest.
 */
function repeatsOf(parts: GuidePart[]): Map<string, Repeat> {
  const byFile = new Map<string, GuidePart[]>();
  for (const part of parts) {
    if (!part.blueprint) continue;
    const same = byFile.get(part.blueprint.id) ?? [];
    byFile.set(part.blueprint.id, [...same, part]);
  }
  const repeats = new Map<string, Repeat>();
  for (const [first, ...rest] of byFile.values()) {
    if (rest.length === 0) continue;
    repeats.set(first.role, { copies: rest.length + 1 });
    for (const part of rest) repeats.set(part.role, { sameAs: first.title });
  }
  return repeats;
}

type Repeat = { copies: number } | { sameAs: string };

function Part({
  part,
  view,
  options,
  repeat,
  onInspect,
  pinned,
  onUndo,
  onLeaveOut,
  onPutBack,
}: {
  part: GuidePart;
  view: string;
  /** How many pieces this role could have been, when it is known. */
  options?: number;
  /** Set when another part in the list uses the same file. */
  repeat?: Repeat;
  /** Opens the catalog dialog on this part's role. */
  onInspect: (role: string) => void;
  /** Has a hand-picked part, per `admissions()`. */
  pinned: boolean;
  /** Present only when no question on screen carries this pin. */
  onUndo?: () => void;
  onLeaveOut: () => void;
  onPutBack: () => void;
}) {
  return (
    <div className="border border-gray-300 rounded p-3 w-64">
      {/* Across the top, bordered and in red, because the whole point
          of it is to be noticed: without it the page quietly hands you
          one of six towne walls and never mentions the other five.
          Only when there is a choice — one piece behind the answer is
          the guide having decided. */}
      {options !== undefined && options > 1 && (
        <button
          type="button"
          onClick={() => onInspect(part.role)}
          className="w-full mb-3 rounded border-2 border-red-600 bg-red-50 px-2 py-1 text-sm font-semibold text-red-700 hover:bg-red-100"
        >
          {options} options
        </button>
      )}
      {/* The picture is the handle: clicking it opens the catalog's own
          tag search, seeded with what narrowed this role down. While
          the guides are being written, "why did it pick that?" is the
          question being asked over and over. */}
      <button
        type="button"
        onClick={() => onInspect(part.role)}
        title="Open the tag search for this part"
        className="block cursor-zoom-in"
      >
        <GuideSprite blueprint={part.blueprint} view={viewFor(part, view)} />
      </button>
      <div className="mt-2 font-semibold">{part.title}</div>
      {repeat && (
        <div className="text-sm text-gray-700">
          {'copies' in repeat
            ? `Print ${repeat.copies}`
            : `Same file as ${repeat.sameAs}`}
        </div>
      )}
      {/* Why changing a texture leaves this piece alone. */}
      {pinned && (
        <div className="text-xs text-blue-700 flex items-center gap-2">
          <span>You picked this part</span>
          {onUndo && (
            <button
              type="button"
              onClick={onUndo}
              aria-label={`undo ${part.title}`}
              className="underline"
            >
              undo
            </button>
          )}
        </div>
      )}
      {part.optional && (part.blueprint || part.left_out) && (
        <OptionalChoice
          title={part.title}
          leftOut={part.left_out}
          onLeaveOut={onLeaveOut}
          onPutBack={onPutBack}
        />
      )}
      {part.left_out ? null : part.blueprint ? (
        <>
          <a
            href={downloadUrl(part.blueprint.id)}
            className="text-blue-700 underline break-all text-xs block"
          >
            {part.blueprint.blueprint_name}
          </a>
          <TagList tags={part.blueprint.tags ?? []} />
        </>
      ) : (
        <span className="text-xs">
          Nothing in the catalog matches this combination yet.
        </span>
      )}
    </div>
  );
}

function OptionalChoice({
  title,
  leftOut,
  onLeaveOut,
  onPutBack,
}: {
  title: string;
  leftOut: boolean;
  onLeaveOut: () => void;
  onPutBack: () => void;
}) {
  const button = (selected: boolean) =>
    `rounded border px-2 py-0.5 ${
      selected ? 'border-blue-700 bg-blue-50 font-semibold' : 'border-gray-300'
    }`;
  return (
    <div
      role="group"
      aria-label={`${title}: optional`}
      className="my-1 flex gap-2 text-xs"
    >
      <button
        type="button"
        aria-pressed={!leftOut}
        className={button(!leftOut)}
        onClick={leftOut ? onPutBack : undefined}
      >
        Include
      </button>
      <button
        type="button"
        aria-pressed={leftOut}
        className={button(leftOut)}
        onClick={leftOut ? undefined : onLeaveOut}
      >
        None
      </button>
    </div>
  );
}

function TagList({ tags }: { tags: string[] }) {
  if (tags.length === 0) return null;
  return (
    <ul className="mt-2 flex flex-wrap gap-1">
      {tags.map((tag) => (
        <li
          key={tag}
          className="bg-gray-100 rounded px-1 text-[10px] font-mono break-all"
        >
          {tag}
        </li>
      ))}
    </ul>
  );
}
