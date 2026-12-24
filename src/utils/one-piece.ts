import { GuidePart } from '@/services/guide-service';
import { JoinRole, joinStl } from './stl-join';

/** The base tag that turns a wall-on-tile build into one print. */
export const SINGLE_PIECE_BASE = 'shape|base|single_piece';

const ROLES: JoinRole[] = ['floor-base', 'floor', 'wall'];

/**
 * The floor, wall and one-piece base to join, by role, or null when this
 * build is not a one-piece print or one of the three is missing.
 */
export function onePieceParts(
  parts: GuidePart[]
): Record<JoinRole, GuidePart> | null {
  const byRole = new Map(parts.map((part) => [part.role, part]));
  const found = ROLES.map((role) => byRole.get(role));
  if (found.some((part) => !part?.blueprint?.storage_address || part.left_out)) {
    return null;
  }
  const [base, floor, wall] = found as GuidePart[];
  if (!base.blueprint!.tags?.includes(SINGLE_PIECE_BASE)) return null;
  return { 'floor-base': base, floor, wall };
}

/** Fetches the three parts and saves them joined as one STL. */
export async function downloadOnePiece(
  parts: Record<JoinRole, GuidePart>
): Promise<void> {
  const files = await Promise.all(ROLES.map((role) => fetchStl(parts[role])));
  const joined = joinStl({
    'floor-base': files[0],
    floor: files[1],
    wall: files[2],
  });
  const url = URL.createObjectURL(new Blob([joined], { type: 'model/stl' }));
  const link = document.createElement('a');
  link.href = url;
  link.download = joinedName(parts.wall, parts['floor-base']);
  link.click();
  // Long enough for the browser to start reading it.
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

async function fetchStl(part: GuidePart): Promise<ArrayBuffer> {
  const response = await fetch(part.blueprint!.storage_address!);
  if (!response.ok) {
    throw new Error(`${part.blueprint!.blueprint_name}: ${response.status}`);
  }
  return response.arrayBuffer();
}

/**
 * The wall's name with the base's size and connector: the wall tells
 * one print from another, and the base says how big and how it joins.
 * `dungeon_stone#wall,door+arched.A.openforge.stl` on a 2x2 OpenLOCK base
 * becomes `dungeon_stone#wall,door+arched.A.2x2.one_piece.openlock.stl`.
 */
export function joinedName(wall: GuidePart, base: GuidePart): string {
  const stem = wall.blueprint!.blueprint_name.replace(/\.[^.]+\.stl$/i, '');
  const [size, connector] = base.blueprint!.blueprint_name.split('.').slice(-3, -1);
  return `${stem}.${size}.one_piece.${connector}.stl`;
}
