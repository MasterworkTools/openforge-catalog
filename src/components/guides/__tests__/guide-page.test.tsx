import React from 'react';
import {
  render,
  screen,
  waitFor,
  fireEvent,
  act,
  within,
} from '@testing-library/react';
import GuidePage from '../guide-page';
import type { ResolvedGuide } from '@/services/guide-service';

/**
 * The part-selection modal is the catalog's own, and it drags in the
 * tag and blueprint providers plus an ESM-only dependency. What this
 * page is responsible for is opening it with the predicate that
 * narrowed the part down, so that is what is asserted.
 */
const downloaded: string[][] = [];
jest.mock('@/utils/blueprint-utils', () => ({
  ...jest.requireActual('@/utils/blueprint-utils'),
  downloadFiles: (urls: string[]) => {
    downloaded.push(urls);
  },
}));

const modalProps: Record<string, unknown>[] = [];
jest.mock('../../part-selection-modal', () => ({
  __esModule: true,
  default: (props: Record<string, unknown>) => {
    modalProps.push(props);
    return props.isOpen ? <div data-testid="part-modal" /> : null;
  },
}));

const RESOLVED: ResolvedGuide = {
  steps: [
    {
      key: 'method',
      prompt: 'How do you want to build it?',
      selected: null,
      // `resolve()` sets these on every question it returns, so the
      // fixture does too — the annotation above is what makes that a
      // compile error rather than a silent divergence from the API.
      unavailable: [],
      because: {},
      recommended: null,
      options: [
        {
          key: 'separate-wall',
          title: 'Separate wall',
          blurb:
            'Floor and wall are independent. Others doing this ' +
            'include Printable Scenery, and Printable Scenery again.',
          links: { 'Printable Scenery': 'https://www.printablescenery.com' },
          roles: {},
        },
        {
          key: 's2w',
          title: 'Modular (s2w)',
          blurb: 'Everything prints separately and stacks.',
          roles: {},
        },
      ],
    },
  ],
  parts: [],
  refinements: [],
};

const EMPTY_RESOLVED: ResolvedGuide = { steps: [], parts: [], refinements: [] };

const RESOLVED_WITH_PARTS: ResolvedGuide = {
  ...RESOLVED,
  steps: [{ ...RESOLVED.steps[0], selected: 'separate-wall' }],
  parts: [
    {
      role: 'wall',
      title: 'Wall',
      under: null,
      query: {
        require: ['shape|wall', 'texture|dungeon_stone'],
        // Non-empty on purpose: the shipped wall.yaml denies
        // `connection|side` on this role, and an empty list here
        // cannot tell a forwarded deny from a dropped one.
        deny: ['connection|side'],
        accept: [],
        deny_children: ['component|wall'],
        allow: ['shape|square'],
      },
      relaxable: ['texture|dungeon_stone'],
      pinned: false,
      optional: false,
      left_out: false,
      blueprint: {
        id: 'bp-1',
        blueprint_name: 'a dungeon stone wall',
        file_md5: 'abc',
        storage_address: null,
        tags: ['shape|wall', 'texture|dungeon_stone', 'size|width|2'],
        // Documentation first, deliberately: the batch query orders by
        // image_name, so the thumbnail is not reliably images[0].
        images: [
          {
            id: 'img-doc',
            image_name: 'a diagram',
            image_url: 'https://objects.openforge.tools/diagram.png',
            image_type: 'documentation',
          },
          {
            id: 'img-thumb',
            image_name: 'b render',
            image_url: 'https://objects.openforge.tools/thumb.png',
            image_type: 'thumbnail',
            sprite_metadata: {
              grid_rows: 2,
              grid_cols: 5,
              tile_size: 512,
              default_angle: 0,
              angles: [
                { index: 0, name: 'back' },
                { index: 3, name: 'front' },
                { index: 7, name: 'front-left' },
              ],
            },
          },
        ],
      },
    },
    {
      role: 'wall-base',
      title: 'Base for the wall',
      under: 'wall',
      query: { require: ['shape|base'] },
      relaxable: [],
      pinned: false,
      optional: false,
      left_out: false,
      blueprint: {
        id: 'bp-2',
        blueprint_name: 'a dungeon stone base',
        file_md5: 'def',
        storage_address: null,
        // Deliberately a different frame order from the wall's sheet:
        // 'right' is index 1 here and index 2 there. The parts stay in
        // step by angle *name*, so a sheet that orders its frames
        // differently still faces the same way — and a version that
        // shared an index instead would put these two out of step.
        images: [
          {
            id: 'img-base',
            image_name: 'base render',
            image_url: 'https://objects.openforge.tools/base.png',
            image_type: 'thumbnail',
            sprite_metadata: {
              grid_rows: 1,
              grid_cols: 3,
              tile_size: 512,
              default_angle: 0,
              angles: [
                { index: 0, name: 'front' },
                { index: 1, name: 'right' },
                { index: 2, name: 'top' },
                { index: 4, name: 'front-left' },
              ],
            },
          },
        ],
        tags: ['shape|base', 'size|width|2'],
      },
    },
    {
      role: 'floor-base',
      title: 'Base for the floor',
      under: 'floor',
      query: { require: ['shape|base'] },
      relaxable: [],
      pinned: false,
      optional: false,
      left_out: false,
      blueprint: null,
    },
  ],
  refinements: [
    {
      key: 'texture',
      role: '*',
      prompt: 'Texture',
      from_namespace: 'texture',
      unavailable: [],
      because: {},
      recommended: null,
      selected: null,
    },
    // A closed list, which is drawn as buttons rather than a text box.
    {
      key: 'floor-texture',
      role: 'floor',
      prompt: 'Floor texture',
      from_namespace: 'texture',
      choices: [
        { tag: 'texture|dungeon_stone', title: 'Dungeon stone' },
        // A blurb, so the column beside the list has something to
        // drop when this answer is not on offer.
        { tag: 'texture|cave', blurb: 'Lumpy and irregular.' },
      ],
      unavailable: [],
      because: {},
      recommended: null,
      selected: null,
    },
    // A toggle rather than a namespace pick: the two arms of the
    // `on_tags` branch render different controls, and both prompts are
    // plain text, so asserting on the text alone cannot tell them
    // apart.
    {
      key: 'side-locks',
      role: 'wall',
      prompt: 'Side locks',
      on_tags: ['connection|openlock'],
      unavailable: [],
      because: {},
      recommended: null,
      selected: null,
    },
  ],
};

/**
 * The same resolution with every question answered.
 *
 * The "n options" offer waits until nothing still to answer narrows the
 * part — see `settled` in `guide-page.tsx`. A count taken while a
 * question is open is about a half-built predicate and changes when it
 * is answered, so the fixtures that assert the offer have to be in the
 * state a person reaches by finishing, not by starting.
 */
const RESOLVED_SETTLED: ResolvedGuide = {
  ...RESOLVED_WITH_PARTS,
  refinements: RESOLVED_WITH_PARTS.refinements.map((refinement) => ({
    ...refinement,
    selected: refinement.selected ?? 'texture|dungeon_stone',
  })),
};

/**
 * The guide document endpoint, which every guide page fetches first.
 *
 * The whole document, because the page reads the keys it defines to
 * decide which of the URL's query parameters are its own.
 */
const GUIDE_DOCUMENT = {
  guide_key: 'wall',
  document: {
    key: 'wall',
    title: 'How do I make a wall?',
    steps: [{ key: 'method', prompt: 'How?', options: [] }],
    refinements: [
      { key: 'texture' },
      { key: 'floor-texture' },
      { key: 'side-locks' },
    ],
    // The roles this guide builds. They are also the pin keys the page
    // will forward — `part.wall` — so an empty map here would make a
    // pinned part look like somebody else's query parameter.
    roles: { wall: {}, floor: {}, 'wall-base': {}, 'floor-base': {} },
  },
};

function mockFetch(handler: (url: string, init?: RequestInit) => unknown) {
  global.fetch = jest.fn((url: string, init?: RequestInit) =>
    Promise.resolve({
      ok: true,
      status: 200,
      json: () => Promise.resolve(handler(url, init)),
    })
  ) as unknown as typeof fetch;
}

function visit(search: string) {
  window.history.replaceState({}, '', `/guides/${search}`);
}

