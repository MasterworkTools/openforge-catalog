import React from 'react';
import { act, fireEvent, render, screen } from '@testing-library/react';
import { GuideParts } from '../guide-parts';
import type { GuidePart } from '@/services/guide-service';
import { downloadFiles } from '@/utils/blueprint-utils';
import { downloadOnePiece } from '@/utils/one-piece';

jest.mock('../../part-selection-modal', () => ({
  __esModule: true,
  default: () => null,
}));
jest.mock('@/utils/blueprint-utils', () => ({
  ...jest.requireActual('@/utils/blueprint-utils'),
  downloadFiles: jest.fn(),
}));
jest.mock('@/utils/one-piece', () => ({
  ...jest.requireActual('@/utils/one-piece'),
  downloadOnePiece: jest.fn(),
}));

function part(role: string, name: string, tags: string[] = []): GuidePart {
  return {
    role,
    title: role,
    under: role === 'floor-base' ? 'floor' : null,
    query: {},
    relaxable: [],
    pinned: false,
    optional: false,
    left_out: false,
    blueprint: {
      id: role,
      blueprint_name: name,
      file_md5: null,
      storage_address: `https://objects.example/${name}`,
      tags,
    },
  };
}

const ONE_PIECE = ['shape|base', 'shape|base|single_piece'];

function build(baseTags: string[], wallName = 'dungeon_stone#wall.A.openforge.stl') {
  return [
    part('wall', wallName, ['connection|openforge']),
    part('floor', 'dungeon_stone#floor+s2w+wall.2x2.openforge.stl', [
      'connection|openforge',
    ]),
    part('floor-base', 'plain#base.2x2.openlock.stl', baseTags),
    part('door', 'dungeon_stone#door.A.stl'),
  ];
}

function renderWith(parts: GuidePart[]) {
  const props = {
    onInspect: () => {},
    pinnedRoles: [],
    admitted: [],
    onUnpin: () => {},
    onSelectAll: () => {},
  };
  const view = render(<GuideParts parts={parts} {...props} />);
  return (next: GuidePart[]) =>
    view.rerender(<GuideParts parts={next} {...props} />);
}

const button = () =>
  screen.queryByRole('button', { name: 'Download as one piece' });

describe('GuideParts one-piece download', () => {
  beforeEach(() => jest.clearAllMocks());

  it('offers the joined download on a one-piece base', () => {
    renderWith(build(ONE_PIECE));
    expect(button()).toBeInTheDocument();
  });

  it('offers only the separate files on an ordinary base', () => {
    renderWith(build(['shape|base']));
    expect(button()).toBeNull();
    expect(
      screen.getByRole('button', { name: 'Download all 4 files' })
    ).toBeInTheDocument();
  });

  it('joins the three parts and downloads the rest beside them', async () => {
    (downloadOnePiece as jest.Mock).mockResolvedValue(undefined);
    renderWith(build(ONE_PIECE));
    await act(async () => fireEvent.click(button()!));
    expect(downloadOnePiece).toHaveBeenCalledTimes(1);
    expect(downloadFiles).toHaveBeenCalledWith([
      '/api/blueprints/door/download',
    ]);
    expect(screen.queryByRole('alert')).toBeNull();
  });

  it('cannot be clicked again while it is joining', async () => {
    let finish: () => void = () => {};
    (downloadOnePiece as jest.Mock).mockReturnValue(
      new Promise<void>((resolve) => (finish = resolve))
    );
    renderWith(build(ONE_PIECE));
    await act(async () => fireEvent.click(button()!));
    const joining = screen.getByRole('button', { name: 'Joining…' });
    expect(joining).toBeDisabled();
    expect(downloadFiles).toHaveBeenCalled();
    await act(async () => finish());
    expect(button()).toBeEnabled();
  });

  it('says so when the join fails, and forgets it for another build', async () => {
    jest.spyOn(console, 'error').mockImplementation(() => {});
    (downloadOnePiece as jest.Mock).mockRejectedValue(new Error('403'));
    const rerender = renderWith(build(ONE_PIECE));
    await act(async () => fireEvent.click(button()!));
    expect(screen.getByRole('alert')).toHaveTextContent(
      'The parts could not be joined'
    );
    rerender(build(ONE_PIECE, 'dungeon_stone#wall,door.A.openforge.stl'));
    expect(screen.queryByRole('alert')).toBeNull();
  });

  it('clears the failure when a retry succeeds', async () => {
    jest.spyOn(console, 'error').mockImplementation(() => {});
    (downloadOnePiece as jest.Mock)
      .mockRejectedValueOnce(new Error('403'))
      .mockResolvedValueOnce(undefined);
    renderWith(build(ONE_PIECE));
    await act(async () => fireEvent.click(button()!));
    expect(screen.getByRole('alert')).toBeInTheDocument();
    await act(async () => fireEvent.click(button()!));
    expect(screen.queryByRole('alert')).toBeNull();
  });
});
