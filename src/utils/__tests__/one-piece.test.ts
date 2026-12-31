import { GuidePart } from '@/services/guide-service';
import {
  downloadOnePiece,
  JoinFile,
  joinedName,
  onePieceParts,
  SINGLE_PIECE_BASE,
} from '../one-piece';
import { joinStl } from '../stl-join';
import { joinCorner } from '../stl-join-corner';

jest.mock('../stl-join', () => ({ joinStl: jest.fn() }));
jest.mock('../stl-join-corner', () => ({ joinCorner: jest.fn() }));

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

const BARE = 'connection|openforge';
const base = part(
  'floor-base',
  'plain#base+single_piece+square,hidden.2x2.openlock.stl',
  ['shape|base', SINGLE_PIECE_BASE]
);
const floor = part('floor', 'dungeon_stone#floor+s2w+wall.2x2.openforge.stl', [
  BARE,
]);
const wall = part('wall', 'dungeon_stone#wall,door+arched.A.openforge.stl', [
  BARE,
]);
const door = part('door', 'dungeon_stone#door+arched.A.stl');

const CORNER_TAGS = [BARE, 'connection|side|filament'];
const leftWing = part(
  'left-wall',
  'dungeon_stone#corner+left,wall.2x.openforge,side+filament.stl',
  CORNER_TAGS
);
const rightWing = part(
  'right-wall',
  'dungeon_stone#corner+right,wall.2x.openforge,side+filament.stl',
  CORNER_TAGS
);
const pillar = part(
  'pillar',
  'dungeon_stone#column+corner.col+L.openforge,side+filament.stl',
  CORNER_TAGS
);
const corner = [leftWing, rightWing, pillar, floor, base];

describe('onePieceParts for a corner', () => {
  it('finds the five files to join', () => {
    expect(Object.keys(onePieceParts(corner)!).sort()).toEqual([
      'floor',
      'floor-base',
      'left-wall',
      'pillar',
      'right-wall',
    ]);
  });

  it.each([leftWing, rightWing, pillar])(
    'is null when the $role clips on instead of taking filament',
    (clipped) => {
      const tags = [BARE, 'connection|side|openlock'];
      const other = { ...clipped, blueprint: { ...clipped.blueprint!, tags } };
      expect(
        onePieceParts(corner.map((p) => (p === clipped ? other : p)))
      ).toBeNull();
    }
  );

  const retagged = (changed: GuidePart, tags: string[]) =>
    corner.map((p) =>
      p === changed ? { ...p, blueprint: { ...p.blueprint!, tags } } : p
    );

  it('is null on an ordinary base', () => {
    expect(onePieceParts(retagged(base, ['shape|base']))).toBeNull();
  });

  it.each([floor, leftWing, rightWing, pillar])(
    'is null when the $role has its own base built in',
    (own) => {
      const tags = own.blueprint!.tags!.filter((tag) => tag !== BARE);
      expect(onePieceParts(retagged(own, tags))).toBeNull();
    }
  );

  it('is null when a part is missing', () => {
    expect(onePieceParts(corner.filter((p) => p !== pillar))).toBeNull();
  });
});

describe('onePieceParts', () => {
  it('finds the three files to join when the base is a one-piece base', () => {
    expect(onePieceParts([wall, door, floor, base])).toEqual({
      'floor-base': {
        url: 'https://objects.example/floor-base.stl',
        name: base.blueprint!.blueprint_name,
      },
      floor: {
        url: 'https://objects.example/floor.stl',
        name: floor.blueprint!.blueprint_name,
      },
      wall: {
        url: 'https://objects.example/wall.stl',
        name: wall.blueprint!.blueprint_name,
      },
    });
  });

  it('is null for an ordinary base', () => {
    const ordinary = part('floor-base', 'plain#base+square.2x2.openlock.stl', [
      'shape|base',
    ]);
    expect(onePieceParts([wall, floor, ordinary])).toBeNull();
  });

  it('is null for a floor or wall with its own base built in', () => {
    const ownBase = { ...floor, blueprint: { ...floor.blueprint!, tags: [] } };
    expect(onePieceParts([wall, ownBase, base])).toBeNull();
    const ownWall = { ...wall, blueprint: { ...wall.blueprint!, tags: [] } };
    expect(onePieceParts([ownWall, floor, base])).toBeNull();
  });

  it.each([base, floor, wall])(
    'is null when the $role is missing, left out or has no file',
    (gone) => {
      const others = [base, floor, wall].filter((p) => p !== gone);
      expect(onePieceParts(others)).toBeNull();
      expect(onePieceParts([...others, { ...gone, left_out: true }])).toBeNull();
      expect(onePieceParts([...others, { ...gone, blueprint: null }])).toBeNull();
      const noFile = {
        ...gone,
        blueprint: { ...gone.blueprint!, storage_address: null },
      };
      expect(onePieceParts([...others, noFile])).toBeNull();
    }
  );
});

