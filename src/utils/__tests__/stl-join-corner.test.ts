/** @jest-environment node */
import { parseStl } from '../stl-join';
import { CornerRole, joinCorner } from '../stl-join-corner';

type Point = [number, number, number];

function stl(points: Point[]): ArrayBuffer {
  const text = points.map((p) => `vertex ${p.join(' ')}`).join('\n');
  return new TextEncoder().encode(text).buffer as ArrayBuffer;
}

/** A box as twelve triangles. */
function box(lo: Point, hi: Point): Point[] {
  const c = (i: number): Point => [
    i & 1 ? hi[0] : lo[0],
    i & 2 ? hi[1] : lo[1],
    i & 4 ? hi[2] : lo[2],
  ];
  return [
    0, 1, 3, 0, 3, 2, 4, 6, 7, 4, 7, 5, 0, 4, 5, 0, 5, 1, 2, 3, 7, 2, 7, 6, 0,
    2, 6, 0, 6, 4, 1, 5, 7, 1, 7, 3,
  ].map(c);
}

/** The rim of a filament hole in the face at `face` along `axis`. */
function hole(axis: 0 | 1, face: number, line: number, height: number) {
  return Array.from({ length: 12 }, (_, i): Point => {
    const turn = (i * Math.PI) / 6;
    const across = line + 0.945 * Math.cos(turn);
    const z = height + 0.945 * Math.sin(turn);
    return axis === 0 ? [face, across, z] : [across, face, z];
  });
}

/** Marks a wing's front, which is its -y side as drawn. */
const FRONT = 3;
function wing(end: 1 | -1, { line = 0, bottom = 0, face = 19.05 } = {}) {
  return stl([
    ...box([-19.05, line - 6.35, bottom], [19.05, line + 6.35, bottom + 50]),
    ...hole(0, end * face, line, bottom + 9.9),
    ...box(
      [-1, line - 6.35 - FRONT, bottom + 20],
      [1, line - 6.35, bottom + 22]
    ),
  ]);
}

const base = stl(box([0, 0, 0], [50.8, 50.8, 6]));
const floor = stl(box([0, 0, 0], [38.1, 38.1, 4]));
const pillar = stl([
  ...box([-6.35, -6.35, 0], [6.35, 6.35, 50]),
  ...hole(0, 6.35, 0, 9.9),
  ...hole(1, 6.35, 0, 9.9),
]);
const parts = {
  'floor-base': base,
  floor,
  'left-wall': wing(-1),
  'right-wall': wing(1),
  pillar,
};

/** Each part's extent in the joined file, in the order they are written. */
function join(changed: Partial<Record<CornerRole, ArrayBuffer>> = {}) {
  const from = { ...parts, ...changed };
  const mesh = parseStl(joinCorner(from));
  let at = 0;
  const next = (role: CornerRole) => {
    const part = mesh.subarray(at, (at += parseStl(from[role]).length));
    const along = (axis: number) => part.filter((_, i) => i % 3 === axis);
    const round = (n: number) => Math.round(n * 100) / 100 + 0;
    return {
      min: [0, 1, 2].map((a) => round(Math.min(...along(a)))),
      max: [0, 1, 2].map((a) => round(Math.max(...along(a)))),
    };
  };
  return {
    base: next('floor-base'),
    floor: next('floor'),
    pillar: next('pillar'),
    alongX: next('right-wall'),
    alongY: next('left-wall'),
  };
}

const IN_PLACE = {
  base: { min: [0, 0, 0], max: [50.8, 50.8, 6] },
  floor: { min: [12.7, 12.7, 6], max: [50.8, 50.8, 10] },
  pillar: { min: [0, 0, 6], max: [12.7, 12.7, 56] },
  // Fronts to the room.
  alongX: { min: [12.7, 0, 6], max: [50.8, 12.7 + FRONT, 56] },
  alongY: { min: [0, 12.7, 6], max: [12.7 + FRONT, 50.8, 56] },
};

describe('joinCorner', () => {
  it('stands the pillar in the corner and a wing along each edge', () => {
    expect(join()).toEqual(IN_PLACE);
  });

  it('goes by where the holes are, not by which wing is called left', () => {
    expect(join({ 'left-wall': wing(1), 'right-wall': wing(-1) })).toEqual(
      IN_PLACE
    );
  });

  it.each([1, -1] as const)(
    'turns the second copy round when one wing serves both edges (%i)',
    (end) => {
      const placed = join({ 'left-wall': wing(end), 'right-wall': wing(end) });
      const back = 0 - FRONT;
      const reversed = end === 1 ? 'alongY' : 'alongX';
      const expected = {
        ...IN_PLACE,
        [reversed]:
          reversed === 'alongY'
            ? { min: [back, 12.7, 6], max: [12.7, 50.8, 56] }
            : { min: [12.7, back, 6], max: [50.8, 12.7, 56] },
      };
      expect(placed).toEqual(expected);
    }
  );

  it('refuses two different wings made for the same edge', () => {
    expect(() =>
      join({ 'left-wall': wing(1), 'right-wall': wing(1, { bottom: 1 }) })
    ).toThrow('same side');
  });

  it('finds parts drawn on another grid line or height', () => {
    const drawn = { line: 30, bottom: 6 };
    expect(
      join({ 'left-wall': wing(-1, drawn), 'right-wall': wing(1, drawn) })
    ).toEqual(IN_PLACE);
  });

  it('closes the gap when the mating face is set back', () => {
    const placed = join({ 'right-wall': wing(1, { face: 18.84 }) });
    expect(placed.alongX.min[0]).toBe(12.49);
  });

  it('puts a short floor against the far corner', () => {
    const short = stl(box([0, 0, 0], [37.9, 37.9, 4]));
    expect(join({ floor: short }).floor).toEqual({
      min: [12.9, 12.9, 6],
      max: [50.8, 50.8, 10],
    });
  });

  it('refuses a wing or a pillar without filament holes', () => {
    const plain = stl(box([-19.05, -6.35, 0], [19.05, 6.35, 50]));
    expect(() => join({ 'left-wall': plain })).toThrow('wing has no filament');
    const post = stl(box([-6.35, -6.35, 0], [6.35, 6.35, 50]));
    expect(() => join({ pillar: post })).toThrow('pillar has no filament');
  });

  it('refuses a base that is not 2x2', () => {
    const large = stl(box([0, 0, 0], [76.2, 76.2, 6]));
    expect(() => join({ 'floor-base': large })).toThrow('2x2');
  });
});