describe('GuidePage', () => {
  beforeEach(() => {
    modalProps.length = 0;
    downloaded.length = 0;
    jest.clearAllMocks();
    jest.spyOn(console, 'error').mockImplementation(() => {});
    // The wall fixture's sheet deliberately lacks most of the ring, so
    // the turntable tests exercise the missing-angle fallback and
    // `GuideSprite` says so. Captured rather than printed, and the one
    // test the gap is *about* asserts it below.
    jest.spyOn(console, 'warn').mockImplementation(() => {});
  });

  // These cover `GuideEntry`, which now lives in `guide-entry.tsx`.
  // They stay here, and they are not redundant: they are the ONLY
  // coverage of the loading, empty and failed states — mutate any of
  // the three in `GuideEntry` and exactly one of these fails while
  // `guide-entry.test.tsx` catches none of them. They belong here
  // because they go through `GuidePage`'s routing, which is what
  // decides the entry page is the thing that renders at all.
  describe('with no guide in the URL', () => {
    it('lists the guides', async () => {
      visit('');
      mockFetch(() => ({
        guides: [
          { guide_key: 'wall', title: 'How do I make a wall?', summary: 'Three ways.' },
        ],
      }));

      render(<GuidePage />);

      expect(
        await screen.findByText('How do I make a wall?')
      ).toBeInTheDocument();
      expect(screen.getByText('Three ways.')).toBeInTheDocument();
    });

    it('shows the heading before the guides arrive', async () => {
      // The landing page for the whole feature. Returning null until
      // the fetch lands made it a blank document for the length of a
      // cold start, which reads as broken rather than as loading.
      //
      // Asserted synchronously, with no `await`: every other test here
      // uses `findBy`, which waits past the loading state, so all of
      // them pass with the frame gone.
      visit('');
      global.fetch = jest.fn(
        () => new Promise(() => {})
      ) as unknown as typeof fetch;

      render(<GuidePage />);

      expect(
        screen.getByRole('heading', { name: 'Guided builds' })
      ).toBeInTheDocument();
    });

    it('says so when there are none', async () => {
      visit('');
      global.fetch = jest.fn(() =>
        Promise.resolve({ ok: false, status: 404, json: () => Promise.resolve({}) })
      ) as unknown as typeof fetch;

      render(<GuidePage />);

      expect(await screen.findByText('No guides yet.')).toBeInTheDocument();
      // The other half of the distinction: an empty collection is a
      // 404 by house convention, so it must not read as a failure.
      expect(
        screen.queryByText('Could not load the guides.')
      ).not.toBeInTheDocument();
    });

    it('distinguishes "could not ask" from "none yet"', async () => {
      // Both arms render an empty list, so without this the `failed`
      // flag can be deleted and every other test still passes.
      visit('');
      global.fetch = jest.fn(() =>
        Promise.resolve({
          ok: false,
          status: 500,
          statusText: 'Internal Server Error',
          json: () => Promise.resolve({}),
        })
      ) as unknown as typeof fetch;

      render(<GuidePage />);

      expect(
        await screen.findByText('Could not load the guides.')
      ).toBeInTheDocument();
      expect(screen.queryByText('No guides yet.')).not.toBeInTheDocument();
    });
  });

  describe('with a guide in the URL', () => {
    it('collapses the prose column and brings it back', async () => {
      // The words are the widest column and the first thing someone
      // stops needing, so the heading shuts them. Asserted through
      // aria-expanded rather than a class, which is what a screen
      // reader is told and what survives restyling.
      visit('?guide=wall');
      mockFetch((url) => (url.includes('/resolve') ? RESOLVED : GUIDE_DOCUMENT));

      render(<GuidePage />);

      const toggle = await screen.findByRole('button', {
        name: 'What these mean',
      });
      expect(toggle).toHaveAttribute('aria-expanded', 'true');

      fireEvent.click(toggle);
      expect(toggle).toHaveAttribute('aria-expanded', 'false');

      fireEvent.click(toggle);
      expect(toggle).toHaveAttribute('aria-expanded', 'true');
    });

    it('asks the first question', async () => {
      visit('?guide=wall');
      mockFetch((url) => (url.includes('/resolve') ? RESOLVED : GUIDE_DOCUMENT));

      render(<GuidePage />);

      expect(
        await screen.findByRole('heading', {
          name: 'How do you want to build it?',
        })
      ).toBeInTheDocument();
      expect(
        screen.getByRole('button', { name: /Separate wall/ })
      ).toBeInTheDocument();
      // The same options are explained in the other column, which is
      // where the difference between them actually lives.
      expect(screen.getByRole('heading', { name: 'What these mean' })).toBeInTheDocument();
      // And nothing has resolved yet, so the parts column is not
      // there at all. Without its empty guard the first screen of
      // every guide offers a heading, a turntable and an invitation
      // to drag the pieces, above no pieces.
      expect(
        screen.queryByRole('heading', { name: 'What to print' })
      ).toBeNull();
      expect(
        screen.queryByText(/Pick a side, or drag the pieces/)
      ).toBeNull();
    });

    it('heads the page with the guide title from the API', async () => {
      visit('?guide=wall');
      mockFetch((url) => (url.includes('/resolve') ? RESOLVED : GUIDE_DOCUMENT));

      render(<GuidePage />);

      expect(
        await screen.findByRole('heading', { name: 'How do I make a wall?' })
      ).toBeInTheDocument();
    });

    it('resolves with a GET, the selections in the query string', async () => {
      visit('?guide=wall');
      const urls: string[] = [];
      mockFetch((url) => {
        urls.push(url);
        return url.includes('/resolve') ? RESOLVED : GUIDE_DOCUMENT;
      });

      render(<GuidePage />);
      fireEvent.click(
        await screen.findByRole('button', { name: /Separate wall/ })
      );

      await waitFor(() =>
        expect(urls).toContain(
          '/api/guides/wall/resolve?method=separate-wall'
        )
      );
      // A GET, so nothing carries a body or a method — and it has to
      // be the *resolve* call that is checked. calls[0] is the guide
      // document, which was always a bare GET, so asserting on it
      // passes whatever the resolve does.
      const resolveCall = (global.fetch as jest.Mock).mock.calls.find(
        ([url]: [string]) => url.includes('/resolve')
      );
      expect(resolveCall).toHaveLength(1);
      expect(window.location.search).toContain('method=separate-wall');
    });

    it('shows the recommended parts and admits when a role matched nothing', async () => {
      visit('?guide=wall&method=separate-wall');
      mockFetch((url) =>
        url.includes('/resolve') ? RESOLVED_WITH_PARTS : GUIDE_DOCUMENT
      );

      render(<GuidePage />);

      expect(
        await screen.findByText('a dungeon stone wall')
      ).toBeInTheDocument();
      expect(
        screen.getByText('Nothing in the catalog matches this combination yet.')
      ).toBeInTheDocument();
    });

    it('draws a base beneath the piece it sits under', async () => {
      visit('?guide=wall&method=separate-wall');
      mockFetch((url) =>
        url.includes('/resolve') ? RESOLVED_WITH_PARTS : GUIDE_DOCUMENT
      );

      render(<GuidePage />);
      await screen.findByText('a dungeon stone wall');

      // The wall and its base are one pile; the floor base, whose
      // `under` names a role not in this list, stands on its own.
      const wall = screen.getByText('Wall').closest('div')!.parentElement!;
      const pile = wall.parentElement!;
      const titles = [...pile.querySelectorAll('div')]
        .map((node) => node.textContent)
        .filter((text) => text === 'Wall' || text === 'Base for the wall');
      expect(titles).toEqual(['Wall', 'Base for the wall']);
    });

    it('gives a fitting a column beside its wall, not a layer under it', async () => {
      // A door is not stacked under the wall the way a base is; it goes
      // in the doorway. So it takes a pile of its own, which leaves the
      // wall and its base together and puts the door beside them rather
      // than between them.
      const door = {
        ...RESOLVED_WITH_PARTS.parts[1],
        role: 'wall.door',
        title: 'door',
        under: 'wall',
        blueprint: {
          ...RESOLVED_WITH_PARTS.parts[1].blueprint!,
          id: 'bp-door',
          blueprint_name: 'a wooden door',
          file_md5: 'ddd',
        },
      };
      const withDoor = {
        ...RESOLVED_WITH_PARTS,
        parts: [
          RESOLVED_WITH_PARTS.parts[0],
          door,
          ...RESOLVED_WITH_PARTS.parts.slice(1),
        ],
      };

      visit('?guide=wall&method=separate-wall');
      mockFetch((url) =>
        url.includes('/resolve') ? withDoor : GUIDE_DOCUMENT
      );

      render(<GuidePage />);
      await screen.findByText('a wooden door');

      const wallPile = screen
        .getByText('Wall')
        .closest('div')!
        .parentElement!.parentElement!;
      const inWallPile = [...wallPile.querySelectorAll('div')]
        .map((node) => node.textContent)
        .filter((t) => t === 'Wall' || t === 'Base for the wall' || t === 'door');

      expect(inWallPile).toEqual(['Wall', 'Base for the wall']);
      expect(screen.getByText('door')).toBeInTheDocument();
    });

    it('shows each piece its tags', async () => {
      // While the guides are being written, the tags are how you see
      // that a recommendation is wrong — the filename does not say.
      visit('?guide=wall&method=separate-wall');
      mockFetch((url) =>
        url.includes('/resolve') ? RESOLVED_WITH_PARTS : GUIDE_DOCUMENT
      );

      render(<GuidePage />);

      expect(await screen.findByText('texture|dungeon_stone')).toBeInTheDocument();
      expect(screen.getByText('shape|wall')).toBeInTheDocument();
      expect(screen.getAllByText('size|width|2')).toHaveLength(2);
    });

    it('answers a question without faking browser navigation', async () => {
      // The page has to announce its own URL writes, because
      // replaceState fires nothing. Announcing them as `popstate` is
      // what the part-selection modal listens for: BlueprintContainer
      // reloads the page on popstate when a blueprint is selected and
      // the URL has no blueprint_id, so every answer clicked with that
      // modal open would reload the page out from under it.
      visit('?guide=wall');
      mockFetch((url) => (url.includes('/resolve') ? RESOLVED : GUIDE_DOCUMENT));
      const popstates: Event[] = [];
      const record = (e: Event) => popstates.push(e);
      window.addEventListener('popstate', record);

      try {
        render(<GuidePage />);
        fireEvent.click(
          await screen.findByRole('button', { name: /Separate wall/ })
        );
        await waitFor(() =>
          expect(window.location.search).toContain('method=separate-wall')
        );

        expect(popstates).toEqual([]);
      } finally {
        window.removeEventListener('popstate', record);
      }
    });

    it('offers a way out of a resolve failure, and it drops the answers', async () => {
      // The whole page renders behind `resolved`, so on a first-load
      // failure this link is the only control there is. It shipped
      // uncovered, which is how its second arm stayed broken.
      visit('?guide=wall&method=nonesuch');
      global.fetch = jest.fn((url: string) =>
        Promise.resolve(
          url.includes('/resolve')
            ? {
                ok: false,
                status: 400,
                statusText: 'Bad Request',
                json: () =>
                  Promise.resolve({ error: "step 'method' has no option" }),
              }
            : {
                ok: true,
                status: 200,
                json: () => Promise.resolve(GUIDE_DOCUMENT),
              }
        )
      ) as unknown as typeof fetch;

      render(<GuidePage />);

      const out = await screen.findByRole('link', {
        name: 'Start this guide over',
      });
      // Back to this guide with no answers — not to the URL that just
      // failed.
      expect(out).toHaveAttribute('href', '?guide=wall');
    });

    it('sends you to the list on a 500, where the guide may be at fault', async () => {
      // The third case the two arms did not cover. 500 is the only
      // status a broken document can arrive as, so `?guide=wall` may
      // be the request that just failed — the same dead end the list
      // arm exists to remove, reached by a different route.
      //
      // Only *may*: a psycopg failure is also a 500 and is transient.
      // The source says so at guide-page.tsx; this name used to say a
      // 500 means the stored guide is at fault, which is the claim the
      // source retracted, and a green test outranks a comment for
      // whoever reads it next.
      visit('?guide=wall');
      global.fetch = jest.fn((url: string) =>
        Promise.resolve(
          url.includes('/resolve')
            ? {
                ok: false,
                status: 500,
                statusText: 'Server Error',
                json: () => Promise.resolve({}),
              }
            : {
                ok: true,
                status: 200,
                json: () => Promise.resolve(GUIDE_DOCUMENT),
              }
        )
      ) as unknown as typeof fetch;

      render(<GuidePage />);

      expect(
        await screen.findByRole('link', { name: 'All guides' })
      ).toHaveAttribute('href', './');
      expect(
        screen.queryByRole('link', { name: 'Start this guide over' })
      ).toBeNull();
    });

    it('offers a retry for a 503, which says nothing about the guide', async () => {
      // The arm keys on exactly 500, not on 5xx. A 502 or 504 is a cold
      // start or a container that went away and a 503 is no healthy
      // target — all transient, none of them a statement about the
      // stored document — so the useful offer is the one that retries
      // and keeps them where they were.
      visit('?guide=wall');
      global.fetch = jest.fn((url: string) =>
        Promise.resolve(
          url.includes('/resolve')
            ? {
                ok: false,
                status: 503,
                statusText: 'Service Unavailable',
                json: () => Promise.resolve({}),
              }
            : {
                ok: true,
                status: 200,
                json: () => Promise.resolve(GUIDE_DOCUMENT),
              }
        )
      ) as unknown as typeof fetch;

      render(<GuidePage />);

      expect(
        await screen.findByRole('link', { name: 'Start this guide over' })
      ).toHaveAttribute('href', '?guide=wall');
    });

    it('sends you to the list when the guide itself is the thing missing', async () => {
      // The other arm of the same error. Starting `nosuch` over reloads
      // the identical 404, and `/guides` has no nav, so that link was
      // the only control on the page and it pointed at the failure.
      visit('?guide=nosuch');
      global.fetch = jest.fn(() =>
        Promise.resolve({ ok: false, status: 404, statusText: 'Not Found' })
      ) as unknown as typeof fetch;

      render(<GuidePage />);

      expect(
        await screen.findByText("No guide called 'nosuch'.")
      ).toBeInTheDocument();
      expect(screen.getByRole('link', { name: 'All guides' })).toHaveAttribute(
        'href',
        './'
      );
      expect(
        screen.queryByRole('link', { name: 'Start this guide over' })
      ).toBeNull();
    });

    it('says a reopened step\'s own answer is the broken one', async () => {
      // `Missing`'s `chosen` line. Six mutants survived this before:
      // the guard reverted, the paragraph deleted, the old buggy
      // disjunction restored, `chosen={null}` at both call sites, and
      // `hidden={[]}`. The tests that read like coverage all assert the
      // folded *refinement*, which is a different copy of the sentence.
      visit('?guide=wall&method=separate-wall');
      global.fetch = jest.fn((url: string) => {
        const body = url.includes('/availability')
          ? {
              unavailable: { method: ['separate-wall', 'one-piece'] },
              because: {
                method: {
                  'separate-wall': { part: 'Wall' },
                  'one-piece': { part: 'Floor' },
                },
              },
              options: {},
            }
          : url.includes('/resolve')
            ? RESOLVED_WITH_PARTS
            : GUIDE_DOCUMENT;
        return Promise.resolve({
          ok: true,
          status: 200,
          json: () => Promise.resolve(body),
        });
      }) as unknown as typeof fetch;

      render(<GuidePage />);

      // Reopen the settled step: its own answer is dead, so the line
      // names it rather than only listing the others.
      fireEvent.click(
        await screen.findByRole('button', { name: /Separate wall/ })
      );
      await waitFor(() =>
        expect(document.body.textContent).toMatch(
          /Your answer, Separate wall, leaves no Wall/
        )
      );
      // And the other dead answer is still listed beside it.
      expect(document.body.textContent).toContain('no Floor');
    });

    it('still explains itself when its own answer is the only dead one', async () => {
      // With nothing else to list, an early return on `hidden` alone
      // would drop the line that matters most.
      visit('?guide=wall&method=separate-wall');
      global.fetch = jest.fn((url: string) => {
        const body = url.includes('/availability')
          ? {
              unavailable: { method: ['separate-wall'] },
              because: { method: { 'separate-wall': { part: 'Wall' } } },
              options: {},
            }
          : url.includes('/resolve')
            ? RESOLVED_WITH_PARTS
            : GUIDE_DOCUMENT;
        return Promise.resolve({
          ok: true,
          status: 200,
          json: () => Promise.resolve(body),
        });
      }) as unknown as typeof fetch;

      render(<GuidePage />);
      fireEvent.click(
        await screen.findByRole('button', { name: /Separate wall/ })
      );

      await waitFor(() =>
        expect(document.body.textContent).toMatch(
          /Your answer, Separate wall, leaves no Wall/
        )
      );
    });

    it('says a settled step broke the build while it is folded shut', async () => {
      // The folded branch — the state the page is actually in once the
      // next question opens. Deleting it left 78 tests green, and the
      // `dead.includes` mutant made every settled step claim it left no
      // match.
      visit('?guide=wall&method=separate-wall&texture=texture|dungeon_stone');
      global.fetch = jest.fn((url: string) => {
        const body = url.includes('/availability')
          ? {
              unavailable: { method: ['separate-wall'] },
              because: {
                method: {
                  'separate-wall': {
                    part: 'Wall',
                    question: 'size',
                    prompt: 'What size?',
                  },
                },
              },
              options: {},
            }
          : url.includes('/resolve')
            ? RESOLVED_WITH_PARTS
            : GUIDE_DOCUMENT;
        return Promise.resolve({
          ok: true,
          status: 200,
          json: () => Promise.resolve(body),
        });
      }) as unknown as typeof fetch;

      render(<GuidePage />);

      // Folded, so no lead — the label is directly above it.
      await waitFor(() =>
        expect(document.body.textContent).toContain(
          'Leaves no Wall — it is your "What size?" answer'
        )
      );
      expect(document.body.textContent).not.toContain('Your answer, Separate wall');
    });

    it('says nothing about a settled step whose answer is fine', async () => {
      // Without the membership test, every settled step claims it left
      // no match — which is the opposite of the feature.
      visit('?guide=wall&method=separate-wall&texture=texture|dungeon_stone');
      mockFetch((url) =>
        url.includes('/availability')
          ? { unavailable: {}, because: {}, options: {} }
          : url.includes('/resolve')
            ? RESOLVED_WITH_PARTS
            : GUIDE_DOCUMENT
      );

      render(<GuidePage />);

      await screen.findByRole('button', { name: /Separate wall/ });
      expect(document.body.textContent).not.toContain('Leaves no');
    });

    it('says which of your own answers broke the build, not only the others', async () => {
      // The reason for the answer in force used to be computed and then
      // dropped, so the page held the diagnosis and showed every line
      // except that one.
      visit('?guide=wall&method=separate-wall&floor-texture=texture|cave');
      global.fetch = jest.fn((url: string) => {
        const body = url.includes('/availability')
          ? {
              unavailable: { 'floor-texture': ['texture|cave'] },
              because: {
                'floor-texture': {
                  'texture|cave': {
                    part: 'Floor',
                    question: 'method',
                    prompt: 'How do you want to build it?',
                  },
                },
              },
              options: {},
            }
          : url.includes('/resolve')
            ? {
                ...RESOLVED_WITH_PARTS,
                refinements: RESOLVED_WITH_PARTS.refinements.map((r) =>
                  r.key === 'floor-texture'
                    ? { ...r, selected: 'texture|cave' }
                    : r
                ),
              }
            : GUIDE_DOCUMENT;
        return Promise.resolve({
          ok: true,
          status: 200,
          json: () => Promise.resolve(body),
        });
      }) as unknown as typeof fetch;

      render(<GuidePage />);

      // Folded to its answer, with the reason beside it rather than a
      // tidy label and silence.
      await waitFor(() =>
        expect(document.body.textContent).toContain('Leaves no Floor')
      );
      // And it names the question responsible, rather than only the
      // answers that happen to be absent.
      expect(document.body.textContent).toContain(
        'it is your "How do you want to build it?" answer'
      );
    });

    it('says when the answer in force does not connect to the other piece', async () => {
      visit('?guide=wall&method=separate-wall&floor-texture=texture|cave');
      mockFetch((url) =>
        url.includes('/availability')
          ? {
              unavailable: { 'floor-texture': ['texture|cave'] },
              because: {
                'floor-texture': {
                  'texture|cave': {
                    part: 'Floor',
                    question: 'wall-clips',
                    prompt: 'The wall',
                    conflict: { with: 'DragonLock', part: 'Wall' },
                  },
                },
              },
              options: {},
            }
          : url.includes('/resolve')
            ? {
                ...RESOLVED_WITH_PARTS,
                refinements: RESOLVED_WITH_PARTS.refinements.map((r) =>
                  r.key === 'floor-texture'
                    ? { ...r, selected: 'texture|cave' }
                    : r
                ),
              }
            : GUIDE_DOCUMENT
      );

      render(<GuidePage />);

      await waitFor(() =>
        expect(document.body.textContent).toContain(
          "Doesn't connect to a DragonLock wall."
        )
      );
      fireEvent.click(screen.getByRole('button', { name: /Cave/ }));
      expect(document.body.textContent).toContain(
        "Your answer, Cave, doesn't connect to a DragonLock wall."
      );
      expect(document.body.textContent).not.toContain('no Floor');
    });

    it('keeps the explanation when the dead refinement is reopened', async () => {
      // Reopening is when the explanation is wanted most — you are
      // there to change the answer. `hidden` filters the chosen tag
      // out, so without its own line a reopened refinement whose answer
      // is dead shows the other answers and says nothing at all about
      // the one in force.
      visit('?guide=wall&method=separate-wall&floor-texture=texture|cave');
      mockFetch((url) =>
        url.includes('/availability')
          ? {
              unavailable: { 'floor-texture': ['texture|cave'] },
              because: {
                'floor-texture': {
                  'texture|cave': {
                    part: 'Floor',
                    question: 'method',
                    prompt: 'How do you want to build it?',
                  },
                },
              },
              options: {},
            }
          : url.includes('/resolve')
            ? {
                ...RESOLVED_WITH_PARTS,
                refinements: RESOLVED_WITH_PARTS.refinements.map((r) =>
                  r.key === 'floor-texture'
                    ? { ...r, selected: 'texture|cave' }
                    : r
                ),
              }
            : GUIDE_DOCUMENT
      );

      render(<GuidePage />);

      // Folded first, which is the case already covered.
      await waitFor(() =>
        expect(document.body.textContent).toContain('Leaves no Floor')
      );

      // Reopen it by clicking the answer, exactly as a person would.
      fireEvent.click(screen.getByRole('button', { name: /Cave/ }));

      // Still explained, now beside the choices and led by the answer
      // itself rather than sitting under a folded label.
      expect(document.body.textContent).toContain(
        'Your answer, Cave, leaves no Floor — it is your "How do you want to build it?" answer'
      );
      // And the answer is still a button you can press again, which is
      // the only way to clear it. `live` filters the dead out and keeps
      // the one in force; without that half it is explained and cannot
      // be undone.
      expect(screen.getByRole('button', { name: /Cave/ })).toHaveAttribute(
        'aria-pressed',
        'true'
      );
    });

    it('folds grouped questions into one section and leaves others alone', async () => {
      // `wall.yaml` groups four refinements under two headings, and
      // nothing exercised the merge. A group shows its own heading once
      // with every question's prompt inside; an ungrouped question is
      // its own heading and must not repeat the prompt underneath.
      visit('?guide=wall&method=separate-wall');
      mockFetch((url) =>
        url.includes('/resolve')
          ? {
              ...RESOLVED_WITH_PARTS,
              refinements: [
                {
                  key: 'base-clips',
                  role: '*',
                  prompt: 'Which clip',
                  group: 'How do the pieces clip together?',
                  from_namespace: 'connection',
                  unavailable: [],
                  because: {},
                  recommended: null,
                  selected: null,
                },
                {
                  key: 'wall-clips',
                  role: 'wall',
                  prompt: 'Clips on the wall',
                  group: 'How do the pieces clip together?',
                  from_namespace: 'connection',
                  unavailable: [],
                  because: {},
                  recommended: null,
                  selected: null,
                },
                // A *second* group, immediately after the first, which
                // is the shape `wall.yaml` actually ships — `pegs`
                // under "Other options" follows three clip questions.
                // With only one group, dropping the name comparison
                // merges everything into it and nothing notices.
                {
                  key: 'pegs',
                  role: '*',
                  prompt: 'Peg holes',
                  group: 'Other options',
                  from_namespace: 'connection',
                  unavailable: [],
                  because: {},
                  recommended: null,
                  selected: null,
                },
                // Its prompt is the *group name* the next question
                // carries. That is what makes the `grouped` half
                // load-bearing: the name comparison alone is happy to
                // merge a group into an ungrouped question headed the
                // same way, and only `grouped` says the run was already
                // broken.
                {
                  key: 'texture',
                  role: '*',
                  prompt: 'Other options',
                  from_namespace: 'texture',
                  unavailable: [],
                  because: {},
                  recommended: null,
                  selected: null,
                },
                // A *second* group with the same name, after an
                // ungrouped question — which is what makes the
                // `grouped` half of the adjacency test load-bearing,
                // and what a heading-keyed section collides on.
                {
                  key: 'led',
                  role: '*',
                  prompt: 'LED channel',
                  group: 'Other options',
                  from_namespace: 'feature',
                  unavailable: [],
                  because: {},
                  recommended: null,
                  selected: null,
                },
              ],
            }
          : GUIDE_DOCUMENT
      );

      render(<GuidePage />);

      // One shared heading for the two that belong together...
      expect(
        await screen.findByText('How do the pieces clip together?')
      ).toBeInTheDocument();
      // ...and the next group keeps its own heading rather than being
      // swallowed by the one before it.
      expect(screen.getByText('Peg holes')).toBeInTheDocument();
      // Three sections are headed "Other options": the ungrouped
      // question between them and the two groups either side. Without
      // the `grouped` test the second group merges into the ungrouped
      // question it sits under, and with them keyed by heading text
      // they collide on both the React key and the DOM id.
      const headings = screen.getAllByText('Other options');
      expect(headings).toHaveLength(3);
      const ids = headings.map((h) => h.id);
      expect(new Set(ids).size).toBe(3);
      // `aria-labelledby` has to reach its own heading, not whichever
      // rendered first.
      for (const id of ids) {
        expect(document.querySelectorAll(`[id="${id}"]`)).toHaveLength(1);
      }
      // ...with both prompts inside it, which a lone question omits.
      expect(screen.getByText('Which clip')).toBeInTheDocument();
      expect(screen.getByText('Clips on the wall')).toBeInTheDocument();
      // The ungrouped one says its prompt once — it is its own heading
      // and does not repeat it inside. The count of three above already
      // measures that: a repeat would make four.
    });

    it('names the combination in the free-text box, not `undefined`', async () => {
      // A combination refinement has no `from_namespace`, and it only
      // draws a text box at all when its derivation came back empty —
      // so this is exactly the path where the placeholder is read.
      visit('?guide=wall&method=separate-wall');
      mockFetch((url) =>
        url.includes('/resolve')
          ? {
              ...RESOLVED_WITH_PARTS,
              refinements: [
                {
                  key: 'side-clips',
                  role: 'wall',
                  prompt: 'Side clips',
                  from_combination: 'connection',
                  unavailable: [],
                  because: {},
                  recommended: null,
                  selected: null,
                },
              ],
            }
          : GUIDE_DOCUMENT
      );

      render(<GuidePage />);

      expect(
        await screen.findByPlaceholderText('connection|...')
      ).toBeInTheDocument();
      expect(
        screen.queryByPlaceholderText('undefined|...')
      ).not.toBeInTheDocument();
    });

    it('explains the options in the other column while the question stands', async () => {
      // The first screen has no parts to show, and the difference
      // between three ways of building a wall is the whole decision.
      visit('?guide=wall');
      mockFetch((url) => (url.includes('/resolve') ? RESOLVED : GUIDE_DOCUMENT));

      render(<GuidePage />);

      expect(
        await screen.findByRole('heading', { name: 'What these mean' })
      ).toBeInTheDocument();
      expect(
        screen.getByText(/Floor and wall are independent\./)
      ).toBeInTheDocument();
      expect(
        screen.getByText('Everything prints separately and stacks.')
      ).toBeInTheDocument();
    });

    it('brings the explanation back when a settled question is reopened', async () => {
      // Going back to a choice is exactly when its explanation is
      // wanted again — that is what reopening it is for — and it must
      // not be the outstanding question's explanation that shows.
      visit('?guide=wall&method=separate-wall');
      const withSize = {
        ...RESOLVED_WITH_PARTS,
        steps: [
          ...RESOLVED_WITH_PARTS.steps,
          {
            key: 'size',
            prompt: 'What size tiles?',
            selected: null,
            options: [
              { key: '1x1', title: '1×1', blurb: 'One tile.', roles: {} },
            ],
          },
        ],
      };
      mockFetch((url) => (url.includes('/resolve') ? withSize : GUIDE_DOCUMENT));

      render(<GuidePage />);
      // The outstanding question is explained to begin with.
      expect(await screen.findByText('One tile.')).toBeInTheDocument();

      fireEvent.click(screen.getByRole('button', { name: /Separate wall/ }));

      // Now the reopened one is, including the answers not taken.
      expect(
        screen.getByText(/Floor and wall are independent\./)
      ).toBeInTheDocument();
      expect(
        screen.getByText('Everything prints separately and stacks.')
      ).toBeInTheDocument();
      expect(screen.queryByText('One tile.')).not.toBeInTheDocument();
    });

    it('never answers a reopening with the other questions', async () => {
      // A question with nothing written about it used to fall through
      // to "what you chose", so clicking one settled question printed
      // a summary of all of them — which reads as though the click did
      // something else entirely. Nothing to say means say nothing.
      visit('?guide=wall&method=separate-wall');
      const withPlainSize = {
        ...RESOLVED_WITH_PARTS,
        steps: [
          ...RESOLVED_WITH_PARTS.steps,
          {
            key: 'size',
            prompt: 'What size tiles?',
            selected: '1x1',
            options: [{ key: '1x1', title: '1×1', roles: {} }],
          },
        ],
      };
      mockFetch((url) =>
        url.includes('/resolve') ? withPlainSize : GUIDE_DOCUMENT
      );

      render(<GuidePage />);
      await screen.findByRole('heading', { name: 'What you chose' });

      fireEvent.click(screen.getByRole('button', { name: /What size tiles/ }));

      expect(
        screen.queryByRole('heading', { name: 'What you chose' })
      ).not.toBeInTheDocument();
      expect(
        screen.queryByText(/Floor and wall are independent\./)
      ).not.toBeInTheDocument();
    });

    it('does not confuse two questions that share an option key', async () => {
      // Option keys are only unique within their own question, and the
      // wall guide really does have two that share one: wall-print and
      // floor-print both offer `with-base`. Keyed on the option alone,
      // React matches the old card to the new one across a change of
      // question and keeps drawing a card whose question is gone.
      //
      // It takes a transition to show: on a first paint a duplicate
      // key still renders both.
      const printStep = (key: string, title: string, blurb: string) => ({
        key,
        prompt: `How should the ${key} print?`,
        selected: 'with-base',
        options: [{ key: 'with-base', title, blurb, roles: {} }],
      });
      const bothPrints = {
        ...RESOLVED_WITH_PARTS,
        steps: [
          ...RESOLVED_WITH_PARTS.steps,
          printStep('wall-print', 'Wall plus a base', 'The wall drops into a base.'),
          printStep('floor-print', 'Floor plus a base', 'The tile sits in a base.'),
        ],
      };
      // Choosing wall-on-tile gates both print questions away.
      const noPrints = {
        ...RESOLVED_WITH_PARTS,
        steps: [
          {
            ...RESOLVED_WITH_PARTS.steps[0],
            selected: 's2w',
          },
        ],
      };
      visit('?guide=wall&method=separate-wall');
      let resolved: unknown = bothPrints;
      mockFetch((url) => (url.includes('/resolve') ? resolved : GUIDE_DOCUMENT));

      render(<GuidePage />);
      expect(
        await screen.findByText('The wall drops into a base.')
      ).toBeInTheDocument();

      resolved = noPrints;
      fireEvent.click(screen.getByRole('button', { name: /Separate wall/ }));
      fireEvent.click(screen.getByRole('button', { name: /Modular \(s2w\)/ }));

      // Both print questions are gone, so neither card may survive.
      await screen.findByText('Everything prints separately and stacks.');
      expect(
        screen.queryByText('The wall drops into a base.')
      ).not.toBeInTheDocument();
      expect(
        screen.queryByText('The tile sits in a base.')
      ).not.toBeInTheDocument();
    });

    it('links the makers a description names', async () => {
      // The names live in the prose and the URLs beside it, so an
      // author writes a sentence rather than markup — and a name that
      // appears twice links twice without them thinking about it.
      visit('?guide=wall');
      mockFetch((url) => (url.includes('/resolve') ? RESOLVED : GUIDE_DOCUMENT));

      render(<GuidePage />);

      const links = await screen.findAllByRole('link', {
        name: 'Printable Scenery',
      });
      expect(links).toHaveLength(2);
      expect(links[0]).toHaveAttribute('href', 'https://www.printablescenery.com');
      // Opening someone else's site should not navigate away from a
      // build in progress, and an untrusted target needs the opener
      // severed.
      expect(links[0]).toHaveAttribute('target', '_blank');
      expect(links[0]).toHaveAttribute('rel', expect.stringContaining('noopener'));
    });

    it('links the longest name that fits, and one with brackets in it', async () => {
      // Two properties of `linked`, neither held: the phrases are
      // matched longest-first so a longer name wins over a shorter one
      // it contains, and each is escaped before it goes into the
      // alternation — an unescaped `(` is a capture group, which both
      // stops the name matching itself and splits the prose wrong.
      visit('?guide=wall&method=separate-wall');
      const withBrackets = {
        ...RESOLVED_WITH_PARTS,
        steps: [
          {
            ...RESOLVED_WITH_PARTS.steps[0],
            selected: null,
            options: [
              {
                key: 'separate-wall',
                title: 'Separate wall',
                blurb: 'Others include Fat Dragon Games (FDG), or Fat Dragon.',
                // Shortest first on purpose: insertion order is what
                // the sort has to override, so listing them already
                // sorted would make it a no-op.
                links: {
                  'Fat Dragon': 'https://example.invalid/short',
                  'Fat Dragon Games (FDG)': 'https://www.fatdragongames.com',
                },
                roles: {},
              },
            ],
          },
        ],
      };
      mockFetch((url) =>
        url.includes('/resolve') ? withBrackets : GUIDE_DOCUMENT
      );

      render(<GuidePage />);

      expect(
        await screen.findByRole('link', { name: 'Fat Dragon Games (FDG)' })
      ).toHaveAttribute('href', 'https://www.fatdragongames.com');
      expect(
        screen.getByRole('link', { name: 'Fat Dragon' })
      ).toHaveAttribute('href', 'https://example.invalid/short');
    });

    it('explains a question that carries prose of its own', async () => {
      // Not every question is explained by its answers. What is true
      // of the size question — that sizes are in inches, that a 1 inch
      // hallway does not fit a mini — belongs to the question, and
      // repeating it on eight buttons would be absurd.
      visit('?guide=wall&method=separate-wall');
      const withPreamble = {
        ...RESOLVED_WITH_PARTS,
        steps: [
          ...RESOLVED_WITH_PARTS.steps,
          {
            key: 'size',
            prompt: 'What size tiles?',
            blurb: 'All tile sizes are in inches.\n\nOne inch is tight.',
            selected: null,
            options: [{ key: '2x2', title: '2×2', roles: {} }],
          },
        ],
      };
      mockFetch((url) =>
        url.includes('/resolve') ? withPreamble : GUIDE_DOCUMENT
      );

      render(<GuidePage />);

      expect(
        await screen.findByRole('heading', { name: 'What these mean' })
      ).toBeInTheDocument();
      // Both paragraphs, and not the previous question's explanation.
      expect(
        screen.getByText('All tile sizes are in inches.')
      ).toBeInTheDocument();
      expect(screen.getByText('One inch is tight.')).toBeInTheDocument();
      expect(
        screen.queryByText(/Floor and wall are independent\./)
      ).not.toBeInTheDocument();
    });

    it('explains what was chosen when the open question has nothing to say', async () => {
      // "What size tiles?" is eight numbers; explaining them would be
      // padding. Rather than leave a third of the page blank for it,
      // the column keeps explaining the choices already made.
      visit('?guide=wall&method=separate-wall');
      const withSize = {
        ...RESOLVED_WITH_PARTS,
        steps: [
          ...RESOLVED_WITH_PARTS.steps,
          {
            key: 'size',
            prompt: 'What size tiles?',
            selected: null,
            options: [
              { key: '1x1', title: '1×1', roles: {} },
              { key: '2x2', title: '2×2', roles: {} },
            ],
          },
        ],
      };
      mockFetch((url) => (url.includes('/resolve') ? withSize : GUIDE_DOCUMENT));

      render(<GuidePage />);

      expect(
        await screen.findByRole('heading', { name: 'What you chose' })
      ).toBeInTheDocument();
      expect(
        screen.getByText(/Floor and wall are independent\./)
      ).toBeInTheDocument();
    });

    it('explains what was chosen once there is nothing left to ask', async () => {
      // The column does not go blank when the questions run out: the
      // same words are still the reason this build is this build. What
      // changes is that only the chosen answer is described — the ones
      // not taken are no longer a choice to explain.
      visit('?guide=wall&method=separate-wall');
      mockFetch((url) =>
        url.includes('/resolve') ? RESOLVED_WITH_PARTS : GUIDE_DOCUMENT
      );

      render(<GuidePage />);
      await screen.findByText('a dungeon stone wall');

      expect(
        screen.getByRole('heading', { name: 'What you chose' })
      ).toBeInTheDocument();
      expect(
        screen.queryByRole('heading', { name: 'What these mean' })
      ).not.toBeInTheDocument();
      expect(
        screen.getByText(/Floor and wall are independent\./)
      ).toBeInTheDocument();
      expect(
        screen.queryByText('Everything prints separately and stacks.')
      ).not.toBeInTheDocument();
    });

    it('draws a closed refinement as buttons, and answers with one', async () => {
      visit('?guide=wall&method=separate-wall');
      mockFetch((url) =>
        url.includes('/resolve') ? RESOLVED_WITH_PARTS : GUIDE_DOCUMENT
      );

      render(<GuidePage />);
      // No text box for this one, and a label made from the tag when
      // the choice carries no title.
      const cave = await screen.findByRole('button', { name: 'Cave' });
      expect(
        screen.getByRole('button', { name: 'Dungeon stone' })
      ).toBeInTheDocument();
      expect(
        screen.queryByPlaceholderText('texture|...')
      ).toBeInTheDocument(); // the open one is still a box

      fireEvent.click(cave);

      await waitFor(() =>
        expect(window.location.search).toContain(
          'floor-texture=texture%7Ccave'
        )
      );
    });

    it('clears a closed refinement by picking its answer again', async () => {
      visit('?guide=wall&method=separate-wall&floor-texture=texture|cave');
      mockFetch((url) =>
        url.includes('/resolve')
          ? {
              ...RESOLVED_WITH_PARTS,
              refinements: RESOLVED_WITH_PARTS.refinements.map((r) =>
                r.key === 'floor-texture'
                  ? { ...r, selected: 'texture|cave' }
                  : r
              ),
            }
          : GUIDE_DOCUMENT
      );

      render(<GuidePage />);
      // Folded to its answer; open it to change your mind.
      fireEvent.click(await screen.findByRole('button', { name: /Cave/ }));
      const cave = screen.getByRole('button', { name: 'Cave' });
      expect(cave).toHaveAttribute('aria-pressed', 'true');

      fireEvent.click(cave);

      await waitFor(() =>
        expect(window.location.search).not.toContain('floor-texture')
      );
    });

    it('turns every part together when the list is dragged', async () => {
      // The pieces are different sheets, so they are kept in step by
      // angle *name*. A list where one piece faced another way would
      // be answering a different question.
      visit('?guide=wall&method=separate-wall');
      mockFetch((url) =>
        url.includes('/resolve') ? RESOLVED_WITH_PARTS : GUIDE_DOCUMENT
      );

      render(<GuidePage />);
      const sprite = await screen.findByLabelText(
        /a dungeon stone wall, seen from the front/
      );
      const surface = sprite.closest('.guide-parts')!.querySelector('.select-none')!;

      // Three thresholds to the right is three steps round the ring,
      // which from front-left lands on `right`.
      fireEvent.mouseDown(surface, { button: 0, clientX: 100, clientY: 100 });
      fireEvent.mouseMove(window, { clientX: 193, clientY: 100 });
      fireEvent.mouseUp(window);

      // The base has a `right` frame and turns to it.
      expect(
        screen.getByLabelText(/a dungeon stone base, seen from the right/)
      ).toBeInTheDocument();
      // The wall's sheet declares only `back` and `front`, so it falls
      // back to its default frame — and says which side that is. It
      // used to claim "seen from the right" while drawing the back,
      // which is the one thing a label must not do.
      expect(
        screen.getByLabelText(/a dungeon stone wall, seen from the back/)
      ).toBeInTheDocument();
      expect(
        screen.queryByLabelText(/a dungeon stone wall, seen from the right/)
      ).toBeNull();
      // And it is not only the label that says so: a sheet missing a
      // side is a generation gap, so it reaches the console too.
      expect(console.warn).toHaveBeenCalledWith(
        'sprite for %s has no %s angle',
        'a dungeon stone wall',
        'right'
      );
    });

    it('takes every piece to a pole on a decisive vertical drag', async () => {
      // The parts list wires `onVertical` at all, which nothing here
      // covered — the shared hook's vertical arm was held only by the
      // older sprite-viewer tests, on the other consumer.
      visit('?guide=wall&method=separate-wall');
      mockFetch((url) =>
        url.includes('/resolve') ? RESOLVED_WITH_PARTS : GUIDE_DOCUMENT
      );

      render(<GuidePage />);
      const sprite = await screen.findByLabelText(
        /a dungeon stone base, seen from the front/
      );
      const surface = sprite
        .closest('.guide-parts')!
        .querySelector('.select-none')!;

      // Mostly upward and past the threshold: straight to the top,
      // rather than a step round the ring.
      fireEvent.mouseDown(surface, { button: 0, clientX: 100, clientY: 200 });
      fireEvent.mouseMove(window, { clientX: 110, clientY: 100 });
      fireEvent.mouseUp(window);

      expect(
        screen.getByLabelText(/a dungeon stone base, seen from the top/)
      ).toBeInTheDocument();
    });

    it('turns the same distance whichever way the drag goes', async () => {
      // 45px is one and a half thresholds. `Math.floor` gave 1 step
      // right and -2 left, so the same gesture turned further one way
      // than the other; `Math.trunc` gives 1 either way. Both the
      // existing page drags are rightward and whole multiples, where
      // the two agree — which is why the fix was unpinned.
      visit('?guide=wall&method=separate-wall');
      mockFetch((url) =>
        url.includes('/resolve') ? RESOLVED_WITH_PARTS : GUIDE_DOCUMENT
      );

      render(<GuidePage />);
      const sprite = await screen.findByLabelText(
        /a dungeon stone base, seen from the front/
      );
      const surface = sprite.closest('.guide-parts')!.querySelector('.select-none')!;

      // On the side widget rather than a picture: it is keyed by
      // angle name, so it reports the view the drag reached whether
      // or not a given sheet has a frame for it.
      expect(
        screen.getByRole('button', { name: 'front-left' })
      ).toHaveAttribute('aria-pressed', 'true');

      // One and a half thresholds to the LEFT: one step back, the
      // same distance the identical rightward drag would travel.
      fireEvent.mouseDown(surface, { button: 0, clientX: 100, clientY: 100 });
      fireEvent.mouseMove(window, { clientX: 55, clientY: 100 });
      fireEvent.mouseUp(window);

      expect(screen.getByRole('button', { name: 'left' })).toHaveAttribute(
        'aria-pressed',
        'true'
      );
    });

    it('does not open the tag search at the end of a drag', async () => {
      // The picture is also the button that opens the search, so
      // letting go after turning it must not count as a click.
      visit('?guide=wall&method=separate-wall');
      mockFetch((url) =>
        url.includes('/resolve') ? RESOLVED_WITH_PARTS : GUIDE_DOCUMENT
      );

      render(<GuidePage />);
      const sprite = await screen.findByLabelText(/a dungeon stone wall, seen/);
      const surface = sprite.closest('.guide-parts')!.querySelector('.select-none')!;

      fireEvent.mouseDown(surface, { button: 0, clientX: 100, clientY: 100 });
      fireEvent.mouseMove(window, { clientX: 200, clientY: 100 });
      fireEvent.mouseUp(window);
      fireEvent.click(sprite.closest('button')!);

      expect(screen.queryByTestId('part-modal')).not.toBeInTheDocument();
    });

    it('does not open the tag search at the end of a vertical drag either', async () => {
      // Only the horizontal handler was covered, so the `turned` flag
      // could be dropped from the vertical one and a drag to a pole
      // would open the dialog on release.
      visit('?guide=wall&method=separate-wall');
      mockFetch((url) =>
        url.includes('/resolve') ? RESOLVED_WITH_PARTS : GUIDE_DOCUMENT
      );

      render(<GuidePage />);
      const sprite = await screen.findByLabelText(/a dungeon stone wall, seen/);
      const surface = sprite
        .closest('.guide-parts')!
        .querySelector('.select-none')!;

      fireEvent.mouseDown(surface, { button: 0, clientX: 100, clientY: 200 });
      fireEvent.mouseMove(window, { clientX: 105, clientY: 100 });
      fireEvent.mouseUp(window);
      fireEvent.click(sprite.closest('button')!);

      expect(screen.queryByTestId('part-modal')).not.toBeInTheDocument();
    });

    it('drops an answer the catalog cannot supply, and says why', async () => {
      // Availability is its own request and arrives after the parts.
      // `texture` answered, so floor-texture is the question the third
      // column is explaining and its dropped answer has somewhere to
      // visibly not be.
      visit('?guide=wall&method=separate-wall&texture=texture|dungeon_stone');
      global.fetch = jest.fn((url: string) => {
        const body = url.includes('/availability')
          ? {
              unavailable: { 'floor-texture': ['texture|cave'] },
              because: {
                'floor-texture': {
                  'texture|cave': { part: 'Floor', question: 'size', prompt: 'What size?' },
                },
              },
            }
          : url.includes('/resolve')
            ? {
                ...RESOLVED_WITH_PARTS,
                refinements: RESOLVED_WITH_PARTS.refinements.map((r) =>
                  r.key === 'texture'
                    ? { ...r, selected: 'texture|dungeon_stone' }
                    : r
                ),
              }
            : GUIDE_DOCUMENT;
        return Promise.resolve({
          ok: true,
          status: 200,
          json: () => Promise.resolve(body),
        });
      }) as unknown as typeof fetch;

      render(<GuidePage />);

      await screen.findByRole('button', { name: 'Dungeon stone' });
      // Gone entirely once availability lands, and accounted for —
      // naming the part it would empty and the answer at fault, so
      // its absence is not a mystery.
      expect(
        screen.getByText(/Cave — no Floor for your "What size\?" answer/)
      ).toBeInTheDocument();
      expect(screen.queryByRole('button', { name: 'Cave' })).toBeNull();
      // And not described in the column beside it either, which would
      // read as though the choice is there and cannot be found.
      expect(screen.queryByText('Lumpy and irregular.')).not.toBeInTheDocument();
      // The answers that do work are still on offer.
      expect(
        screen.getByRole('button', { name: 'Dungeon stone' })
      ).toBeInTheDocument();
    });

    it('says when an answer does not connect to the other piece', async () => {
      visit('?guide=wall&method=separate-wall&texture=texture|dungeon_stone');
      global.fetch = jest.fn((url: string) => {
        const body = url.includes('/availability')
          ? {
              unavailable: { 'floor-texture': ['texture|cave'] },
              because: {
                'floor-texture': {
                  'texture|cave': {
                    part: 'Floor',
                    question: 'wall-clips',
                    prompt: 'The wall',
                    conflict: { with: 'DragonLock', part: 'Wall' },
                  },
                },
              },
            }
          : url.includes('/resolve')
            ? {
                ...RESOLVED_WITH_PARTS,
                refinements: RESOLVED_WITH_PARTS.refinements.map((r) =>
                  r.key === 'texture'
                    ? { ...r, selected: 'texture|dungeon_stone' }
                    : r
                ),
              }
            : GUIDE_DOCUMENT;
        return Promise.resolve({
          ok: true,
          status: 200,
          json: () => Promise.resolve(body),
        });
      }) as unknown as typeof fetch;

      render(<GuidePage />);

      await screen.findByRole('button', { name: 'Dungeon stone' });
      expect(
        screen.getByText("Cave — doesn't connect to a DragonLock wall")
      ).toBeInTheDocument();
      expect(screen.queryByText(/Cave — no Floor/)).toBeNull();
    });

    it('drops a step answer too, not only a refinement', async () => {
      // Steps and refinements are the same question to the person
      // answering, and a dead answer is as useless in either.
      visit('?guide=wall');
      global.fetch = jest.fn((url: string) => {
        const body = url.includes('/availability')
          ? {
              unavailable: { method: ['s2w'] },
              because: { method: { s2w: { part: 'Wall' } } },
            }
          : url.includes('/resolve')
            ? RESOLVED
            : GUIDE_DOCUMENT;
        return Promise.resolve({
          ok: true,
          status: 200,
          json: () => Promise.resolve(body),
        });
      }) as unknown as typeof fetch;

      render(<GuidePage />);

      await screen.findByRole('button', { name: /Separate wall/ });
      await waitFor(() =>
        expect(screen.queryByRole('button', { name: /Modular/ })).toBeNull()
      );
      // No single answer is to blame, so it says the honest half.
      expect(screen.getByText(/Modular \(s2w\) — no Wall$/)).toBeInTheDocument();
    });

    it('drops a yes/no the catalog cannot answer', async () => {
      // Pegs in a texture that has none is not a decision, and a
      // checkbox you cannot tick is worse than no checkbox.
      visit('?guide=wall&method=separate-wall');
      global.fetch = jest.fn((url: string) => {
        const body = url.includes('/availability')
          ? { unavailable: { 'side-locks': ['on'] }, because: {} }
          : url.includes('/resolve')
            ? RESOLVED_WITH_PARTS
            : GUIDE_DOCUMENT;
        return Promise.resolve({
          ok: true,
          status: 200,
          json: () => Promise.resolve(body),
        });
      }) as unknown as typeof fetch;

      render(<GuidePage />);

      await screen.findByRole('button', { name: 'Dungeon stone' });
      expect(screen.queryByRole('checkbox', { name: 'Side locks' })).toBeNull();
      // And the heading over it goes with it, rather than standing
      // over an empty section.
      expect(screen.queryByText('Side locks')).toBeNull();
    });

    it('stays usable when availability never arrives', async () => {
      // Greying is an improvement on a working page, not part of it.
      visit('?guide=wall&method=separate-wall');
      global.fetch = jest.fn((url: string) => {
        if (url.includes('/availability')) {
          return Promise.resolve({ ok: false, status: 500, json: () => Promise.resolve({}) });
        }
        return Promise.resolve({
          ok: true,
          status: 200,
          json: () =>
            Promise.resolve(
              url.includes('/resolve') ? RESOLVED_WITH_PARTS : GUIDE_DOCUMENT
            ),
        });
      }) as unknown as typeof fetch;

      render(<GuidePage />);

      expect(await screen.findByRole('button', { name: 'Cave' })).not.toBeDisabled();
      expect(await screen.findByText('a dungeon stone wall')).toBeInTheDocument();
    });

    it('does not apply one answer\'s dead-set to another answer\'s parts', async () => {
      // Availability and resolve are separate round trips, so they can
      // land out of order. The dead-set hides answers and drives the
      // "N options" bar, so pairing it with the wrong resolution
      // removes options that really are there. The pairing is by the
      // selections each one answers, not by the URL — the resolution
      // is deliberately allowed to lag.
      visit('?guide=wall&method=separate-wall');
      const seen: string[] = [];
      global.fetch = jest.fn((url: string) => {
        seen.push(url);
        // Availability answers for the *new* selections; resolve
        // fails, so the page keeps the parts for the old ones.
        // Only the *second* availability — the one for the answered
        // texture — carries a dead-set. The first must stay empty, or
        // the assertion cannot tell a correctly paired bar from a
        // mismatched one.
        const answered = url.includes('texture=');
        const body = url.includes('/availability')
          ? answered
            ? {
                unavailable: { texture: ['texture|cave'] },
                because: {},
                options: { wall: 4 },
              }
            : { unavailable: {}, because: {}, options: {} }
          : url.includes('/resolve')
            ? RESOLVED_WITH_PARTS
            : GUIDE_DOCUMENT;
        const failing = url.includes('/resolve') && answered;
        return Promise.resolve({
          ok: !failing,
          status: failing ? 500 : 200,
          statusText: failing ? 'Server Error' : 'OK',
          json: () => Promise.resolve(body),
        });
      }) as unknown as typeof fetch;

      render(<GuidePage />);
      await screen.findByRole('button', { name: 'Cave' });

      // Answer the texture. Resolve 500s and the old parts are kept;
      // availability succeeds for the new selections.
      fireEvent.click(screen.getByRole('button', { name: 'Cave' }));

      // Wait for the *error* rather than for the request to be sent:
      // it proves the failed resolve was processed and the old parts
      // kept, and the availability effect runs after it in the same
      // tick, so its response has landed too. Asserting on the
      // request alone let both arms of the mutation look identical.
      await screen.findByText(/Server Error/);
      await waitFor(() =>
        expect(
          seen.filter((u) => u.includes('/availability')).length
        ).toBeGreaterThan(1)
      );

      // The new dead-set must not reach the old parts: Cave is still
      // offered, and no options bar from the mismatched payload.
      expect(screen.getByRole('button', { name: 'Cave' })).toBeInTheDocument();
      expect(screen.queryByRole('button', { name: '4 options' })).toBeNull();
    });

    it('keeps the questions on screen when a later resolve fails', async () => {
      // The selections live only in the URL, so dropping the last good
      // resolution leaves a heading, a red line, and no control that
      // can change the state that caused the failure.
      visit('?guide=wall&method=separate-wall');
      let calls = 0;
      global.fetch = jest.fn((url: string) => {
        if (!url.includes('/resolve')) {
          return Promise.resolve({
            ok: true,
            status: 200,
            json: () =>
              Promise.resolve(
                url.includes('/availability')
                  ? { unavailable: {}, because: {}, options: {} }
                  : GUIDE_DOCUMENT
              ),
          });
        }
        calls += 1;
        // The first resolve succeeds; the second fails.
        const failing = calls > 1;
        return Promise.resolve({
          ok: !failing,
          status: failing ? 500 : 200,
          statusText: failing ? 'Server Error' : 'OK',
          json: () => Promise.resolve(failing ? {} : RESOLVED_WITH_PARTS),
        });
      }) as unknown as typeof fetch;

      render(<GuidePage />);
      await screen.findByRole('button', { name: 'Cave' });

      fireEvent.click(screen.getByRole('button', { name: 'Cave' }));

      // The error is shown, and the questions survive it, so the
      // person can answer their way back out.
      await screen.findByText(/500/);
      expect(screen.getByRole('button', { name: 'Dungeon stone' })).toBeInTheDocument();
    });

    it('shows which option is the chosen one', async () => {
      // Raised in both review rounds: forcing `aria-pressed` to false
      // and dropping the selected styling left the suite green, so
      // nothing held the page to showing an answer as answered.
      visit('?guide=wall&method=separate-wall');
      mockFetch((url) =>
        url.includes('/resolve') ? RESOLVED_WITH_PARTS : GUIDE_DOCUMENT
      );

      render(<GuidePage />);

      // An answered question collapses to its answer, so that is where
      // "which one did I pick" is shown. The other options are not on
      // screen at all until it is reopened.
      const summary = await screen.findByRole('button', {
        name: /Separate wall/,
      });
      expect(summary).toHaveAttribute('aria-expanded', 'false');
      expect(
        screen.queryByRole('button', { name: /Modular \(s2w\)/ })
      ).not.toBeInTheDocument();

      // Reopening shows every option, with the chosen one pressed.
      fireEvent.click(summary);

      expect(
        screen.getByRole('button', { name: /Separate wall/ })
      ).toHaveAttribute('aria-pressed', 'true');
      expect(
        screen.getByRole('button', { name: /Modular \(s2w\)/ })
      ).toHaveAttribute('aria-pressed', 'false');
    });

    it('offers one download per part that actually resolved', async () => {
      // Three parts, one of which matched nothing. The regression this
      // pins is the null part contributing
      // `/api/blueprints/undefined/download` to the list — which is a
      // 404 the person only discovers after clicking.
      visit('?guide=wall&method=separate-wall');
      mockFetch((url) =>
        url.includes('/resolve') ? RESOLVED_WITH_PARTS : GUIDE_DOCUMENT
      );

      render(<GuidePage />);
      fireEvent.click(await screen.findByText('Download all 2 files'));

      expect(downloaded).toEqual([
        ['/api/blueprints/bp-1/download', '/api/blueprints/bp-2/download'],
      ]);
    });

    it('says to print a shared file twice, and downloads it once', async () => {
      // A corner's two wings are often the same wall file.
      visit('?guide=wall&method=separate-wall');
      const wall = RESOLVED_WITH_PARTS.parts[0];
      const twins = {
        ...RESOLVED_WITH_PARTS,
        parts: [wall, { ...wall, role: 'right-wing', title: 'Right wing' }],
      };
      mockFetch((url) => (url.includes('/resolve') ? twins : GUIDE_DOCUMENT));

      render(<GuidePage />);
      expect(await screen.findByText('Print 2')).toBeInTheDocument();
      expect(screen.getByText('Same file as Wall')).toBeInTheDocument();
      fireEvent.click(screen.getByText('Download the file'));

      expect(downloaded).toEqual([['/api/blueprints/bp-1/download']]);
    });

    it('pictures an answer that has one, and drops a picture that fails', async () => {
      visit('?guide=wall');
      const [first, second] = RESOLVED.steps[0].options;
      const pictured = {
        ...RESOLVED,
        steps: [
          {
            ...RESOLVED.steps[0],
            options: [
              { ...first, image: 'https://objects.openforge.tools/a.webp' },
              second,
            ],
          },
        ],
      };
      mockFetch((url) => (url.includes('/resolve') ? pictured : GUIDE_DOCUMENT));

      const { container } = render(<GuidePage />);
      const answer = await screen.findByRole('button', { name: 'Separate wall' });
      const img = within(answer).getByRole('presentation', { hidden: true });
      expect(img).toHaveAttribute('src', 'https://objects.openforge.tools/a.webp');
      expect(container.querySelectorAll('button img')).toHaveLength(1);

      fireEvent.error(img);

      expect(container.querySelectorAll('button img')).toHaveLength(0);
    });

    it('pictures the answers of a reopened question', async () => {
      visit('?guide=wall&method=separate-wall');
      const [first, second] = RESOLVED.steps[0].options;
      const pictured = {
        ...RESOLVED_WITH_PARTS,
        steps: [
          {
            ...RESOLVED_WITH_PARTS.steps[0],
            options: [
              first,
              { ...second, image: 'https://objects.openforge.tools/b.webp' },
            ],
          },
        ],
      };
      mockFetch((url) => (url.includes('/resolve') ? pictured : GUIDE_DOCUMENT));

      render(<GuidePage />);
      fireEvent.click(await screen.findByRole('button', { name: /Separate wall/ }));
      const answer = await screen.findByRole('button', { name: 'Modular (s2w)' });

      expect(
        within(answer).getByRole('presentation', { hidden: true })
      ).toHaveAttribute('src', 'https://objects.openforge.tools/b.webp');
    });

    it('offers no download button when nothing resolved', async () => {
      visit('?guide=wall&method=separate-wall');
      const nothing = {
        ...RESOLVED_WITH_PARTS,
        parts: RESOLVED_WITH_PARTS.parts.map((part) => ({
          ...part,
          blueprint: null,
        })),
      };
      mockFetch((url) => (url.includes('/resolve') ? nothing : GUIDE_DOCUMENT));

      render(<GuidePage />);
      await screen.findByText('Wall');

      expect(
        screen.queryByRole('button', { name: /^Download/ })
      ).not.toBeInTheDocument();
    });

    it('shows a refinement its current answer', async () => {
      // The answer lives in the URL, so a shared link has to arrive
      // with the box filled in. `defaultValue` is what does that, and
      // an uncontrolled input reads empty without it whatever the
      // refinement says.
      visit('?guide=wall&method=separate-wall&texture=texture|dungeon_stone');
      mockFetch((url) =>
        url.includes('/resolve')
          ? {
              ...RESOLVED_WITH_PARTS,
              refinements: RESOLVED_WITH_PARTS.refinements.map((r) =>
                r.key === 'texture'
                  ? { ...r, selected: 'texture|dungeon_stone' }
                  : r
              ),
            }
          : GUIDE_DOCUMENT
      );

      render(<GuidePage />);

      // Answered, so it is folded to its answer — and that is where
      // the answer is shown now.
      const summary = await screen.findByRole('button', {
        name: /texture\|dungeon_stone/,
      });
      expect(summary).toHaveAttribute('aria-expanded', 'false');

      // Reopened, the box still arrives filled in: `defaultValue` is
      // what does that, and an uncontrolled input reads empty without
      // it whatever the refinement says.
      fireEvent.click(summary);
      const box = (await screen.findByPlaceholderText(
        'texture|...'
      )) as HTMLInputElement;
      expect(box.value).toBe('texture|dungeon_stone');
    });

    it('marks an answer as chosen before the resolution lands', async () => {
      // A click rewrites the URL at once and the parts take a round
      // trip to catch up. Drawing the chosen answer from the resolution
      // alone left the button looking unpressed for the whole wait, so
      // people clicked again not knowing the first had registered.
      visit('?guide=wall');
      let resolves = 0;
      global.fetch = jest.fn((url: string) => {
        if (!url.includes('/resolve')) {
          return Promise.resolve({
            ok: true,
            status: 200,
            json: () => Promise.resolve(GUIDE_DOCUMENT),
          });
        }
        resolves += 1;
        // The first lands so the questions render; the one the click
        // causes never does.
        const body =
          resolves === 1 ? Promise.resolve(RESOLVED) : new Promise(() => {});
        return Promise.resolve({ ok: true, status: 200, json: () => body });
      }) as unknown as typeof fetch;

      render(<GuidePage />);
      const separate = await screen.findByRole('button', {
        name: /Separate wall/,
      });
      expect(separate).toHaveAttribute('aria-pressed', 'false');

      fireEvent.click(separate);

      // Still waiting on the catalog, and already visibly taken.
      await waitFor(() =>
        expect(
          screen.getByRole('button', { name: /Separate wall/ })
        ).toHaveAttribute('aria-pressed', 'true')
      );
      // And the question stays open: the point is to show the answer
      // was heard, not to fold it away before the parts exist.
      expect(
        screen.getByRole('button', { name: /Modular \(s2w\)/ })
      ).toBeInTheDocument();
    });

    it('lets the newest answer win when an older one lands last', async () => {
      // Every click re-fires the resolve effect, and the network does
      // not promise to answer in order. Without the `current` guard
      // the first, slower answer arrives last and overwrites the one
      // the person is actually looking at — so the page shows the
      // parts for a method they already changed their mind about.
      visit('?guide=wall');
      const pending: ((value: unknown) => void)[] = [];
      let resolves = 0;
      global.fetch = jest.fn((url: string) => {
        if (!url.includes('/resolve')) {
          return Promise.resolve({
            ok: true,
            status: 200,
            json: () => Promise.resolve(GUIDE_DOCUMENT),
          });
        }
        resolves += 1;
        // The first one lands, so the questions render and can be
        // clicked. The two after it are held open by hand.
        const body =
          resolves === 1
            ? Promise.resolve(RESOLVED)
            : new Promise((resolve) => pending.push(resolve));
        return Promise.resolve({ ok: true, status: 200, json: () => body });
      }) as unknown as typeof fetch;

      render(<GuidePage />);
      fireEvent.click(
        await screen.findByRole('button', { name: /Separate wall/ })
      );
      await waitFor(() => expect(pending).toHaveLength(1));
      fireEvent.click(screen.getByRole('button', { name: /Modular \(s2w\)/ }));
      await waitFor(() => expect(pending).toHaveLength(2));

      // Newest first, then the stale one — the order that breaks it.
      pending[pending.length - 1](RESOLVED_WITH_PARTS);
      await screen.findByText('a dungeon stone wall');
      pending[pending.length - 2]({
        ...RESOLVED_WITH_PARTS,
        parts: [
          {
            ...RESOLVED_WITH_PARTS.parts[0],
            blueprint: {
              ...RESOLVED_WITH_PARTS.parts[0].blueprint,
              blueprint_name: 'the wall for the method they left',
            },
          },
        ],
      });

      // The stale answer has to be given its chance to land before
      // this is asserted, or the assertion passes on timing rather
      // than on the guard. A macrotask boundary rather than a count
      // of microtask flushes: a setTimeout callback runs only once
      // the queue is drained, whatever the promise chain's depth, so
      // there is no tick count here to be coupled to the
      // implementation. The two flushes this replaced did in fact
      // still catch the regression with three extra hops added to
      // that chain — `act` drains microtasks itself — so this is
      // removing a dependency, not fixing a demonstrated break.
      await act(async () => {
        await new Promise((resolve) => setTimeout(resolve, 0));
      });

      expect(screen.getByText('a dungeon stone wall')).toBeInTheDocument();
      expect(
        screen.queryByText('the wall for the method they left')
      ).not.toBeInTheDocument();
    });

    it('draws the sprite frame named front-left, not frame zero', async () => {
      // Every piece has to be seen from the same direction for the
      // parts list to show whether they go together, and the index of
      // 'front-left' is not the same in every sheet.
      visit('?guide=wall&method=separate-wall');
      mockFetch((url) =>
        url.includes('/resolve') ? RESOLVED_WITH_PARTS : GUIDE_DOCUMENT
      );

      render(<GuidePage />);
      const sprite = await screen.findByLabelText(
        'a dungeon stone wall, seen from the front-left'
      );

      // Frame 7 of a 5-wide, 2-tall sheet: row 1, column 2. Asserted
      // relative to the rendered tile so that changing how large the
      // pieces are drawn does not break this — what it pins is which
      // frame, not how big.
      const tile = parseInt(sprite.style.width, 10);
      expect(tile).toBeGreaterThan(0);
      expect(sprite).toHaveStyle({
        backgroundImage: 'url(https://objects.openforge.tools/thumb.png)',
        backgroundPosition: `-${2 * tile}px -${1 * tile}px`,
        backgroundSize: `${5 * tile}px ${2 * tile}px`,
      });
    });

    it('draws the thumbnail rather than whichever image came first', async () => {
      visit('?guide=wall&method=separate-wall');
      mockFetch((url) =>
        url.includes('/resolve') ? RESOLVED_WITH_PARTS : GUIDE_DOCUMENT
      );

      render(<GuidePage />);
      const sprite = await screen.findByLabelText(
        'a dungeon stone wall, seen from the front-left'
      );

      expect(sprite).toHaveStyle({
        backgroundImage: 'url(https://objects.openforge.tools/thumb.png)',
      });
      // The documentation image sorts first and must not be drawn.
      expect(document.body.innerHTML).not.toContain('diagram.png');
    });

    it('falls back to a plain picture when a thumbnail is not a sprite', async () => {
      visit('?guide=wall&method=separate-wall');
      const flat = {
        ...RESOLVED_WITH_PARTS,
        parts: [
          {
            ...RESOLVED_WITH_PARTS.parts[0],
            blueprint: {
              ...RESOLVED_WITH_PARTS.parts[0].blueprint,
              images: [
                {
                  id: 'img-flat',
                  image_name: 'a render',
                  image_url: 'https://objects.openforge.tools/flat.png',
                  image_type: 'thumbnail',
                },
              ],
            },
          },
        ],
      };
      mockFetch((url) => (url.includes('/resolve') ? flat : GUIDE_DOCUMENT));

      render(<GuidePage />);

      const picture = await screen.findByAltText('a dungeon stone wall');
      expect(picture).toHaveAttribute(
        'src',
        'https://objects.openforge.tools/flat.png'
      );
    });

    it('says so when a part has no picture at all', async () => {
      visit('?guide=wall&method=separate-wall');
      mockFetch((url) =>
        url.includes('/resolve') ? RESOLVED_WITH_PARTS : GUIDE_DOCUMENT
      );

      render(<GuidePage />);
      await screen.findByText('a dungeon stone wall');

      // One: the floor base resolved to no blueprint at all. The two
      // parts that did resolve both carry a sheet.
      expect(screen.getAllByText('no picture')).toHaveLength(1);
    });

    it('offers the refinements the backend says are available', async () => {
      visit('?guide=wall&method=separate-wall');
      mockFetch((url) =>
        url.includes('/resolve') ? RESOLVED_WITH_PARTS : GUIDE_DOCUMENT
      );

      render(<GuidePage />);

      expect(await screen.findByText('Texture')).toBeInTheDocument();
    });

    it('drops a tracking parameter rather than sending it to the API', async () => {
      // The share-link case: /resolve 400s on a key it does not know,
      // so a link that has been through Facebook must not forward it.
      visit('?guide=wall&method=separate-wall&fbclid=IwAR123&utm_source=mail');
      const urls: string[] = [];
      mockFetch((url) => {
        urls.push(url);
        return url.includes('/resolve') ? RESOLVED_WITH_PARTS : GUIDE_DOCUMENT;
      });

      render(<GuidePage />);
      await screen.findByText('a dungeon stone wall');

      const resolves = urls.filter((url) => url.includes('/resolve'));
      expect(resolves).toEqual([
        '/api/guides/wall/resolve?method=separate-wall',
      ]);
      expect(resolves[0]).not.toContain('fbclid');
      expect(resolves[0]).not.toContain('utm_source');
    });

    it('answers a toggle refinement, and un-answers it', async () => {
      visit('?guide=wall&method=separate-wall');
      const urls: string[] = [];
      mockFetch((url) => {
        urls.push(url);
        return url.includes('/resolve') ? RESOLVED_WITH_PARTS : GUIDE_DOCUMENT;
      });

      render(<GuidePage />);
      const toggle = await screen.findByLabelText('Side locks: No');

      fireEvent.click(toggle);
      await waitFor(() =>
        expect(urls).toContain(
          '/api/guides/wall/resolve?method=separate-wall&side-locks=on'
        )
      );
      expect(window.location.search).toContain('side-locks=on');
    });

    it('answers a namespace refinement with the tag typed into it', async () => {
      visit('?guide=wall&method=separate-wall');
      const urls: string[] = [];
      mockFetch((url) => {
        urls.push(url);
        return url.includes('/resolve') ? RESOLVED_WITH_PARTS : GUIDE_DOCUMENT;
      });

      render(<GuidePage />);
      const picker = await screen.findByLabelText('Texture');

      fireEvent.blur(picker, { target: { value: 'texture|towne' } });

      await waitFor(() =>
        expect(urls).toContain(
          '/api/guides/wall/resolve?method=separate-wall&texture=texture%7Ctowne'
        )
      );
    });

    it('commits the typed tag on Enter, not only on clicking away', async () => {
      // There is no form here to submit, so `onKeyDown` handing the
      // work to the blur above is the whole of what makes Enter apply
      // what you typed. Deleting that handler left every other test in
      // this file green, including the blur one directly above.
      visit('?guide=wall&method=separate-wall');
      const urls: string[] = [];
      mockFetch((url) => {
        urls.push(url);
        return url.includes('/resolve') ? RESOLVED_WITH_PARTS : GUIDE_DOCUMENT;
      });

      render(<GuidePage />);
      const picker = await screen.findByLabelText('Texture');
      picker.focus();
      fireEvent.change(picker, { target: { value: 'texture|towne' } });

      // The control for the assertion below: typing alone commits
      // nothing, so what passes afterwards is Enter's doing and not
      // the change event's.
      expect(urls.filter((url) => url.includes('texture'))).toEqual([]);

      // And an ordinary keystroke commits nothing either. Without this
      // arm, making the blur unconditional — so every character you type
      // fires a resolve and an availability — passes: the assertion
      // above runs before any key is pressed, so there is nothing for it
      // to trip on. The `act` is load-bearing; the requests would
      // otherwise land after the assertion.
      fireEvent.keyDown(picker, { key: 'a' });
      await act(async () => {});
      expect(urls.filter((url) => url.includes('texture'))).toEqual([]);

      fireEvent.keyDown(picker, { key: 'Enter' });

      await waitFor(() =>
        expect(urls).toContain(
          '/api/guides/wall/resolve?method=separate-wall&texture=texture%7Ctowne'
        )
      );
      expect(window.location.search).toContain('texture=texture%7Ctowne');
    });

    it('drops a refinement from the URL when it is cleared', async () => {
      // The null branch of `select`: writing the empty string instead
      // would send `?texture=` and the API would refuse it.
      visit('?guide=wall&method=separate-wall&texture=texture%7Ctowne');
      const urls: string[] = [];
      mockFetch((url) => {
        urls.push(url);
        return url.includes('/resolve') ? RESOLVED_WITH_PARTS : GUIDE_DOCUMENT;
      });

      render(<GuidePage />);
      const picker = await screen.findByLabelText('Texture');

      fireEvent.blur(picker, { target: { value: '  ' } });

      await waitFor(() =>
        expect(urls).toContain('/api/guides/wall/resolve?method=separate-wall')
      );
      expect(window.location.search).not.toContain('texture');
    });

    it('says so when the guide in the URL does not exist', async () => {
      visit('?guide=nonesuch');
      global.fetch = jest.fn(() =>
        Promise.resolve({ ok: false, status: 404, statusText: 'Not Found' })
      ) as unknown as typeof fetch;

      render(<GuidePage />);

      expect(
        await screen.findByText("No guide called 'nonesuch'.")
      ).toBeInTheDocument();
    });

    it('does not claim a guide is missing when the server merely failed', async () => {
      // The side the distinction was added for, and the side that had
      // no test: a 500 or a dropped connection told the person their
      // guide did not exist and sent them off to check a URL that was
      // fine.
      visit('?guide=wall');
      global.fetch = jest.fn(() =>
        Promise.resolve({
          ok: false,
          status: 500,
          statusText: 'Server Error',
          json: () => Promise.resolve({}),
        })
      ) as unknown as typeof fetch;

      render(<GuidePage />);

      expect(await screen.findByText(/Could not load 'wall'/)).toBeInTheDocument();
      expect(screen.queryByText("No guide called 'wall'.")).toBeNull();
    });

    it('shows the error when the selections do not describe a state', async () => {
      visit('?guide=wall&method=nonesuch');
      global.fetch = jest.fn((url: string) =>
        Promise.resolve(
          url.includes('/resolve')
            ? {
                ok: false,
                status: 400,
                statusText: 'Bad Request',
                json: () =>
                  Promise.resolve({
                    error: "step 'method' has no option 'nonesuch'",
                  }),
              }
            : {
                ok: true,
                status: 200,
                json: () => Promise.resolve(GUIDE_DOCUMENT),
              }
        )
      ) as unknown as typeof fetch;

      render(<GuidePage />);

      expect(
        await screen.findByText("step 'method' has no option 'nonesuch'")
      ).toBeInTheDocument();
    });
  });
});

