import { readFile } from 'node:fs/promises';
import { expect, test } from '@playwright/test';

test('both formats recover the four Wikidata reference rows in the browser', async ({ page, baseURL }) => {
  const externalRequests = [];
  page.on('request', request => {
    if (new URL(request.url()).origin !== baseURL) externalRequests.push(request.url());
  });
  await page.goto('/');
  for (const [label, extension] of [['Turtle 1.2', 'ttl'], ['YARS-PG Core', 'yarspg']]) {
    await page.getByRole('radio', { name: label }).check();
    await page.getByRole('button', { name: 'Run round trip' }).click();
    await expect(page.getByRole('status')).toHaveText(
      'Graph recovered. All 4 reference rows match before export and after reimport.',
      { timeout: 90_000 },
    );

    const cells = page.locator('#rows tbody tr');
    await expect(cells).toHaveCount(4);
    const imported = await cells.allTextContents();
    await page.getByRole('button', { name: 'After reimport' }).click();
    expect(await cells.allTextContents()).toEqual(imported);
    await page.getByRole('button', { name: 'Reference rows' }).click();
    expect(await cells.allTextContents()).toEqual(imported);
    expect(imported.join(' ')).toContain('1885-03-04');
    expect(imported.join(' ')).toContain('1897-03-04');

    const download = page.waitForEvent('download');
    await page.getByRole('link', { name: 'Download exported graph' }).click();
    expect((await download).suggestedFilename()).toBe('wikidata-tenures.' + extension);
  }
  expect(externalRequests).toEqual([]);
});

test('Turtle retains nested unasserted terms, reifiers, and literal spelling', async ({ page }) => {
  await page.goto('/');
  const fixture = await readFile(new URL('../../cli/examples/rdf12.ttl', import.meta.url), 'utf8');
  const assertion = ':alice :knows :bob .';
  const text = fixture + '\n:r1 :note "test"@en--rtl .\n';
  const [unasserted, asserted] = await page.evaluate(async ([text, assertion]) => {
    const worker = new Worker('./worker.js', { type: 'module' });
    const run = input => new Promise((resolve, reject) => {
      worker.onmessage = ({ data }) => data.error ? reject(new Error(data.error)) : resolve(data.result);
      worker.onerror = event => reject(new Error(event.message || 'The processing worker failed.'));
      worker.postMessage({ format: 'ttl', text: input });
    });

    try {
      return [await run(text), await run(text + assertion)];
    } finally {
      worker.terminate();
    }
  }, [text, assertion]);

  expect(unasserted.graphMatches).toBe(true);
  expect(asserted.graphMatches).toBe(true);
  expect(unasserted.output.match(/rdf-syntax-ns#reifies/g)).toHaveLength(3);
  expect(unasserted.output).toContain('<<( <https://example.org/r1>');
  expect(unasserted.output).toContain('"01"^^<http://www.w3.org/2001/XMLSchema#integer>');
  expect(unasserted.output).toContain('"test"@en--rtl');
  const triple = '<https://example.org/alice> <https://example.org/knows> <https://example.org/bob> .';
  expect(unasserted.output.split('\n')).not.toContain(triple);
  expect(asserted.output.split('\n')).toContain(triple);
});
