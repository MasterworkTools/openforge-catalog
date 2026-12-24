import React from 'react';
import { render, screen } from '@testing-library/react';
import { GuideParts } from '../guide-parts';
import type { GuidePart } from '@/services/guide-service';

jest.mock('../../part-selection-modal', () => ({
  __esModule: true,
  default: () => null,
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
      storage_address: `https://objects.example/${role}.stl`,
      tags,
    },
  };
}

function renderWith(baseTags: string[]) {
  const parts = [
    part('wall', 'dungeon_stone#wall.A.openforge.stl'),
    part('floor', 'dungeon_stone#floor+s2w+wall.2x2.openforge.stl'),
    part('floor-base', 'plain#base.2x2.openlock.stl', baseTags),
  ];
  render(
    <GuideParts
      parts={parts}
      onInspect={() => {}}
      pinnedRoles={[]}
      admitted={[]}
      onUnpin={() => {}}
      onSelectAll={() => {}}
    />
  );
}

describe('GuideParts one-piece download', () => {
  it('offers the joined download on a one-piece base', () => {
    renderWith(['shape|base', 'shape|base|single_piece']);
    expect(
      screen.getByRole('button', { name: 'Download as one piece' })
    ).toBeInTheDocument();
  });

  it('offers only the separate files on an ordinary base', () => {
    renderWith(['shape|base']);
    expect(
      screen.queryByRole('button', { name: 'Download as one piece' })
    ).toBeNull();
    expect(
      screen.getByRole('button', { name: 'Download all 3 files' })
    ).toBeInTheDocument();
  });
});
