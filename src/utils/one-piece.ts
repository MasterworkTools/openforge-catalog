import { GuidePart } from '@/services/guide-service';
import { JoinRole, joinStl } from './stl-join';

/** The base tag that turns a wall-on-tile build into one print. */
export const SINGLE_PIECE_BASE = 'shape|base|single_piece';

/**
 * A floor or wall with no base of its own. One with its base built in
 * would stand a base's height too high on the one-piece base.
 */
const BARE = 'connection|openforge';

const ROLES: JoinRole[] = ['floor-base', 'floor', 'wall'];

/** A part to join: where to fetch it and its file name. */
export interface JoinFile {
  url: string;
  name: string;
}

export type OnePiece = Record<JoinRole, JoinFile>;

/**
 * The one-piece base, bare floor and bare wall to join, or null when this
 * build is not a one-piece print or one of the three is missing.
 */
export function onePieceParts(parts: GuidePart[]): OnePiece | null {
  const byRole = new Map(parts.map((part) => [part.role, part]));
  const base = joinFile(byRole.get('floor-base'), SINGLE_PIECE_BASE);
  const floor = joinFile(byRole.get('floor'), BARE);
  const wall = joinFile(byRole.get('wall'), BARE);
  return base && floor && wall ? { 'floor-base': base, floor, wall } : null;
}

function joinFile(part: GuidePart | undefined, tag: string): JoinFile | null {
  const url = part?.blueprint?.storage_address;
  if (!part?.blueprint || !url || part.left_out) return null;
  if (!part.blueprint.tags?.includes(tag)) return null;
  return { url, name: part.blueprint.blueprint_name };
}

/** Fetches the three parts and saves them joined as one STL. */
export async function downloadOnePiece(parts: OnePiece): Promise<void> {
  const [base, floor, wall] = await Promise.all(
    ROLES.map((role) => fetchStl(parts[role]))
  );
  const joined = joinStl({ 'floor-base': base, floor, wall });
  const url = URL.createObjectURL(new Blob([joined], { type: 'model/stl' }));
  const link = document.createElement('a');
  link.href = url;
  link.download = joinedName(parts.wall.name, parts['floor-base'].name);
  link.click();
  // Long enough for the browser to start reading it.
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

async function fetchStl(file: JoinFile): Promise<ArrayBuffer> {
  const response = await fetch(file.url);
  if (!response.ok) throw new Error(`${file.name}: ${response.status}`);
  return response.arrayBuffer();
}

/**
 * The wall's name with the base's size and connector: the wall tells
 * one print from another, and the base says how big and how it joins.
 * `dungeon_stone#wall,door+arched.A.openforge.stl` on a 2x2 OpenLOCK base
 * becomes `dungeon_stone#wall,door+arched.A.2x2.one_piece.openlock.stl`.
 */
export function joinedName(wall: string, base: string): string {
  const stem = wall.replace(/\.[^.]+\.stl$/i, '');
  const [size, connector] = base.split('.').slice(-3, -1);
  return `${stem}.${size}.one_piece.${connector}.stl`;
}