describe('joinedName', () => {
  it('names the print by its wall, tile size and connector', () => {
    expect(
      joinedName(wall.blueprint!.blueprint_name, base.blueprint!.blueprint_name)
    ).toBe('dungeon_stone#wall,door+arched.A.2x2.one_piece.openlock.stl');
  });

  it('leaves the hand out of a corner', () => {
    expect(
      joinedName(
        leftWing.blueprint!.blueprint_name,
        base.blueprint!.blueprint_name
      )
    ).toBe('dungeon_stone#corner,wall.2x.2x2.one_piece.openlock.stl');
  });
});

describe('downloadOnePiece', () => {
  const joined = onePieceParts([wall, floor, base]) as Record<
    'floor-base' | 'floor' | 'wall',
    JoinFile
  >;
  let click: jest.SpyInstance;

  beforeEach(() => {
    jest.clearAllMocks();
    (joinStl as jest.Mock).mockReturnValue(new ArrayBuffer(84));
    global.URL.createObjectURL = jest.fn(() => 'blob:joined');
    global.URL.revokeObjectURL = jest.fn();
    click = jest
      .spyOn(HTMLAnchorElement.prototype, 'click')
      .mockImplementation(() => {});
  });

  afterEach(() => jest.restoreAllMocks());

  // One distinct buffer per URL, so the test can tell which went where.
  const bodies = new Map<string, ArrayBuffer>();
  function fetchReturning(status: number) {
    global.fetch = jest.fn((url: string) => {
      if (!bodies.has(url)) bodies.set(url, new ArrayBuffer(1));
      return Promise.resolve({
        ok: status === 200,
        status,
        arrayBuffer: () => Promise.resolve(bodies.get(url)),
      });
    }) as unknown as typeof fetch;
  }

  it('fetches each part by role and saves the join under its name', async () => {
    fetchReturning(200);
    await downloadOnePiece(joined);
    const [parts] = (joinStl as jest.Mock).mock.calls[0];
    expect(parts['floor-base']).toBe(bodies.get(joined['floor-base'].url));
    expect(parts.floor).toBe(bodies.get(joined.floor.url));
    expect(parts.wall).toBe(bodies.get(joined.wall.url));
    expect(click).toHaveBeenCalledTimes(1);
    const link = click.mock.instances[0] as HTMLAnchorElement;
    expect(link.download).toBe(
      'dungeon_stone#wall,door+arched.A.2x2.one_piece.openlock.stl'
    );
    expect(link.href).toBe('blob:joined');
  });

  it('joins a corner with the corner join', async () => {
    fetchReturning(200);
    (joinCorner as jest.Mock).mockReturnValue(new ArrayBuffer(84));
    await downloadOnePiece(onePieceParts(corner)!);
    const [parts] = (joinCorner as jest.Mock).mock.calls[0];
    expect(parts.pillar).toBe(bodies.get('https://objects.example/pillar.stl'));
    expect(parts['left-wall']).toBe(
      bodies.get('https://objects.example/left-wall.stl')
    );
    expect(joinStl).not.toHaveBeenCalled();
    const link = click.mock.instances[0] as HTMLAnchorElement;
    expect(link.download).toBe(
      'dungeon_stone#corner,wall.2x.2x2.one_piece.openlock.stl'
    );
  });

  it('frees the joined file a minute after saving it', async () => {
    jest.useFakeTimers();
    fetchReturning(200);
    await downloadOnePiece(joined);
    jest.advanceTimersByTime(59_999);
    expect(URL.revokeObjectURL).not.toHaveBeenCalled();
    jest.advanceTimersByTime(1);
    expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:joined');
    jest.useRealTimers();
  });

  it('fails, saving nothing, when a part cannot be fetched', async () => {
    fetchReturning(403);
    await expect(downloadOnePiece(joined)).rejects.toThrow('403');
    expect(click).not.toHaveBeenCalled();
  });
});
