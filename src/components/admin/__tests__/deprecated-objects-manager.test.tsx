import { fetchAllDeprecatedBlueprints } from '../deprecated-objects-manager';

const rows = (start: number, count: number) =>
  Array.from({ length: count }, (_, i) => ({ id: `bp-${start + i}` }));

describe('fetchAllDeprecatedBlueprints', () => {
  afterEach(() => jest.restoreAllMocks());

  it('requests pages until one comes back short', async () => {
    const pages = [rows(0, 250), rows(250, 250), rows(500, 3)];
    const fetchMock = jest.fn().mockImplementation(() =>
      Promise.resolve({ ok: true, json: () => Promise.resolve(pages.shift()) })
    );
    global.fetch = fetchMock as unknown as typeof fetch;

    const all = await fetchAllDeprecatedBlueprints();

    expect(all.map((b) => b.id)).toEqual(rows(0, 503).map((b) => b.id));
    expect(fetchMock.mock.calls.map((c) => c[0])).toEqual([
      '/api/blueprints/deprecated?limit=250&offset=0',
      '/api/blueprints/deprecated?limit=250&offset=250',
      '/api/blueprints/deprecated?limit=250&offset=500',
    ]);
  });

  it('throws when a page fails', async () => {
    global.fetch = jest
      .fn()
      .mockResolvedValue({ ok: false }) as unknown as typeof fetch;
    await expect(fetchAllDeprecatedBlueprints()).rejects.toThrow();
  });
});
