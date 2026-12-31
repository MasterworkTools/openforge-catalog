/** @jest-environment node */
import { bounds, joinStl, parseStl } from '../stl-join';

/** A box's twelve triangles as an ASCII STL. */
function asciiBox(lo: number[], hi: number[]): string {
  const c = (i: number) => [
    i & 1 ? hi[0] : lo[0],
    i & 2 ? hi[1] : lo[1],
    i & 4 ? hi[2] : lo[2],
  ];
  const faces = [
    [0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5],
    [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6],
    [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3],
  ];
  const body = faces
    .map((f) =>
      [
        'facet normal 0 0 0',
        'outer loop',
        ...f.map((i) => `vertex ${c(i).join(' ')}`),
        'endloop',
        'endfacet',
      ].join('\n')
    )
    .join('\n');
  return `solid box\n${body}\nendsolid box\n`;
}

function buffer(text: string): ArrayBuffer {
  return new TextEncoder().encode(text).buffer as ArrayBuffer;
}

/** The bounds of the triangles at [from, from + count) in a joined STL. */
function partBounds(joined: ArrayBuffer, from: number, count: number) {
  const mesh = parseStl(joined).slice(from * 9, (from + count) * 9);
  const b = bounds(mesh);
  const r = (v: number[]) => v.map((x) => Math.round(x * 100) / 100);
  return { min: r(b.min), max: r(b.max) };
}

describe('joinStl', () => {
  const base = asciiBox([0, 0, 0], [50.8, 50.8, 6]);
  const floor = asciiBox([0, 12.7, 0], [50.8, 50.8, 4]);
  const wall = asciiBox([-25.4, -6.35, 6], [25.4, 6.35, 56]);

  const joined = joinStl({
    'floor-base': buffer(base),
    floor: buffer(floor),
    wall: buffer(wall),
  });

  it('writes every triangle of the three parts as one binary STL', () => {
    expect(new DataView(joined).getUint32(80, true)).toBe(36);
    expect(joined.byteLength).toBe(84 + 36 * 50);
  });

  it('leaves the base on the origin', () => {
    expect(partBounds(joined, 0, 12)).toEqual({
      min: [0, 0, 0],
      max: [50.8, 50.8, 6],
    });
  });

  it('seats the floor on the base, clear of the wall strip', () => {
    expect(partBounds(joined, 12, 12)).toEqual({
      min: [0, 0, 6],
      max: [50.8, 38.1, 10],
    });
  });

  it('stands the wall on the wall strip, on the base', () => {
    expect(partBounds(joined, 24, 12)).toEqual({
      min: [0, 38.1, 6],
      max: [50.8, 50.8, 56],
    });
  });

  it('places a wall by its own footprint, wherever it was authored', () => {
    const offset = asciiBox([0, 23.65, 0], [50.8, 36.35, 50]);
    const moved = joinStl({
      'floor-base': buffer(base),
      floor: buffer(floor),
      wall: buffer(offset),
    });
    expect(partBounds(moved, 24, 12)).toEqual({
      min: [0, 38.1, 6],
      max: [50.8, 50.8, 56],
    });
  });

  it('places a wall by its foot, not by a wider top', () => {
    // A cap overhanging the wall's front by 5 mm, well above the foot.
    const capped =
      asciiBox([-25.4, -6.35, 6], [25.4, 6.35, 50]) +
      asciiBox([-25.4, -11.35, 50], [25.4, 6.35, 56]);
    const moved = joinStl({
      'floor-base': buffer(base),
      floor: buffer(floor),
      wall: buffer(capped),
    });
    expect(partBounds(moved, 24, 12)).toEqual({
      min: [0, 38.1, 6],
      max: [50.8, 50.8, 50],
    });
  });

  it('refuses a wall with a sliver hanging under it', () => {
    const sliver = wall + asciiBox([-20, 6, 1], [4, 6.1, 6]);
    expect(() =>
      joinStl({
        'floor-base': buffer(base),
        floor: buffer(floor),
        wall: buffer(sliver),
      })
    ).toThrow("wall's foot");
  });

  it('refuses a wall wider than the tile', () => {
    const wide = asciiBox([-38.1, -6.35, 6], [38.1, 6.35, 56]);
    expect(() =>
      joinStl({
        'floor-base': buffer(base),
        floor: buffer(floor),
        wall: buffer(wide),
      })
    ).toThrow("wall's foot");
  });

  it('sets a floor drawn off the origin on the base', () => {
    const low = asciiBox([-25.4, -25.4, -3], [25.4, 25.4, 3]);
    const moved = joinStl({
      'floor-base': buffer(base),
      floor: buffer(low),
      wall: buffer(wall),
    });
    expect(partBounds(moved, 12, 12)).toEqual({
      min: [0, 0, 6],
      max: [50.8, 50.8, 12],
    });
  });

  it('moves a base drawn off the origin onto it', () => {
    const offset = asciiBox([-25.4, -25.4, 3], [25.4, 25.4, 9]);
    const moved = joinStl({
      'floor-base': buffer(offset),
      floor: buffer(floor),
      wall: buffer(wall),
    });
    expect(partBounds(moved, 0, 12)).toEqual({
      min: [0, 0, 0],
      max: [50.8, 50.8, 6],
    });
    expect(partBounds(moved, 12, 12).min[2]).toBe(6);
    expect(partBounds(moved, 24, 12).min[2]).toBe(6);
  });

  it('centres the wall on the long side of an oblong base', () => {
    const oblong = asciiBox([-60, -30, 3], [41.6, 20.8, 9]);
    // A little short of the tile, as some walls are.
    const long = asciiBox([-50, -6.35, 6], [50, 6.35, 56]);
    const moved = joinStl({
      'floor-base': buffer(oblong),
      floor: buffer(floor),
      wall: buffer(long),
    });
    expect(partBounds(moved, 12, 12)).toEqual({
      min: [0, 0, 6],
      max: [50.8, 38.1, 10],
    });
    expect(partBounds(moved, 24, 12)).toEqual({
      min: [0.8, 38.1, 6],
      max: [100.8, 50.8, 56],
    });
  });

  it('reads a binary STL, skipping each normal and attribute', () => {
    const file = new ArrayBuffer(84 + 50);
    const view = new DataView(file);
    view.setUint32(80, 1, true);
    [9, 9, 9, 1, 2, 3, 4, 5, 6, 7, 8, 9].forEach((v, k) =>
      view.setFloat32(84 + k * 4, v, true)
    );
    view.setUint16(84 + 48, 0xffff, true);
    expect(Array.from(parseStl(file))).toEqual([1, 2, 3, 4, 5, 6, 7, 8, 9]);
  });

  it('refuses a binary STL with no triangles', () => {
    expect(() => parseStl(new ArrayBuffer(84))).toThrow('Not an STL file');
  });

  it('refuses an ASCII STL with a partial triangle or a bad number', () => {
    const partial = 'solid x\nvertex 0 0 0\nvertex 1 0 0\nendsolid x';
    expect(() => parseStl(buffer(partial))).toThrow('Not an STL file');
    const bad = asciiBox([0, 0, 0], [1, 1, 1]).replace('vertex 0', 'vertex x');
    expect(() => parseStl(buffer(bad))).toThrow('Not an STL file');
  });

  it('refuses something that is not an STL', () => {
    expect(() => parseStl(buffer('<html>Not found</html>'))).toThrow(
      'Not an STL file'
    );
  });
});
