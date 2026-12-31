import { GuidePart } from '@/services/guide-service';
import { JoinRole, joinStl } from './stl-join';
import { CornerRole, joinCorner } from './stl-join-corner';

/** The base tag that turns a wall-on-tile build into one print. */
export const SINGLE_PIECE_BASE = 'shape|base|single_piece';

/**
 * A floor or wall with no base of its own. One with its base built in
 * would stand a base's height too high on the one-piece base.
 */
const BARE = 'connection|openforge';

/** The holes a corner's wings and pillar are lined up by. */
const FILAMENT = 'connection|side|filament';

const STRAIGHT: Record<JoinRole, string[]> = {
  'floor-base': [SINGLE_PIECE_BASE],
  floor: [BARE],
  wall: [BARE],
};

const CORNER: Record<CornerRole, string[]> = {
  'floor-base': [SINGLE_PIECE_BASE],
  floor: [BARE],
  'left-wall': [BARE, FILAMENT],
  'right-wall': [BARE, FILAMENT],
  pillar: [BARE, FILAMENT],
};

export interface JoinFile {
  url: string;
  name: string;
}

export type OnePiece =
  | Record<JoinRole, JoinFile>
  | Record<CornerRole, JoinFile>;

/**
 * The files to join, a straight wall's or a corner's, or null when this
 * build is not a one-piece print or one of them is missing.
 */
export function onePieceParts(parts: GuidePart[]): OnePiece | null {
  return joinFiles(parts, STRAIGHT) ?? joinFiles(parts, CORNER);
}

function joinFiles<Role extends string>(
  parts: GuidePart[],
  needed: Record<Role, string[]>
): Record<Role, JoinFile> | null {
  const files = {} as Record<Role, JoinFile>;
  for (const role of Object.keys(needed) as Role[]) {
    const part = parts.find((candidate) => candidate.role === role);
    const file = joinFile(part, needed[role]);
    if (!file) return null;
    files[role] = file;
  }
  return files;
}

function joinFile(
  part: GuidePart | undefined,
  tags: string[]
): JoinFile | null {
  const url = part?.blueprint?.storage_address;
  if (!part?.blueprint || !url || part.left_out) return null;
  if (!tags.every((tag) => part.blueprint?.tags?.includes(tag))) return null;
  return { url, name: part.blueprint.blueprint_name };
}

export async function downloadOnePiece(parts: OnePiece): Promise<void> {
  const joined =
    'pillar' in parts
      ? joinCorner(await fetchAll(parts))
      : joinStl(await fetchAll(parts));
  const wall = 'pillar' in parts ? parts['left-wall'] : parts.wall;
  const url = URL.createObjectURL(new Blob([joined], { type: 'model/stl' }));
  const link = document.createElement('a');
  link.href = url;
  link.download = joinedName(wall.name, parts['floor-base'].name);
  link.click();
  // Long enough for the browser to start reading it.
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

async function fetchAll<Role extends string>(
  files: Record<Role, JoinFile>
): Promise<Record<Role, ArrayBuffer>> {
  const roles = Object.keys(files) as Role[];
  const buffers = await Promise.all(roles.map((role) => fetchStl(files[role])));
  return Object.fromEntries(
    roles.map((role, i) => [role, buffers[i]])
  ) as Record<Role, ArrayBuffer>;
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
 * A corner is named by its left wing, less the hand.
 */
export function joinedName(wall: string, base: string): string {
  const stem = wall
    .replace(/\.[^.]+\.stl$/i, '')
    .replace(/#corner\+(left|right)/, '#corner');
  const [size, connector] = base.split('.').slice(-3, -1);
  return `${stem}.${size}.one_piece.${connector}.stl`;
}
