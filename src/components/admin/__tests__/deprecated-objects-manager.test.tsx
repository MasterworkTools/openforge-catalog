import { fetchAllDeprecatedBlueprints } from '../deprecated-objects-manager';

const rows = (start: number, count: number) =>
  Array.from({ length: count }, (_, i) => ({ id: `bp-${start + i}` }));

describe('fetchAllDeprecatedBlueprints', () => {
  afterEach(() => jest.restoreAllMocks());

  it('requests pages until one comes back short', async () => {
    const pages = [rows(0, 250), rows(250, 250), rows(500, 3)];
    const fetchMock = jest.fn().mockImplementation(() =>
      Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(pages.shift()) })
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

  it('stops at the 404 that follows an exactly full last page', async () => {
    const responses = [
      { ok: true, status: 200, json: () => Promise.resolve(rows(0, 250)) },
      { ok: false, status: 404, json: () => Promise.resolve([]) },
    ];
    global.fetch = jest
      .fn()
      .mockImplementation(() => Promise.resolve(responses.shift())) as unknown as typeof fetch;

    const all = await fetchAllDeprecatedBlueprints();

    expect(all).toHaveLength(250);
  });

  it('stops when the server ignores the page size', async () => {
    const fetchMock = jest.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: () => Promise.resolve(rows(0, 600)),
    });
    global.fetch = fetchMock as unknown as typeof fetch;

    await fetchAllDeprecatedBlueprints();

    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it('throws when a page fails', async () => {
    global.fetch = jest
      .fn()
      .mockResolvedValue({ ok: false, status: 500 }) as unknown as typeof fetch;
    await expect(fetchAllDeprecatedBlueprints()).rejects.toThrow();
  });
});