describe('moving between guides', () => {
  /**
   * The previous version kept the selections in React state that was
   * never keyed to the guide, so answering one guide and then opening
   * another sent the first guide's answers to the second. The strict
   * API answered 400 and nothing the person did afterwards could clear
   * it, because the stale state always won.
   */
  it("does not send one guide's answers to the next", async () => {
    visit('?guide=wall&method=separate-wall');
    const urls: string[] = [];
    mockFetch((url) => {
      urls.push(url);
      if (url.includes('/resolve')) return RESOLVED_WITH_PARTS;
      return url.includes('/floor')
        ? {
            guide_key: 'floor',
            document: {
              key: 'floor',
              title: 'How do I make a floor?',
              steps: [{ key: 'style', prompt: 'Which style?', options: [] }],
              refinements: [],
              roles: {},
            },
          }
        : GUIDE_DOCUMENT;
    });

    render(<GuidePage />);
    await screen.findByText('a dungeon stone wall');

    // The back/forward case: the component stays mounted and the URL
    // changes underneath it. No `rerender` here on purpose — the
    // popstate subscription is the thing under test, and re-rendering
    // by hand would drive the update whether or not it is wired.
    await act(async () => {
      window.history.replaceState({}, '', '/guides/?guide=floor&style=flagstone');
      window.dispatchEvent(new PopStateEvent('popstate'));
    });

    await waitFor(() =>
      expect(urls).toContain('/api/guides/floor/resolve?style=flagstone')
    );
    expect(
      urls.filter((url) => url.includes('/floor/resolve') && url.includes('method='))
    ).toEqual([]);
  });

  /**
   * Both halves of the same hazard, and both need the second guide's
   * fetch held open: the bad state is the tick between the key
   * changing and the answer arriving, and in jsdom an unheld fetch
   * closes that window before anything can be asserted in it.
   */
  function movingToFloor() {
    const pending: ((value: unknown) => void)[] = [];
    let holdDocument = false;
    let holdResolve = false;
    const floorDocument = {
      guide_key: 'floor',
      document: {
        key: 'floor',
        title: 'How do I make a floor?',
        steps: [{ key: 'style', prompt: 'Which style?', options: [] }],
        refinements: [],
        roles: {},
      },
    };
    global.fetch = jest.fn((url: string) => {
      const held = () => new Promise((resolve) => pending.push(resolve));
      let body: unknown;
      if (url.includes('/floor/resolve')) {
        body = holdResolve ? held() : Promise.resolve(EMPTY_RESOLVED);
      } else if (url.includes('/api/guides/floor')) {
        body = holdDocument ? held() : Promise.resolve(floorDocument);
      } else if (url.includes('/resolve')) {
        body = Promise.resolve(RESOLVED_WITH_PARTS);
      } else {
        body = Promise.resolve(GUIDE_DOCUMENT);
      }
      return Promise.resolve({ ok: true, status: 200, json: () => body });
    }) as unknown as typeof fetch;
    return {
      pending,
      floorDocument,
      hold: (what: 'document' | 'resolve') => {
        holdDocument = what === 'document';
        holdResolve = what === 'resolve';
      },
      go: async () => {
        await act(async () => {
          window.history.replaceState({}, '', '/guides/?guide=floor');
          window.dispatchEvent(new PopStateEvent('popstate'));
        });
      },
    };
  }

  it("does not show one guide's parts under the next guide's title", async () => {
    // The resolution arrives a tick after the document. Held unkeyed,
    // that tick renders the new guide's heading over the old guide's
    // parts, with a Download button that works and fetches the wrong
    // pieces.
    visit('?guide=wall&method=separate-wall');
    const floor = movingToFloor();

    render(<GuidePage />);
    await screen.findByText('a dungeon stone wall');

    floor.hold('resolve');
    await floor.go();

    // The floor document has landed; its answer has not.
    await screen.findByRole('heading', { name: 'How do I make a floor?' });
    expect(screen.queryByText('a dungeon stone wall')).not.toBeInTheDocument();
    expect(
      screen.queryByRole('button', { name: /^Download/ })
    ).not.toBeInTheDocument();
  });

  it("does not ask the next guide with the last guide's document", async () => {
    // The document lags the key by a fetch, and the document is what
    // decides which query parameters belong to this guide. Held
    // unkeyed, the floor guide is asked using the wall's vocabulary.
    visit('?guide=wall&method=separate-wall');
    const floor = movingToFloor();

    render(<GuidePage />);
    await screen.findByText('a dungeon stone wall');

    floor.hold('document');
    await floor.go();

    // The key is floor and no floor document has arrived, so there is
    // nothing this page can honestly show yet — and above all not the
    // wall's question still sitting there answered.
    expect(
      screen.queryByRole('heading', { name: 'How do I make a wall?' })
    ).not.toBeInTheDocument();
    expect(screen.queryByText('a dungeon stone wall')).not.toBeInTheDocument();
  });

  /** The URL changes underneath a mounted page, as back/forward does it. */
  async function navigate(search: string) {
    await act(async () => {
      window.history.replaceState({}, '', `/guides/${search}`);
      window.dispatchEvent(new PopStateEvent('popstate'));
    });
  }

  it("does not keep the last guide's parts when the next one fails", async () => {
    // The failure arm of the same hazard. A failed resolve deliberately
    // keeps the last good one, and the updater that does it reads the
    // previous answer — which can belong to the guide just left. Unkeyed,
    // the wall's parts are restamped with the floor's key and render
    // under the floor's title with a working Download button.
    visit('?guide=wall&method=separate-wall');
    const floorDocument = {
      guide_key: 'floor',
      document: {
        key: 'floor',
        title: 'How do I make a floor?',
        steps: [{ key: 'style', prompt: 'Which style?', options: [] }],
        refinements: [],
        roles: {},
      },
    };
    global.fetch = jest.fn((url: string) => {
      const failing = url.includes('/floor/resolve');
      const body = url.includes('/api/guides/floor')
        ? floorDocument
        : url.includes('/resolve')
          ? RESOLVED_WITH_PARTS
          : GUIDE_DOCUMENT;
      return Promise.resolve({
        ok: !failing,
        status: failing ? 500 : 200,
        statusText: failing ? 'Server Error' : 'OK',
        json: () => Promise.resolve(failing ? {} : body),
      });
    }) as unknown as typeof fetch;

    render(<GuidePage />);
    await screen.findByText('a dungeon stone wall');

    await navigate('?guide=floor');

    // Wait for the failure to have been *processed*, not merely sent:
    // the absences below are true of a page that has not rendered yet,
    // so asserting them first would pass under the mutation too.
    await screen.findByText('Failed to resolve: 500 Server Error');
    expect(
      screen.getByRole('heading', { name: 'How do I make a floor?' })
    ).toBeInTheDocument();
    expect(screen.queryByText('a dungeon stone wall')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^Download/ })).toBeNull();
  });

  it("does not apply one guide's dead-set to the next guide's questions", async () => {
    // The key half of the dead-set pairing, whose `asked` half is
    // "does not apply one answer's dead-set to another answer's parts".
    // `asked` is the selections alone, so two guides with nothing
    // answered both stamp "[]" and only the key tells them apart.
    visit('?guide=wall');
    const floorDocument = {
      guide_key: 'floor',
      document: {
        key: 'floor',
        title: 'How do I make a floor?',
        steps: [{ key: 'style', prompt: 'Which style?', options: [] }],
        refinements: [],
        roles: {},
      },
    };
    global.fetch = jest.fn((url: string) => {
      let body: unknown;
      if (url.includes('/floor/availability')) {
        // Held open for the length of the test, so the only dead-set
        // in hand is the wall's.
        body = new Promise(() => {});
      } else if (url.includes('/availability')) {
        body = Promise.resolve({
          unavailable: { method: ['s2w'] },
          because: {},
          options: {},
        });
      } else if (url.includes('/resolve')) {
        body = Promise.resolve(RESOLVED);
      } else if (url.includes('/api/guides/floor')) {
        body = Promise.resolve(floorDocument);
      } else {
        body = Promise.resolve(GUIDE_DOCUMENT);
      }
      return Promise.resolve({ ok: true, status: 200, json: () => body });
    }) as unknown as typeof fetch;

    render(<GuidePage />);
    // The wall's dead-set has landed and is doing its job — without
    // this the test would pass on a page where no dead-set exists.
    await screen.findByRole('button', { name: /Separate wall/ });
    await waitFor(() =>
      expect(screen.queryByRole('button', { name: /Modular/ })).toBeNull()
    );

    await navigate('?guide=floor');

    // Same question key, nothing answered either side. The floor has
    // its own answer and no availability of its own, so every option
    // it offers stays on offer.
    await screen.findByRole('heading', { name: 'How do I make a floor?' });
    expect(
      await screen.findByRole('button', { name: /Modular/ })
    ).toBeInTheDocument();
  });
});

