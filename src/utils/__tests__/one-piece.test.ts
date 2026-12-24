import { GuidePart } from '@/services/guide-service';
import { joinedName, onePieceParts, SINGLE_PIECE_BASE } from '../one-piece';

function part(role: string, name: string, tags: string[] = []): GuidePart {
  return {
    role,
    title: role,
    under: null,
    query: {},
    relaxable: [],
    pinned: false,
    optional: false,
    left_out: false,
    blueprint: {
      id: role,
      blueprint_name: name,
      file_md5: null,
      storage_address: `https://objects.example/${role}.stl`,
      tags,
    },
  };
}

const base = part(
  'floor-base',
  'plain#base+single_piece+square,hidden.2x2.openlock.stl',
  ['shape|base', SINGLE_PIECE_BASE]
);
const floor = part('floor', 'dungeon_stone#floor+s2w+wall.2x2.openforge.stl');
const wall = part('wall', 'dungeon_stone#wall,door+arched.A.openforge.stl');
const door = part('door', 'dungeon_stone#door+arched.A.stl');

describe('onePieceParts', () => {
  it('finds the three parts to join when the base is a one-piece base', () => {
    expect(onePieceParts([wall, door, floor, base])).toEqual({
      'floor-base': base,
      floor,
      wall,
    });
  });

  it('is null for an ordinary base', () => {
    const ordinary = part('floor-base', 'plain#base+square.2x2.openlock.stl', [
      'shape|base',
    ]);
    expect(onePieceParts([wall, floor, ordinary])).toBeNull();
  });

  it('is null when a part is missing, left out or not in the catalog', () => {
    expect(onePieceParts([floor, base])).toBeNull();
    expect(onePieceParts([{ ...wall, left_out: true }, floor, base])).toBeNull();
    expect(onePieceParts([{ ...wall, blueprint: null }, floor, base])).toBeNull();
  });
});

describe('joinedName', () => {
  it('names the print by its wall, tile size and connector', () => {
    expect(joinedName(wall, base)).toBe(
      'dungeon_stone#wall,door+arched.A.2x2.one_piece.openlock.stl'
    );
  });
});
