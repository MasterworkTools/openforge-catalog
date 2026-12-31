/**
 * Joins a wall-on-tile build into one STL: a one-piece base, the s2w
 * floor on it, and the wall on the floor's wall strip.
 *
 * Each part is placed from its own geometry rather than a table of
 * per-file offsets, because the catalog's files are not authored to one
 * datum: some walls sit at z 0 and some at z 6, and some are off centre.
 * The base's footprint sets the tile's size.
 *
 * The parts are concatenated, not unioned. A slicer merges touching
 * bodies in one file, so the print is one piece.
 */

/** The wall strip along the tile's back (+y) edge, in mm. */
const WALL_STRIP = 12.7;

/**
 * How far above its lowest point a part's footprint is measured.
 * Past bottom bevels and stray spikes, and below sills and arches.
 */
const FOOT_BAND = 2;

/**
 * The most a wall's foot may differ from the tile's width, in mm. A
 * sliver hanging under a wall is measured as its foot, and a wall
 * placed by one lands off the tile.
 */
const FOOT_SLACK = 5;

export type JoinRole = 'floor-base' | 'floor' | 'wall';

/** Triangles as a flat array: nine floats each. */
export type Mesh = Float32Array;

interface Bounds {
  min: [number, number, number];
  max: [number, number, number];
  /** x/y extent of the vertices within FOOT_BAND of the bottom. */
  footMin: [number, number];
  footMax: [number, number];
}

export function parseStl(buffer: ArrayBuffer): Mesh {
  const view = new DataView(buffer);
  if (buffer.byteLength >= 84) {
    const count = view.getUint32(80, true);
    if (count > 0 && 84 + count * 50 === buffer.byteLength) {
      return parseBinary(view, count);
    }
  }
  return parseAscii(new TextDecoder().decode(buffer));
}

function parseBinary(view: DataView, count: number): Mesh {
  const mesh = new Float32Array(count * 9);
  for (let t = 0; t < count; t++) {
    const at = 84 + t * 50 + 12; // past the normal
    for (let k = 0; k < 9; k++) {
      mesh[t * 9 + k] = view.getFloat32(at + k * 4, true);
    }
  }
  return mesh;
}

function parseAscii(text: string): Mesh {
  const values: number[] = [];
  const vertex = /vertex\s+(\S+)\s+(\S+)\s+(\S+)/g;
  for (const m of text.matchAll(vertex)) {
    values.push(Number(m[1]), Number(m[2]), Number(m[3]));
  }
  if (values.length === 0 || values.length % 9 !== 0 || values.some(isNaN)) {
    throw new Error('Not an STL file');
  }
  return Float32Array.from(values);
}

export function bounds(mesh: Mesh): Bounds {
  const min: [number, number, number] = [Infinity, Infinity, Infinity];
  const max: [number, number, number] = [-Infinity, -Infinity, -Infinity];
  for (let i = 0; i < mesh.length; i += 3) {
    for (let a = 0; a < 3; a++) {
      min[a] = Math.min(min[a], mesh[i + a]);
      max[a] = Math.max(max[a], mesh[i + a]);
    }
  }
  const footMin: [number, number] = [Infinity, Infinity];
  const footMax: [number, number] = [-Infinity, -Infinity];
  for (let i = 0; i < mesh.length; i += 3) {
    if (mesh[i + 2] >= min[2] + FOOT_BAND) continue;
    for (let a = 0; a < 2; a++) {
      footMin[a] = Math.min(footMin[a], mesh[i + a]);
      footMax[a] = Math.max(footMax[a], mesh[i + a]);
    }
  }
  return { min, max, footMin, footMax };
}

/**
 * The move that seats each part, given the base's bounds.
 *
 * The base's footprint corner goes to the origin and its bottom to z 0.
 * The floor's footprint corner goes there too, on the base's top: an
 * s2w floor is the tile less its wall strip, so that leaves the strip
 * along +y. The wall's footprint centre goes to the middle of the strip.
 */
export function placement(
  role: JoinRole,
  part: Bounds,
  base: Bounds
): [number, number, number] {
  const width = base.footMax[0] - base.footMin[0];
  const depth = base.footMax[1] - base.footMin[1];
  const top = base.max[2] - base.min[2];
  if (role === 'floor-base') {
    return [-part.footMin[0], -part.footMin[1], -part.min[2]];
  }
  if (role === 'floor') {
    return [-part.footMin[0], -part.footMin[1], top - part.min[2]];
  }
  const foot = part.footMax[0] - part.footMin[0];
  if (Math.abs(foot - width) > FOOT_SLACK) {
    throw new Error(`The wall's foot is ${foot} mm on a ${width} mm tile`);
  }
  const cx = (part.footMin[0] + part.footMax[0]) / 2;
  const cy = (part.footMin[1] + part.footMax[1]) / 2;
  return [width / 2 - cx, depth - WALL_STRIP / 2 - cy, top - part.min[2]];
}

export function joinStl(parts: Record<JoinRole, ArrayBuffer>): ArrayBuffer {
  const meshes = {
    'floor-base': parseStl(parts['floor-base']),
    floor: parseStl(parts.floor),
    wall: parseStl(parts.wall),
  };
  const base = bounds(meshes['floor-base']);
  const roles: JoinRole[] = ['floor-base', 'floor', 'wall'];
  const moved = roles.map((role) =>
    translate(meshes[role], placement(role, bounds(meshes[role]), base))
  );
  return writeBinary(moved);
}

export function translate(mesh: Mesh, [dx, dy, dz]: number[]): Mesh {
  const out = new Float32Array(mesh.length);
  for (let i = 0; i < mesh.length; i += 3) {
    out[i] = mesh[i] + dx;
    out[i + 1] = mesh[i + 1] + dy;
    out[i + 2] = mesh[i + 2] + dz;
  }
  return out;
}

export function writeBinary(meshes: Mesh[]): ArrayBuffer {
  const count = meshes.reduce((n, m) => n + m.length / 9, 0);
  const buffer = new ArrayBuffer(84 + count * 50);
  const view = new DataView(buffer);
  view.setUint32(80, count, true);
  let at = 84;
  for (const mesh of meshes) {
    for (let t = 0; t < mesh.length; t += 9) {
      const n = normal(mesh, t);
      for (let k = 0; k < 3; k++) view.setFloat32(at + k * 4, n[k], true);
      for (let k = 0; k < 9; k++) {
        view.setFloat32(at + 12 + k * 4, mesh[t + k], true);
      }
      at += 50;
    }
  }
  return buffer;
}

function normal(m: Mesh, t: number): [number, number, number] {
  const ux = m[t + 3] - m[t], uy = m[t + 4] - m[t + 1], uz = m[t + 5] - m[t + 2];
  const vx = m[t + 6] - m[t], vy = m[t + 7] - m[t + 1], vz = m[t + 8] - m[t + 2];
  const n: [number, number, number] = [
    uy * vz - uz * vy,
    uz * vx - ux * vz,
    ux * vy - uy * vx,
  ];
  const len = Math.hypot(...n) || 1;
  return [n[0] / len, n[1] / len, n[2] / len];
}