describe('inspecting a part', () => {
  it('turns every part to a side the ring cannot reach', async () => {
    // The side widget's other job. A drag only walks the horizontal
    // ring, so `top` and `bottom` are reachable by a decisive vertical
    // drag or by this button and nothing else — and the widget is a
    // readout in every other test, so its handler is what is unheld
    // rather than its rendering.
    visit('?guide=wall&method=separate-wall');
    mockFetch((url) =>
      url.includes('/resolve') ? RESOLVED_WITH_PARTS : GUIDE_DOCUMENT
    );

    render(<GuidePage />);
    await screen.findByLabelText(/a dungeon stone base, seen from the front/);

    fireEvent.click(screen.getByRole('button', { name: 'top' }));

    expect(
      await screen.findByLabelText(/a dungeon stone base, seen from the top/)
    ).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'top' })).toHaveAttribute(
      'aria-pressed',
      'true'
    );
  });

  it('closes the tag search when the dialog asks to close', async () => {
    visit('?guide=wall&method=separate-wall');
    mockFetch((url) =>
      url.includes('/resolve') ? RESOLVED_WITH_PARTS : GUIDE_DOCUMENT
    );

    render(<GuidePage />);
    fireEvent.click(await screen.findByLabelText(/a dungeon stone wall, seen/));
    // Open first: the absence below is true of a page that never
    // opened it, so it has to be shown shut *after* being shown open.
    expect(await screen.findByTestId('part-modal')).toBeInTheDocument();

    const close = modalProps[modalProps.length - 1].onClose as () => void;
    await act(async () => {
      close();
    });

    expect(screen.queryByTestId('part-modal')).toBeNull();
  });

  it('commits the free-text box on Enter', async () => {
    // There is no form here to submit, so without the keydown the only
    // way to apply what you typed is to click somewhere else.
    visit('?guide=wall&method=separate-wall');
    const urls: string[] = [];
    mockFetch((url) => {
      urls.push(url);
      return url.includes('/resolve') ? RESOLVED_WITH_PARTS : GUIDE_DOCUMENT;
    });

    render(<GuidePage />);
    const picker = await screen.findByLabelText('Texture');

    // Focused, because committing is `blur()` and jsdom fires no blur
    // for an element that never had focus.
    (picker as HTMLInputElement).focus();
    fireEvent.change(picker, { target: { value: 'texture|cave' } });
    fireEvent.keyDown(picker, { key: 'Enter' });

    await waitFor(() =>
      expect(urls).toContain(
        '/api/guides/wall/resolve?method=separate-wall&texture=texture%7Ccave'
      )
    );
  });

  it('names a derived answer by its count, and a curated one by its title', async () => {
    // `labelFor`'s other two arms. The fixture's own titles happen to
    // equal what deriving them would produce, so nothing told the
    // curated arm from the derived one; and no choice anywhere carried
    // a count, which `resolve` sends on every derived choice and is
    // the whole difference between two answers that otherwise look
    // equally good.
    visit('?guide=wall&method=separate-wall');
    mockFetch((url) =>
      url.includes('/resolve')
        ? {
            ...RESOLVED_WITH_PARTS,
            refinements: RESOLVED_WITH_PARTS.refinements.map((r) =>
              r.key === 'floor-texture'
                ? {
                    ...r,
                    choices: [
                      { tag: 'connection|openlock', count: 135 },
                      {
                        tag: 'connection|dragonlock',
                        title: 'DragonLock',
                        count: 46,
                      },
                    ],
                  }
                : r
            ),
          }
        : GUIDE_DOCUMENT
    );

    render(<GuidePage />);

    expect(
      await screen.findByRole('button', { name: 'Openlock (135)' })
    ).toBeInTheDocument();
    // Curated, and deliberately spelled differently from the tag, so
    // the derived fallback cannot produce it. No count either: a
    // curated title is the whole label, which is what the arm order
    // says and nothing held.
    expect(
      screen.getByRole('button', { name: 'DragonLock' })
    ).toBeInTheDocument();
  });

  it('offers no control for a question whose own pieces are decided', async () => {
    // The `> 1` boundary. `1 options` being absent while the wall has
    // six cannot see it, because the count shown is the busiest
    // narrowed role's — widening the predicate changes nothing while
    // any of them has more than one. What separates them is a
    // *question* all of whose roles sit at one: `floor-texture`
    // narrows the floor alone.
    visit(
      '?guide=wall&method=separate-wall&texture=texture%7Cdungeon_stone&floor-texture=texture%7Cdungeon_stone'
    );
    // Both answered, because the control is only drawn on a question
    // that is folded to its answer.
    const answered = {
      ...RESOLVED_SETTLED,
      refinements: RESOLVED_SETTLED.refinements.map((r) =>
        r.key === 'texture'
          ? { ...r, selected: 'texture|dungeon_stone' }
          : r.key === 'floor-texture'
            ? // Pointed at the one role that has a part here, and that
              // part is the only thing it narrows — so this is the
              // question whose every piece is decided.
              {
                ...r,
                role: 'floor-base',
                selected: 'texture|dungeon_stone',
              }
            : r
      ),
    };
    mockFetch((url) =>
      url.includes('/availability')
        ? {
            unavailable: {},
            because: {},
            options: { wall: 6, 'floor-base': 1, 'wall-base': 1 },
          }
        : url.includes('/resolve')
          ? answered
          : GUIDE_DOCUMENT
    );

    render(<GuidePage />);
    // The wall's control proves the sweep landed and `more` was built,
    // so the absence below is an answer rather than a page that has
    // not got there yet.
    await screen.findAllByRole('button', { name: '6 options' });

    expect(screen.queryByRole('button', { name: '1 options' })).toBeNull();
  });

  it('opens the tag search on this part, with its preferences droppable', async () => {
    visit('?guide=wall&method=separate-wall');
    mockFetch((url) =>
      url.includes('/resolve') ? RESOLVED_WITH_PARTS : GUIDE_DOCUMENT
    );

    render(<GuidePage />);
    fireEvent.click(await screen.findByLabelText(/a dungeon stone wall, seen/));

    expect(await screen.findByTestId('part-modal')).toBeInTheDocument();
    const opened = modalProps[modalProps.length - 1];
    expect(opened.partName).toBe('Wall (wall)');
    // What the guide resolved, texture and all: opening on your own
    // wall is the useful place to start looking for another one.
    //
    // `accept` is absent on purpose. The search has no subtree
    // predicate, so passing one would be seeding the modal with a
    // term that is silently discarded — and a discarded restriction
    // is a wider set, which is the failure this assertion exists to
    // catch.
    expect(opened.configValues).toEqual({
      require: [{ tag: 'shape|wall' }, { tag: 'texture|dungeon_stone' }],
      deny: [{ tag: 'connection|side' }],
      deny_children: [{ tag: 'component|wall' }],
      allow: [{ tag: 'shape|square' }],
    });
    expect(opened.configValues).not.toHaveProperty('accept');
    // And the texture comes off from inside, so leaving the family is
    // a deliberate click rather than the default.
    expect(opened.removable).toEqual(['texture|dungeon_stone']);
  });

  it('describes the resolution on screen, not the one it opened on', async () => {
    // The dialog is a role, not a part. It used to hold the whole part
    // it was opened on, which is a snapshot of one resolution — so
    // after a later answer resolved that role to a different piece,
    // the dialog went on describing the old one, and picking in it
    // wrote a pin against a predicate the questions no longer agreed
    // to. Nothing caught that: every assertion about the dialog was
    // made on the resolution that opened it.
    visit('?guide=wall&method=separate-wall');
    let title = 'Wall';
    mockFetch((url) =>
      url.includes('/availability')
        ? { unavailable: {}, because: {}, options: { wall: 6, 'wall-base': 1 } }
        : url.includes('/resolve')
          ? {
              ...RESOLVED_SETTLED,
              parts: RESOLVED_SETTLED.parts.map((part) =>
                part.role === 'wall' ? { ...part, title } : part
              ),
            }
          : GUIDE_DOCUMENT
    );

    render(<GuidePage />);
    // Either of the two offers opens the same dialog on the same role;
    // this test is about what the dialog then describes, so it takes
    // the first.
    const [offer] = await screen.findAllByRole('button', {
      name: '6 options',
    });
    fireEvent.click(offer);
    expect(modalProps[modalProps.length - 1].partName).toBe('Wall (wall)');

    // Answer something else. The same role resolves to a new piece,
    // and the dialog is still open on that role.
    //
    // Reopening first, because every question is answered here — which
    // is what the offer now waits for — and an answered question folds
    // to its label. That is the real route to changing an answer.
    title = 'Wall, cave';
    // The folded answer is named for the answer, not for the question —
    // "Floor texture" is the heading above it. `Dungeon stone` is this
    // refinement's curated title and is unique; the wall's texture
    // folds to the raw tag, having no `choices` to give it a name.
    fireEvent.click(screen.getByRole('button', { name: 'Dungeon stone' }));
    fireEvent.click(await screen.findByRole('button', { name: /Cave/ }));

    await waitFor(() =>
      expect(modalProps[modalProps.length - 1].partName).toBe(
        'Wall, cave (wall)'
      )
    );
  });

  it('moves focus to the new view instead of dropping it on the body', async () => {
    // Following a link moves focus to the new document for free.
    // Intercepting the click keeps the document, so focus stayed on an
    // anchor that is no longer rendered and fell to `<body>` — which for
    // anyone on a keyboard or a screen reader is losing their place.
    visit('?guide=wall&method=separate-wall');
    mockFetch((url) =>
      url.includes('/availability')
        ? { unavailable: {}, because: {}, options: {} }
        : url.includes('/resolve')
          ? RESOLVED_WITH_PARTS
          : GUIDE_DOCUMENT
    );

    render(<GuidePage />);
    await screen.findByText('a dungeon stone wall');
    // Not stolen on a first load: a reader starts at the top of the
    // document and chooses when to move.
    expect(document.activeElement).toBe(document.body);

    fireEvent.click(screen.getByRole('link', { name: 'Back' }));

    await waitFor(() =>
      expect(document.activeElement).toBe(
        screen.getByRole('heading', { name: 'Guided builds', level: 1 })
      )
    );
  });

  it('resets the build without leaving the guide', async () => {
    // The answers are the address, so reloading keeps them and there is
    // otherwise no way to start over short of editing the URL. This
    // clears them and stays on the guide — distinct from `All guided
    // builds`, which leaves it.
    visit('?guide=wall&method=separate-wall&texture=texture|cave');
    mockFetch((url) =>
      url.includes('/availability')
        ? { unavailable: {}, because: {}, options: {} }
        : url.includes('/resolve')
          ? RESOLVED_WITH_PARTS
          : GUIDE_DOCUMENT
    );

    render(<GuidePage />);
    await screen.findByText('a dungeon stone wall');
    expect(window.location.search).toContain('texture=');

    fireEvent.click(screen.getByRole('button', { name: 'Reset build' }));

    await waitFor(() => expect(window.location.search).toBe('?guide=wall'));
    // Still on the guide, not back at the cards.
    expect(
      screen.queryByRole('heading', { name: 'Guided builds' })
    ).not.toBeInTheDocument();
  });

  it('does not claim the viewport it may not own', async () => {
    // This renders as the whole of `/guides` and as a tab panel that is
    // already sized by `.tabContent`. Asking for `h-screen` in both is
    // taller than one of them, which gave the pane a scrollbar *and*
    // the three columns their own — `src/app/guides/page.tsx` supplies
    // the viewport height for the route instead.
    //
    // A class assertion, because jsdom computes no layout: the class
    // string is the only observable carrier of this. It is the same
    // bug as the nested `<main>`, one property along — a component
    // that is both a route and a panel deciding something only its
    // container knows.
    visit('?guide=wall&method=separate-wall');
    mockFetch((url) =>
      url.includes('/availability')
        ? { unavailable: {}, because: {}, options: {} }
        : url.includes('/resolve')
          ? RESOLVED_WITH_PARTS
          : GUIDE_DOCUMENT
    );

    const { container } = render(<GuidePage />);
    await screen.findByText('a dungeon stone wall');

    const root = container.firstElementChild as HTMLElement;
    expect(root.className).toContain('lg:h-full');
    expect(root.className).not.toContain('h-screen');
  });

  it('offers a way back to the cards from a guide that loaded fine', async () => {
    visit('?guide=wall&method=separate-wall');
    mockFetch((url) =>
      url.includes('/availability')
        ? { unavailable: {}, because: {}, options: {} }
        : url.includes('/resolve')
          ? RESOLVED_WITH_PARTS
          : GUIDE_DOCUMENT
    );

    render(<GuidePage />);
    // The guide really is on screen: this is not passing on an error arm.
    await screen.findByText('a dungeon stone wall');

    const back = screen.getByRole('link', { name: 'Back' });
    // A real link, so it can be opened in a new tab.
    expect(back).toHaveAttribute('href', '/guides/');

    fireEvent.click(back);

    // Cleared in place: the guide is gone and the URL no longer names
    // one, without a document navigation.
    await waitFor(() =>
      expect(window.location.search).not.toContain('guide=')
    );
  });

  it('does not wait for a checkbox nobody has touched', async () => {
    // A toggle has a valid state before anyone touches it — off is an
    // answer. Counting it as unanswered means the offer never appears
    // until you explicitly tick or untick "Multifloor pegs?", which
    // nobody would think to do, so the shipped guide would never show
    // an options count at all.
    visit('?guide=wall&method=separate-wall');
    mockFetch((url) =>
      url.includes('/availability')
        ? { unavailable: {}, because: {}, options: { wall: 6, 'wall-base': 1 } }
        : url.includes('/resolve')
          ? {
              ...RESOLVED_SETTLED,
              refinements: [
                ...RESOLVED_SETTLED.refinements,
                {
                  key: 'pegs',
                  role: '*',
                  prompt: 'Multifloor pegs?',
                  on_tags: ['connection|pegs'],
                  unavailable: [],
                  because: {},
                  recommended: null,
                  selected: null,
                },
              ],
            }
          : GUIDE_DOCUMENT
    );

    render(<GuidePage />);

    expect(
      await screen.findByRole('button', { name: '6 options' })
    ).toBeInTheDocument();
  });

  it('waits for every question, not just the ones about this part', async () => {
    // The offer waits for the whole question column. Not for the
    // questions that narrow this part — being shown three bases while
    // the guide is still asking about the texture invites you to pick
    // one of three answers to a question it has not finished asking.
    //
    // The fixture is built so the two rules disagree, which the first
    // version of this test got wrong: it used the shipped counts, where
    // `wall-base` is 1 (below the >1 the offer needs) and `wall` is
    // narrowed by the unanswered `texture`, so *both* rules withheld
    // both parts and it passed under the mutant it was named against.
    //
    // Here `texture` is scoped to the wall, so nothing unanswered
    // narrows `wall-base` — a per-part rule offers its 3, and a
    // whole-column rule does not.
    visit('?guide=wall&method=separate-wall');
    mockFetch((url) =>
      url.includes('/availability')
        ? { unavailable: {}, because: {}, options: { wall: 1, 'wall-base': 3 } }
        : url.includes('/resolve')
          ? {
              ...RESOLVED_WITH_PARTS,
              refinements: RESOLVED_WITH_PARTS.refinements.map((r) =>
                r.key === 'texture' ? { ...r, role: 'wall' } : r
              ),
            }
          : GUIDE_DOCUMENT
    );

    render(<GuidePage />);
    // The part is on screen — this is not a test that nothing rendered.
    await screen.findByText('a dungeon stone wall');

    expect(screen.queryByRole('button', { name: '3 options' })).toBeNull();
  });

  it('offers the other pieces when the answer left more than one', async () => {
    // "Towne" is six walls and "dungeon stone" is one, and nothing on
    // the page said so. The count is how many pieces the part's own
    // predicate matches, so it is also what the dialog will show.
    visit('?guide=wall&method=separate-wall');
    mockFetch((url) =>
      url.includes('/availability')
        ? { unavailable: {}, because: {}, options: { wall: 6, 'wall-base': 1 } }
        : url.includes('/resolve')
          ? RESOLVED_SETTLED
          : GUIDE_DOCUMENT
    );

    render(<GuidePage />);

    // One, on the part. It used to appear in the question column too —
    // once per question that narrowed the part, so a part narrowed by
    // two questions got two identical buttons into one dialog about one
    // piece. The column offer is gone; the part owns it.
    const offers = await screen.findAllByRole('button', { name: '6 options' });
    expect(offers).toHaveLength(1);
    const more = offers[0];

    // One piece behind an answer is the guide having decided, and not
    // worth a control.
    expect(screen.queryByRole('button', { name: '1 options' })).toBeNull();
    // It opens the same dialog the picture does.
    fireEvent.click(more);
    expect(await screen.findByTestId('part-modal')).toBeInTheDocument();
    expect(modalProps[modalProps.length - 1].partName).toBe('Wall (wall)');
  });


  it('opens showing the part that was clicked', async () => {
    // You were looking at it when you clicked it. Opening on "No
    // Blueprint Selected" and a list would make you go and find the
    // thing you already had.
    visit('?guide=wall&method=separate-wall');
    mockFetch((url) =>
      url.includes('/resolve') ? RESOLVED_WITH_PARTS : GUIDE_DOCUMENT
    );

    render(<GuidePage />);
    fireEvent.click(await screen.findByLabelText(/a dungeon stone wall, seen/));

    await screen.findByTestId('part-modal');
    expect(modalProps[modalProps.length - 1].initialMd5).toBe('abc');
  });

  it('pins the part the person chose, and says whose choice it is', async () => {
    visit('?guide=wall&method=separate-wall');
    mockFetch((url) =>
      url.includes('/resolve') ? RESOLVED_WITH_PARTS : GUIDE_DOCUMENT
    );

    render(<GuidePage />);
    fireEvent.click(await screen.findByLabelText(/a dungeon stone wall, seen/));
    await screen.findByTestId('part-modal');

    const onPartSelected = modalProps[modalProps.length - 1]
      .onPartSelected as (name: string, blueprint: { file_md5: string }) => void;
    act(() => onPartSelected('Wall (wall)', { file_md5: 'chosen-md5' }));

    // The pin is a selection like any other, so it lands in the URL
    // and the link still describes the whole build.
    expect(window.location.search).toContain('part.wall=chosen-md5');
    // And the dialog closes: the question it was open to answer has
    // been answered.
    expect(screen.queryByTestId('part-modal')).not.toBeInTheDocument();
  });

  it('brings the questions that part answers into line with it', async () => {
    // Picking a cave wall out of the catalog while the texture
    // question says dungeon stone leaves the page contradicting
    // itself. The questions the piece answers are reset to what it is
    // — and in one write, because the URL is the state and two writes
    // would lose the first.
    visit('?guide=wall&method=separate-wall&texture=texture|dungeon_stone');
    mockFetch((url) =>
      url.includes('/resolve')
        ? {
            ...RESOLVED_WITH_PARTS,
            refinements: RESOLVED_WITH_PARTS.refinements.map((r) =>
              r.key === 'texture'
                ? {
                    ...r,
                    browsable: true,
                    selected: 'texture|dungeon_stone',
                    choices: [
                      { tag: 'texture|dungeon_stone' },
                      { tag: 'texture|cave' },
                    ],
                  }
                : r
            ),
          }
        : GUIDE_DOCUMENT
    );

    render(<GuidePage />);
    fireEvent.click(await screen.findByLabelText(/a dungeon stone wall, seen/));
    await screen.findByTestId('part-modal');

    const onPartSelected = modalProps[modalProps.length - 1]
      .onPartSelected as (
      name: string,
      blueprint: { file_md5: string; tags: string[] }
    ) => void;
    act(() =>
      onPartSelected('Wall (wall)', {
        file_md5: 'chosen-md5',
        tags: ['shape|wall', 'texture|cave'],
      })
    );

    const search = decodeURIComponent(window.location.search);
    expect(search).toContain('part.wall=chosen-md5');
    expect(search).toContain('texture=texture|cave');
    expect(search).not.toContain('texture=texture|dungeon_stone');
  });

  it('leaves the questions that part does not answer alone', async () => {
    // A question the dialog would not let you cross is not one the
    // dialog may rewrite: whatever was picked already agrees with it.
    visit('?guide=wall&method=separate-wall&texture=texture|dungeon_stone');
    mockFetch((url) =>
      url.includes('/resolve')
        ? {
            ...RESOLVED_WITH_PARTS,
            refinements: RESOLVED_WITH_PARTS.refinements.map((r) =>
              r.key === 'texture'
                ? {
                    ...r,
                    selected: 'texture|dungeon_stone',
                    choices: [
                      { tag: 'texture|dungeon_stone' },
                      { tag: 'texture|cave' },
                    ],
                  }
                : r
            ),
          }
        : GUIDE_DOCUMENT
    );

    render(<GuidePage />);
    fireEvent.click(await screen.findByLabelText(/a dungeon stone wall, seen/));
    await screen.findByTestId('part-modal');

    const onPartSelected = modalProps[modalProps.length - 1]
      .onPartSelected as (
      name: string,
      blueprint: { file_md5: string; tags: string[] }
    ) => void;
    act(() =>
      onPartSelected('Wall (wall)', {
        file_md5: 'chosen-md5',
        tags: ['shape|wall', 'texture|cave'],
      })
    );

    expect(decodeURIComponent(window.location.search)).toContain(
      'texture=texture|dungeon_stone'
    );
  });

  it('marks a pinned part as the person\'s, and offers one way back', async () => {
    // A pinned part stops answering to the questions on the left, and
    // the card says so. The undo here is the question's — the card
    // offers its own only when no question can.
    visit('?guide=wall&method=separate-wall&part.wall=chosen-md5');
    const asked: string[] = [];
    mockFetch((url) => {
      asked.push(url);
      return url.includes('/resolve')
        ? {
            ...RESOLVED_WITH_PARTS,
            parts: RESOLVED_WITH_PARTS.parts.map((p) =>
              p.role === 'wall' ? { ...p, pinned: true } : p
            ),
          }
        : GUIDE_DOCUMENT;
    });

    render(<GuidePage />);
    await screen.findAllByText('a dungeon stone wall');

    // Forwarded to the backend, or a shared link would resolve
    // without the very part it was shared to show. The page sends
    // only the keys the guide owns, so a pin has to be one of them.
    expect(
      asked.some(
        (url) => url.includes('/resolve') && url.includes('part.wall=chosen-md5')
      )
    ).toBe(true);
    expect(screen.getByText('You picked this part')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /^undo/ }));
    expect(window.location.search).not.toContain('part.wall');
  });

  it('admits the pinned part under the first question that governs its role', async () => {
    // The pin stops this question deciding that role, so this is where
    // it is owned up to and taken back. `texture` is `role: '*'` and
    // comes first, so it governs the wall before `side-locks` does.
    visit('?guide=wall&method=separate-wall&part.wall=chosen-md5');
    mockFetch((url) =>
      url.includes('/resolve')
        ? {
            ...RESOLVED_WITH_PARTS,
            parts: RESOLVED_WITH_PARTS.parts.map((p) =>
              p.role === 'wall' ? { ...p, pinned: true } : p
            ),
            refinements: RESOLVED_WITH_PARTS.refinements.map((r) =>
              r.key === 'texture'
                ? { ...r, selected: 'texture|dungeon_stone' }
                : r
            ),
          }
        : GUIDE_DOCUMENT
    );

    render(<GuidePage />);

    const note = await screen.findByText('Custom Selection');
    const section = note.closest('.guide-refinements') as HTMLElement;
    expect(section.textContent).toContain('Texture');
    expect(section.textContent).toContain('a dungeon stone wall');

    // `side-locks` also governs the wall but answered second, so it
    // must not carry a second admission.
    const later = screen
      .getByRole('heading', { name: 'Side locks' })
      .closest('.guide-refinements') as HTMLElement;
    expect(later.textContent).not.toContain('Custom Selection');

    // Not dimmed: `texture` spans roles, so it still decides the floor
    // and the bases even with the wall hand-picked.
    expect(
      within(section).getByText('texture|dungeon_stone').className
    ).not.toContain('text-gray-500');

    const undo = screen.getByRole('button', { name: /^undo/ });
    expect(undo.closest('.guide-refinements')).toBe(section);
    fireEvent.click(undo);
    expect(window.location.search).not.toContain('part.wall');
  });

  it('dims an answer a pin wholly displaces', async () => {
    // `floor-texture` is moved onto the wall here so it owns the pin;
    // `texture` is moved off it so the spanning question stands aside.
    visit('?guide=wall&method=separate-wall&part.wall=chosen-md5');
    mockFetch((url) =>
      url.includes('/resolve')
        ? {
            ...RESOLVED_WITH_PARTS,
            parts: RESOLVED_WITH_PARTS.parts.map((p) =>
              p.role === 'wall' ? { ...p, pinned: true } : p
            ),
            refinements: RESOLVED_WITH_PARTS.refinements.map((r) =>
              r.key === 'texture'
                ? { ...r, role: 'floor' }
                : r.key === 'floor-texture'
                  ? { ...r, role: 'wall', selected: 'texture|dungeon_stone' }
                  : r
            ),
          }
        : GUIDE_DOCUMENT
    );

    render(<GuidePage />);
    const heading = await screen.findByRole('heading', {
      name: 'Floor texture',
    });
    const section = heading.closest('.guide-refinements') as HTMLElement;
    expect(within(section).getByText('Custom Selection')).toBeInTheDocument();
    expect(within(section).getByText('Dungeon stone').className).toContain(
      'text-gray-500'
    );
  });

  it('dims a spanning answer once every role it reaches is pinned', async () => {
    // Dimmed only once it has nothing left to decide.
    visit(
      '?guide=wall&method=separate-wall&part.wall=a' +
        '&part.wall-base=b&part.floor-base=c'
    );
    mockFetch((url) =>
      url.includes('/resolve')
        ? {
            ...RESOLVED_WITH_PARTS,
            parts: RESOLVED_WITH_PARTS.parts.map((p) => ({
              ...p,
              pinned: true,
              blueprint: p.blueprint ?? RESOLVED_WITH_PARTS.parts[0].blueprint,
            })),
            refinements: RESOLVED_WITH_PARTS.refinements.map((r) =>
              r.key === 'texture'
                ? { ...r, selected: 'texture|dungeon_stone' }
                : r
            ),
          }
        : GUIDE_DOCUMENT
    );

    render(<GuidePage />);
    const heading = await screen.findByRole('heading', { name: 'Texture' });
    const section = heading.closest('.guide-refinements') as HTMLElement;
    expect(
      within(section).getByText('texture|dungeon_stone').className
    ).toContain('text-gray-500');
  });

  it('admits a pin under a live toggle that has not been answered', async () => {
    // The toggle arm of the wrapper. The other toggle test kills `on`,
    // which filters the question out instead of exercising it.
    visit('?guide=wall&method=separate-wall&part.wall=chosen-md5');
    mockFetch((url) =>
      url.includes('/resolve')
        ? {
            ...RESOLVED_WITH_PARTS,
            parts: RESOLVED_WITH_PARTS.parts.map((p) =>
              p.role === 'wall' ? { ...p, pinned: true } : p
            ),
            refinements: RESOLVED_WITH_PARTS.refinements.map((r) =>
              r.key === 'texture' ? { ...r, role: 'floor' } : r
            ),
          }
        : GUIDE_DOCUMENT
    );

    render(<GuidePage />);
    const note = await screen.findByText('Custom Selection');
    const section = note.closest('.guide-refinements') as HTMLElement;
    expect(section.textContent).toContain('Side locks');
    expect(screen.getAllByRole('button', { name: /^undo/ })).toHaveLength(1);
  });

  it('reads a dead answer from the refinement when availability has not arrived', async () => {
    // On first paint the availability response is still in flight, so
    // the refinement's own list is the only word on what is dead.
    visit('?guide=wall&method=separate-wall&part.wall=chosen-md5');
    mockFetch((url) =>
      url.includes('/resolve')
        ? {
            ...RESOLVED_WITH_PARTS,
            parts: RESOLVED_WITH_PARTS.parts.map((p) =>
              p.role === 'wall' ? { ...p, pinned: true } : p
            ),
            refinements: RESOLVED_WITH_PARTS.refinements.map((r) =>
              r.key === 'texture'
                ? { ...r, role: 'floor' }
                : r.key === 'side-locks'
                  ? { ...r, unavailable: ['on'] }
                  : r
            ),
          }
        : GUIDE_DOCUMENT
    );

    render(<GuidePage />);
    await screen.findByText('You picked this part');
    // The card's, not the question's: a toggle whose only answer is
    // dead is not asked, so it cannot admit anything.
    expect(screen.queryByText('Custom Selection')).toBeNull();
    const undo = await screen.findByRole('button', { name: 'undo Wall' });
    fireEvent.click(undo);
    expect(window.location.search).not.toContain('part.wall');
  });

  it('keeps an answered toggle asked once its own answer goes dead', async () => {
    // Answered is answered. Dropping it from the questions would take
    // the admission with it and silence the explanation for the pin.
    visit('?guide=wall&method=separate-wall&part.wall=chosen-md5');
    mockFetch((url) =>
      url.includes('/resolve')
        ? {
            ...RESOLVED_WITH_PARTS,
            parts: RESOLVED_WITH_PARTS.parts.map((p) =>
              p.role === 'wall' ? { ...p, pinned: true } : p
            ),
            refinements: RESOLVED_WITH_PARTS.refinements.map((r) =>
              r.key === 'texture'
                ? { ...r, role: 'floor' }
                : r.key === 'side-locks'
                  ? { ...r, selected: 'on', unavailable: ['on'] }
                  : r
            ),
          }
        : GUIDE_DOCUMENT
    );

    render(<GuidePage />);
    const note = await screen.findByText('Custom Selection');
    expect(note.closest('.guide-refinements')!.textContent).toContain(
      'Side locks'
    );
  });

  it('does not claim a pin for a question its except_roles rules out', async () => {
    // `reaches` honours except_roles, so the spanning question stands
    // aside and the next one that reaches the role owns the pin.
    visit('?guide=wall&method=separate-wall&part.wall=chosen-md5');
    mockFetch((url) =>
      url.includes('/resolve')
        ? {
            ...RESOLVED_WITH_PARTS,
            parts: RESOLVED_WITH_PARTS.parts.map((p) =>
              p.role === 'wall' ? { ...p, pinned: true } : p
            ),
            refinements: RESOLVED_WITH_PARTS.refinements.map((r) =>
              r.key === 'texture' ? { ...r, except_roles: ['wall'] } : r
            ),
          }
        : GUIDE_DOCUMENT
    );

    render(<GuidePage />);
    const note = await screen.findByText('Custom Selection');
    expect(note.closest('.guide-refinements')!.textContent).toContain(
      'Side locks'
    );
  });

  it('does not dim a question that carries no admission of its own', async () => {
    // `side-locks` reaches only the pinned wall, so it decides nothing
    // — but `texture` owns the pin, so dimming it would grey an answer
    // with no explanation beside it.
    visit('?guide=wall&method=separate-wall&part.wall=chosen-md5');
    mockFetch((url) =>
      url.includes('/resolve')
        ? {
            ...RESOLVED_WITH_PARTS,
            parts: RESOLVED_WITH_PARTS.parts.map((p) =>
              p.role === 'wall' ? { ...p, pinned: true } : p
            ),
            refinements: RESOLVED_WITH_PARTS.refinements.map((r) =>
              r.key === 'side-locks' ? { ...r, selected: 'on' } : r
            ),
          }
        : GUIDE_DOCUMENT
    );

    render(<GuidePage />);
    const heading = await screen.findByRole('heading', { name: 'Side locks' });
    const section = heading.closest('.guide-refinements') as HTMLElement;
    expect(section.textContent).not.toContain('Custom Selection');
    expect(within(section).getByText('Yes').className).not.toContain(
      'text-gray-500'
    );
  });

  it('drops a pin the URL has already released', async () => {
    // The resolution still reports it while the next one is in flight.
    // Reading it from there would grey the answer just given and offer
    // to undo a pin that is gone.
    visit('?guide=wall&method=separate-wall');
    mockFetch((url) =>
      url.includes('/resolve')
        ? {
            ...RESOLVED_WITH_PARTS,
            parts: RESOLVED_WITH_PARTS.parts.map((p) =>
              p.role === 'wall' ? { ...p, pinned: true } : p
            ),
          }
        : GUIDE_DOCUMENT
    );

    render(<GuidePage />);
    await screen.findByText('a dungeon stone wall');
    expect(screen.queryByText('Custom Selection')).toBeNull();
    expect(screen.queryByRole('button', { name: /^undo/ })).toBeNull();
  });

  it('leaves an unpinned answer undimmed', async () => {
    visit('?guide=wall&method=separate-wall');
    mockFetch((url) =>
      url.includes('/resolve')
        ? {
            ...RESOLVED_WITH_PARTS,
            refinements: RESOLVED_WITH_PARTS.refinements.map((r) =>
              r.key === 'texture'
                ? { ...r, selected: 'texture|dungeon_stone' }
                : r
            ),
          }
        : GUIDE_DOCUMENT
    );

    render(<GuidePage />);
    const heading = await screen.findByRole('heading', { name: 'Texture' });
    const section = heading.closest('.guide-refinements') as HTMLElement;
    expect(
      within(section).getByText('texture|dungeon_stone').className
    ).not.toContain('text-gray-500');
    expect(screen.queryByText('Custom Selection')).toBeNull();
  });

  it('keeps the card undo when the only question reaching the pin is not asked', async () => {
    // A toggle whose "yes" is dead is dropped before any admission is
    // worked out. The card has to use that same test, or it withholds
    // its undo for a question that was never put to anyone.
    visit('?guide=wall&method=separate-wall&part.wall=chosen-md5');
    mockFetch((url) =>
      url.includes('/availability')
        ? { unavailable: { 'side-locks': ['on'] }, because: {}, options: {} }
        : url.includes('/resolve')
          ? {
              ...RESOLVED_WITH_PARTS,
              parts: RESOLVED_WITH_PARTS.parts.map((p) =>
                p.role === 'wall' ? { ...p, pinned: true } : p
              ),
              // `side-locks` is then the only question reaching the wall.
              refinements: RESOLVED_WITH_PARTS.refinements.map((r) =>
                r.key === 'texture' ? { ...r, role: 'floor' } : r
              ),
            }
          : GUIDE_DOCUMENT
    );

    render(<GuidePage />);
    await screen.findByText('You picked this part');

    const undo = await screen.findByRole('button', { name: /^undo/ });
    fireEvent.click(undo);
    expect(window.location.search).not.toContain('part.wall');
  });

  it('shows a yes/no question as an answered box that one click flips', async () => {
    // Unanswered means no, which is an answer. Drawing it as an empty
    // checkbox made it the only question on the page that is not a box,
    // and changing it took two clicks through two different controls.
    visit('?guide=wall&method=separate-wall');
    mockFetch((url) =>
      url.includes('/resolve') ? RESOLVED_WITH_PARTS : GUIDE_DOCUMENT
    );

    render(<GuidePage />);
    const toggle = await screen.findByRole('button', { name: /Side locks/ });
    expect(toggle.textContent).toContain('No');
    expect(toggle).toHaveAttribute('aria-pressed', 'false');

    fireEvent.click(toggle);
    expect(window.location.search).toContain('side-locks=on');

    const pressed = await screen.findByRole('button', { name: /Side locks/ });
    expect(pressed.textContent).toContain('Yes');
    expect(pressed).toHaveAttribute('aria-pressed', 'true');

    fireEvent.click(pressed);
    expect(window.location.search).toContain('side-locks=off');
  });

  it('re-picking the answer a pin displaced releases the pin and keeps it', async () => {
    // Clicking the chosen answer normally clears it, which is how you
    // get back to no preference. With a pin in play that reads as
    // "undo my pick", and clearing the answer leaves the question open
    // with nothing to fold to.
    visit(
      '?guide=wall&method=separate-wall' +
        '&texture=texture%7Cdungeon_stone&part.wall=chosen-md5'
    );
    mockFetch((url) =>
      url.includes('/resolve')
        ? {
            ...RESOLVED_WITH_PARTS,
            parts: RESOLVED_WITH_PARTS.parts.map((p) =>
              p.role === 'wall' ? { ...p, pinned: true } : p
            ),
            refinements: RESOLVED_WITH_PARTS.refinements.map((r) =>
              r.key === 'texture'
                ? {
                    ...r,
                    selected: 'texture|dungeon_stone',
                    choices: [
                      { tag: 'texture|dungeon_stone', title: 'Dungeon stone' },
                      { tag: 'texture|cave', title: 'Cave' },
                    ],
                  }
                : r
            ),
          }
        : GUIDE_DOCUMENT
    );

    render(<GuidePage />);

    // Reopen the settled question, then re-pick the answer it shows.
    const heading = await screen.findByRole('heading', { name: 'Texture' });
    const section = heading.closest('.guide-refinements') as HTMLElement;
    fireEvent.click(within(section).getByText('Dungeon stone'));
    fireEvent.click(
      within(section).getByRole('button', { name: /Dungeon stone/ })
    );

    const after = window.location.search;
    expect(after).not.toContain('part.wall');
    expect(after).toContain('texture=texture%7Cdungeon_stone');
  });

  it('keeps the card undo when no question on screen governs the pin', async () => {
    // The resolution withholds refinements until every step is
    // answered, so on the first screen every part is pinnable and no
    // question is there to carry the admission.
    visit('?guide=wall&part.wall=chosen-md5');
    mockFetch((url) =>
      url.includes('/resolve')
        ? {
            ...RESOLVED_WITH_PARTS,
            steps: [{ ...RESOLVED_WITH_PARTS.steps[0], selected: null }],
            refinements: [],
            parts: RESOLVED_WITH_PARTS.parts.map((p) =>
              p.role === 'wall' ? { ...p, pinned: true } : p
            ),
          }
        : GUIDE_DOCUMENT
    );

    render(<GuidePage />);
    await screen.findByText('You picked this part');

    const undo = screen.getByRole('button', { name: /^undo/ });
    fireEvent.click(undo);
    expect(window.location.search).not.toContain('part.wall');
  });

  it('admits every pinned part one question governs, not just the first', async () => {
    // `texture` is `role: '*'`, so it governs the wall and the base
    // alike. Admitting only one of them leaves the other pin silent and
    // un-undoable — the same dead end as a role no question governs.
    visit(
      '?guide=wall&method=separate-wall' +
        '&part.wall=chosen-md5&part.wall-base=other-md5'
    );
    mockFetch((url) =>
      url.includes('/resolve')
        ? {
            ...RESOLVED_WITH_PARTS,
            parts: RESOLVED_WITH_PARTS.parts.map((p) =>
              p.role === 'wall' || p.role === 'wall-base'
                ? { ...p, pinned: true }
                : p
            ),
          }
        : GUIDE_DOCUMENT
    );

    render(<GuidePage />);
    await screen.findAllByText('Custom Selection');

    const panels = screen
      .getAllByText('Custom Selection')
      .map((label) => label.parentElement as HTMLElement);
    expect(panels).toHaveLength(2);

    // Each panel names the role it fills and the part filling it, so
    // two admissions under one question are readable on their own.
    expect(panels[0].textContent).toContain('Wall');
    expect(panels[0].textContent).toContain('a dungeon stone wall');
    expect(panels[1].textContent).toContain('Base for the wall');
    expect(panels[1].textContent).toContain('a dungeon stone base');

    // Named, not merely distinct: a label of `undo 4` would be unique
    // and useless.
    expect(
      screen.getByRole('button', { name: 'undo Wall' })
    ).toBeInTheDocument();
    expect(
      screen.getByRole('button', { name: 'undo Base for the wall' })
    ).toBeInTheDocument();
    expect(screen.getAllByRole('button', { name: /^undo/ })).toHaveLength(2);

    // Each undo clears its own pin and leaves the other alone. By name,
    // or the pairing is only ever checked in document order.
    fireEvent.click(
      screen.getByRole('button', { name: 'undo Base for the wall' })
    );
    const after = window.location.search;
    expect(after).not.toContain('part.wall-base=');
    expect(after).toContain('part.wall=');
  });

  it('keeps a pinned base undoable though no question names its role', async () => {
    // A base role is reached only by a spanning question, and a pinned
    // base still has to be undoable.
    visit('?guide=wall&method=separate-wall&part.wall-base=chosen-md5');
    mockFetch((url) =>
      url.includes('/resolve')
        ? {
            ...RESOLVED_WITH_PARTS,
            parts: RESOLVED_WITH_PARTS.parts.map((p) =>
              p.role === 'wall-base' ? { ...p, pinned: true } : p
            ),
          }
        : GUIDE_DOCUMENT
    );

    render(<GuidePage />);
    await screen.findByText('Custom Selection');

    const undo = screen.getByRole('button', { name: /^undo/ });
    fireEvent.click(undo);
    expect(window.location.search).not.toContain('part.wall-base');
  });

  it('admits a pinned part once, however many questions share its role', async () => {
    // Two questions can govern one role; one pinned piece is one
    // admission.
    visit('?guide=wall&method=separate-wall&part.wall=chosen-md5');
    mockFetch((url) =>
      url.includes('/resolve')
        ? {
            ...RESOLVED_WITH_PARTS,
            parts: RESOLVED_WITH_PARTS.parts.map((p) =>
              p.role === 'wall' ? { ...p, pinned: true } : p
            ),
            refinements: [
              ...RESOLVED_WITH_PARTS.refinements,
              {
                ...RESOLVED_WITH_PARTS.refinements[2],
                key: 'wall-clips',
                prompt: 'Wall clips',
              },
            ],
          }
        : GUIDE_DOCUMENT
    );

    render(<GuidePage />);
    await screen.findByText('Custom Selection');

    expect(screen.getAllByText('Custom Selection')).toHaveLength(1);
    expect(screen.getAllByRole('button', { name: /^undo/ })).toHaveLength(1);
  });

  it('lets a pinned part go when you answer the question that decides it', async () => {
    // A pinned part outranks the questions, so without this, going
    // back to the texture after hand-picking a wall changes nothing
    // at all and the button looks dead. Answering is the plainest
    // possible way of saying you want the guide to decide it again.
    visit('?guide=wall&method=separate-wall&part.wall=chosen-md5');
    mockFetch((url) =>
      url.includes('/resolve')
        ? {
            ...RESOLVED_WITH_PARTS,
            parts: RESOLVED_WITH_PARTS.parts.map((p) =>
              p.role === 'wall' ? { ...p, pinned: true } : p
            ),
            refinements: RESOLVED_WITH_PARTS.refinements.map((r) =>
              r.key === 'texture'
                ? {
                    ...r,
                    choices: [
                      { tag: 'texture|dungeon_stone', title: 'Dungeon stone' },
                      { tag: 'texture|cave', title: 'Cave' },
                    ],
                  }
                : r
            ),
          }
        : GUIDE_DOCUMENT
    );

    render(<GuidePage />);
    const texture = await screen.findByRole('group', { name: 'Texture' });
    fireEvent.click(within(texture).getByRole('button', { name: 'Dungeon stone' }));

    const search = decodeURIComponent(window.location.search);
    expect(search).toContain('texture=texture|dungeon_stone');
    expect(search).not.toContain('part.wall');
  });

  it('keeps a pinned part when the question does not reach it', async () => {
    // The floor texture has no business dropping a wall somebody
    // chose by hand.
    visit('?guide=wall&method=separate-wall&part.wall=chosen-md5');
    mockFetch((url) =>
      url.includes('/resolve')
        ? {
            ...RESOLVED_WITH_PARTS,
            parts: RESOLVED_WITH_PARTS.parts.map((p) =>
              p.role === 'wall' ? { ...p, pinned: true } : p
            ),
            refinements: RESOLVED_WITH_PARTS.refinements.map((r) =>
              r.key === 'texture' ? { ...r, selected: 'texture|cave' } : r
            ),
          }
        : GUIDE_DOCUMENT
    );

    render(<GuidePage />);
    const floor = await screen.findByRole('group', { name: 'Floor texture' });
    fireEvent.click(within(floor).getByRole('button', { name: 'Dungeon stone' }));

    const search = decodeURIComponent(window.location.search);
    expect(search).toContain('floor-texture=texture|dungeon_stone');
    expect(search).toContain('part.wall=chosen-md5');
  });

  it('shows a toggle its recommendation, under its own names', async () => {
    const named = (selected: string | null) => ({
      ...RESOLVED_WITH_PARTS,
      refinements: RESOLVED_WITH_PARTS.refinements.map((r) =>
        r.key === 'side-locks'
          ? {
              ...r,
              on_title: 'Clips (wall locks)',
              off_title: 'Magnets',
              recommended: 'on',
              selected,
            }
          : r
      ),
    });
    visit('?guide=wall&method=separate-wall');
    mockFetch((url) =>
      url.includes('/resolve')
        ? named(url.includes('side-locks=off') ? 'off' : null)
        : GUIDE_DOCUMENT
    );

    render(<GuidePage />);
    const toggle = await screen.findByRole('button', { name: /Side locks/ });
    expect(toggle.textContent).toContain('Clips (wall locks)');
    expect(toggle.textContent).toContain('Recommended');
    expect(toggle).toHaveAttribute('aria-pressed', 'true');

    fireEvent.click(toggle);
    expect(window.location.search).toContain('side-locks=off');
    await waitFor(() =>
      expect(
        screen.getByRole('button', { name: /Side locks/ }).textContent
      ).toBe('Magnets')
    );
  });

  it('reads a toggle answer as words, not as machinery', async () => {
    visit('?guide=wall&method=separate-wall&side-locks=on');
    mockFetch((url) =>
      url.includes('/resolve')
        ? {
            ...RESOLVED_WITH_PARTS,
            refinements: RESOLVED_WITH_PARTS.refinements.map((r) =>
              r.key === 'side-locks' ? { ...r, selected: 'on' } : r
            ),
          }
        : GUIDE_DOCUMENT
    );

    render(<GuidePage />);
    await screen.findByText('a dungeon stone wall');

    expect(screen.getByText('Yes')).toBeInTheDocument();
    expect(screen.queryByText('on')).toBeNull();
  });

  it('marks the assumed answer differently from a chosen one', async () => {
    // The dashed outline says "this is what the parts are built from,
    // but nobody has said so" — `answerBorder`'s middle arm, which
    // was removable green.
    visit('?guide=wall&method=separate-wall');
    mockFetch((url) =>
      url.includes('/resolve')
        ? {
            ...RESOLVED_WITH_PARTS,
            refinements: RESOLVED_WITH_PARTS.refinements.map((r) =>
              r.key === 'texture'
                ? {
                    ...r,
                    recommended: 'texture|dungeon_stone',
                    choices: [
                      { tag: 'texture|dungeon_stone', title: 'Dungeon stone' },
                      { tag: 'texture|cave', title: 'Cave' },
                    ],
                  }
                : r
            ),
          }
        : GUIDE_DOCUMENT
    );

    render(<GuidePage />);
    // Scoped to the wall texture: the floor texture offers a Dungeon
    // stone of its own, and only this one has a recommendation.
    const texture = await screen.findByRole('group', { name: 'Texture' });
    const assumed = within(texture).getByRole('button', {
      name: /Dungeon stone/,
    });

    expect(assumed.className).toContain('border-dashed');
    expect(
      within(texture).getByRole('button', { name: 'Cave' }).className
    ).not.toContain('border-dashed');
  });

  it('never explains away the answer you actually gave', async () => {
    // An answer can be in the dead set and still be the selection —
    // availability describes what the catalog has, not what the URL
    // says. The chosen answer is always drawn, so listing it under
    // "no Wall" as well would have the page contradict itself about
    // the one thing the person definitely chose.
    visit('?guide=wall&method=separate-wall&texture=texture|cave');
    global.fetch = jest.fn((url: string) => {
      const body = url.includes('/availability')
        ? {
            unavailable: { texture: ['texture|cave'] },
            because: { texture: { 'texture|cave': { part: 'Wall' } } },
            options: {},
          }
        : url.includes('/resolve')
          ? {
              ...RESOLVED_WITH_PARTS,
              refinements: RESOLVED_WITH_PARTS.refinements.map((r) =>
                r.key === 'texture'
                  ? {
                      ...r,
                      selected: 'texture|cave',
                      choices: [
                        { tag: 'texture|dungeon_stone', title: 'Dungeon stone' },
                        { tag: 'texture|cave', title: 'Cave' },
                      ],
                    }
                  : r
              ),
            }
          : GUIDE_DOCUMENT;
      return Promise.resolve({
        ok: true,
        status: 200,
        json: () => Promise.resolve(body),
      });
    }) as unknown as typeof fetch;

    render(<GuidePage />);
    await screen.findByText('a dungeon stone wall');
    // Reopen the settled texture question, which is where the list
    // and its "missing" note are drawn together. By the collapsed
    // control, not by its label — the floor texture offers a Cave too.
    const folded = screen
      .getAllByRole('button', { name: /Cave/ })
      .find((b) => b.getAttribute('aria-expanded') === 'false')!;
    fireEvent.click(folded);

    await waitFor(() => expect(screen.queryByText(/Cave — no Wall/)).toBeNull());
  });

  it('is closed until a part is clicked', async () => {
    visit('?guide=wall&method=separate-wall');
    mockFetch((url) =>
      url.includes('/resolve') ? RESOLVED_WITH_PARTS : GUIDE_DOCUMENT
    );

    render(<GuidePage />);
    await screen.findByText('a dungeon stone wall');

    expect(screen.queryByTestId('part-modal')).not.toBeInTheDocument();
  });
});

