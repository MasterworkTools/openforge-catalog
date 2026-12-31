import {
  bounds,
  Mesh,
  parseStl,
  placement,
  translate,
  writeBinary,
} from './stl-join';

/**
 * Joins a wall-on-tile corner into one STL: a one-piece base, the corner
 * floor, the pillar and the two wings.
 *
 * The tile's corner is the origin, with the pillar on it and the room
 * toward +x +y. One wing runs along the x edge, the other along the y
 * edge, each with its filament holes against the pillar's.
 *
 * Which wing goes where is read from the holes, because the catalog's
 * left and right names do not mean the same arm in every texture.
 */

/** The 2x2 tile every corner part is made for, in mm. */
const TILE = 50.8;
/** From a tile edge to the centre line of the wall on it, in mm. */
const CENTRE = 6.35;
/** The parts are drawn centred on a grid this far apart, in mm. */
const GRID = 15;

/** The lowest filament hole: its height above the part's bottom, in mm. */
const HOLE_HEIGHT = 9.9;
const HOLE_RADIUS = 0.945;
const HOLE_TOLERANCE = 0.03;
/** How far in from a part's end its holes are looked for, in mm. */
const HOLE_REACH = 5;

export type CornerRole =
  | 'floor-base'
  | 'floor'
  | 'left-wall'
  | 'right-wall'
  | 'pillar';

type Axis = 0 | 1;

interface Wing {
  mesh: Mesh;
  /** Which x end the holes are at, as drawn. */
  end: 1 | -1;
  /** The x of the face the holes open on. */
  face: number;
  /** The y of its centre line. */
  line: number;
  bottom: number;
}

export function joinCorner(parts: Record<CornerRole, ArrayBuffer>): ArrayBuffer {
  const base = parseStl(parts['floor-base']);
  const floor = parseStl(parts.floor);
  const onto = bounds(base);
  const width = onto.footMax[0] - onto.footMin[0];
  const depth = onto.footMax[1] - onto.footMin[1];
  if (Math.abs(width - TILE) > 0.5 || Math.abs(depth - TILE) > 0.5) {
    throw new Error(`A corner needs a 2x2 base, not ${width} by ${depth} mm`);
  }
  const top = onto.max[2] - onto.min[2];
  const ground = bounds(floor);
  const pillar = seatPillar(parseStl(parts.pillar), top);
  const [alongX, alongY] = arms(parts['left-wall'], parts['right-wall']);
  return writeBinary([
    translate(base, placement('floor-base', onto, onto)),
    // By its far corner: some floors stop short of the walls.
    translate(floor, [
      width - ground.footMax[0],
      depth - ground.footMax[1],
      top - ground.min[2],
    ]),
    pillar.mesh,
    seatWing(alongX, 0, pillar.faces[0], top),
    seatWing(alongY, 1, pillar.faces[1], top),
  ]);
}

/**
 * The wing for the x edge, then the one for the y edge.
 *
 * Holes at the +x end put a wing's front to the room on the x edge, and
 * holes at the -x end on the y edge. A texture with one wing for both
 * edges has it turned round on the second.
 */
function arms(left: ArrayBuffer, right: ArrayBuffer): [Wing, Wing] {
  const a = readWing(parseStl(left));
  if (sameFile(left, right)) return [a, a];
  const b = readWing(parseStl(right));
  if (a.end === b.end) {
    throw new Error('Both wings are made for the same side of the corner');
  }
  return a.end === 1 ? [a, b] : [b, a];
}

function sameFile(a: ArrayBuffer, b: ArrayBuffer): boolean {
  if (a === b) return true;
  if (a.byteLength !== b.byteLength) return false;
  const [x, y] = [new Uint8Array(a), new Uint8Array(b)];
  return x.every((byte, i) => byte === y[i]);
}

function readWing(mesh: Mesh): Wing {
  const { min, max, footMin, footMax } = bounds(mesh);
  const line = onGrid(footMin[1], footMax[1]);
  const high = holeRim(mesh, 0, 1, line, min[2], max[0]);
  const low = holeRim(mesh, 0, -1, line, min[2], min[0]);
  if (high.count === low.count) {
    throw new Error('A wing has no filament holes to line it up by');
  }
  const end = high.count > low.count ? 1 : -1;
  const face = end === 1 ? high.face : low.face;
  return { mesh, end, face, line, bottom: min[2] };
}

/** Turns a wing's holes toward the pillar and slides it up to the face. */
function seatWing(wing: Wing, along: Axis, face: number, top: number): Mesh {
  const across: Axis = along === 0 ? 1 : 0;
  // The holes end up facing back along the edge, so whichever end they
  // were at, their face is at minus its distance out.
  const flipped = wing.end === 1;
  const turns = along === 0 ? (flipped ? 2 : 0) : flipped ? 3 : 1;
  const line = turns === 0 || turns === 3 ? wing.line : -wing.line;
  const move: [number, number, number] = [0, 0, top - wing.bottom];
  move[along] = face + wing.end * wing.face;
  move[across] = CENTRE - line;
  return translate(quarterTurns(wing.mesh, turns), move);
}

/** The pillar in place, and where its faces toward +x and +y are. */
function seatPillar(mesh: Mesh, top: number) {
  const { min, max, footMin, footMax } = bounds(mesh);
  const x = onGrid(footMin[0], footMax[0]);
  const y = onGrid(footMin[1], footMax[1]);
  const towardX = holeRim(mesh, 0, 1, y, min[2], max[0]);
  const towardY = holeRim(mesh, 1, 1, x, min[2], max[1]);
  if (!towardX.count || !towardY.count) {
    throw new Error('The pillar has no filament holes facing a wing');
  }
  return {
    mesh: translate(mesh, [CENTRE - x, CENTRE - y, top - min[2]]),
    faces: [towardX.face + CENTRE - x, towardY.face + CENTRE - y],
  };
}

/**
 * The lowest filament hole at one end of a part: how many vertices lie
 * on it, and where it opens. The opening is on the flat of the mating
 * face, which the stones around it can stand proud of.
 */
function holeRim(
  mesh: Mesh,
  axis: Axis,
  sign: 1 | -1,
  line: number,
  bottom: number,
  extent: number
): { count: number; face: number } {
  let count = 0;
  let out = -Infinity;
  for (let i = 0; i < mesh.length; i += 3) {
    const along = mesh[i + axis];
    if (Math.abs(extent - along) > HOLE_REACH) continue;
    const radius = Math.hypot(
      mesh[i + 1 - axis] - line,
      mesh[i + 2] - bottom - HOLE_HEIGHT
    );
    if (Math.abs(radius - HOLE_RADIUS) > HOLE_TOLERANCE) continue;
    count++;
    out = Math.max(out, sign * along);
  }
  return { count, face: sign * out };
}

function onGrid(low: number, high: number): number {
  return Math.round((low + high) / 2 / GRID) * GRID;
}

/** Turned about the origin, anticlockwise from above. */
function quarterTurns(mesh: Mesh, turns: number): Mesh {
  const [c, s] = [[1, 0], [0, 1], [-1, 0], [0, -1]][turns];
  const out = new Float32Array(mesh.length);
  for (let i = 0; i < mesh.length; i += 3) {
    out[i] = c * mesh[i] - s * mesh[i + 1];
    out[i + 1] = s * mesh[i] + c * mesh[i + 1];
    out[i + 2] = mesh[i + 2];
  }
  return out;
}