describe('an optional fitting', () => {
  const shutters = (leftOut: boolean, found = true): ResolvedGuide => ({
    ...RESOLVED_WITH_PARTS,
    parts: [
      ...RESOLVED_WITH_PARTS.parts,
      {
        role: 'wall.shutters',
        title: 'shutters',
        under: 'wall',
        query: { require: ['interface|window_shutter'] },
        relaxable: [],
        pinned: false,
        optional: true,
        left_out: leftOut,
        blueprint:
          !found || leftOut
            ? null
          : {
              id: 'bp-s',
              blueprint_name: 'wooden shutters',
              file_md5: 'sss',
              storage_address: null,
              tags: ['interface|window_shutter'],
            },
      },
    ],
  });

  it('recommends the fitting and offers None', async () => {
    visit('?guide=wall&method=separate-wall');
    mockFetch((url) =>
      url.includes('/resolve') ? shutters(false) : GUIDE_DOCUMENT
    );

    render(<GuidePage />);
    await screen.findByText('wooden shutters');

    expect(screen.getByRole('button', { name: 'Include' })).toHaveAttribute(
      'aria-pressed',
      'true'
    );
    fireEvent.click(screen.getByRole('button', { name: 'None' }));

    await waitFor(() =>
      expect(window.location.search).toContain('part.wall.shutters=none')
    );
  });

  it('offers no choice when no fitting exists', async () => {
    visit('?guide=wall&method=separate-wall');
    mockFetch((url) =>
      url.includes('/resolve') ? shutters(false, false) : GUIDE_DOCUMENT
    );

    render(<GuidePage />);
    await screen.findByText('a dungeon stone wall');

    expect(
      screen.getAllByText('Nothing in the catalog matches this combination yet.')
    ).toHaveLength(2);
    expect(
      screen.queryByRole('button', { name: 'None' })
    ).not.toBeInTheDocument();
  });

  it('puts a left-out fitting back', async () => {
    visit('?guide=wall&method=separate-wall&part.wall.shutters=none');
    mockFetch((url) =>
      url.includes('/resolve') ? shutters(true) : GUIDE_DOCUMENT
    );

    render(<GuidePage />);
    const none = await screen.findByRole('button', { name: 'None' });

    expect(none).toHaveAttribute('aria-pressed', 'true');
    // Only the fixture's other empty part says it; a left-out one shows nothing.
    expect(
      screen.getAllByText('Nothing in the catalog matches this combination yet.')
    ).toHaveLength(1);
    fireEvent.click(screen.getByRole('button', { name: 'Include' }));

    await waitFor(() =>
      expect(window.location.search).not.toContain('part.wall.shutters')
    );
  });
});
