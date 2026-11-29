import { build } from 'esbuild';
import { cp, mkdir, readFile, writeFile } from 'node:fs/promises';
import { createHash } from 'node:crypto';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const web = dirname(fileURLToPath(import.meta.url));
const dist = resolve(web, 'dist');

async function copy(from, to) {
  const destination = resolve(dist, to);
  await mkdir(dirname(destination), { recursive: true });
  await cp(resolve(web, from), destination);
}

await Promise.all([
  ...['index.html', 'style.css', 'app.js', 'bridge.py'].map(name => copy('src/' + name, name)),
  ...['__init__.py', 'model.py', 'codec.py', 'grammar.lark', 'rdf.py',
    'yarspg.py', 'yarspg.lark', 'storage.py'].map(name => copy('../cli/src/lnpg/' + name, 'lnpg/' + name)),
  copy('../cli/src/lnpg/schema.sql', 'schema.sql'),
  ...['tenures.ttl', 'tenures.yarspg', 'turtle.sql', 'yarspg.sql', 'expected.csv']
    .map(name => copy('../cli/benchmarks/wikidata/' + name, 'wikidata/' + name)),
  copy('../LICENSE', 'LICENSE'),
  copy('node_modules/apache-arrow/LICENSE.txt', 'licenses/apache-arrow-LICENSE.txt'),
  copy('node_modules/apache-arrow/NOTICE.txt', 'licenses/apache-arrow-NOTICE.txt'),
  ...['pyodide.mjs', 'pyodide.asm.mjs', 'pyodide.asm.wasm', 'python_stdlib.zip', 'pyodide-lock.json']
    .map(name => copy('node_modules/pyodide/' + name, 'vendor/pyodide/' + name)),
  ...['web.js', 'web_bg.wasm']
    .map(name => copy('node_modules/oxigraph/' + name, 'vendor/oxigraph/' + name)),
  ...['duckdb-mvp.wasm', 'duckdb-browser-mvp.worker.js', 'duckdb-eh.wasm', 'duckdb-browser-eh.worker.js']
    .map(name => copy('node_modules/@duckdb/duckdb-wasm/dist/' + name, 'vendor/duckdb/' + name)),
]);

async function download(path, url, sha256) {
  const destination = resolve(dist, path);
  const existing = await readFile(destination).catch(error => {
    if (error.code === 'ENOENT') return null;
    throw error;
  });
  const matches = bytes => bytes && createHash('sha256').update(bytes).digest('hex') === sha256;
  if (matches(existing)) return;

  const response = await fetch(url);
  if (!response.ok) throw new Error('Could not download ' + path + ': HTTP ' + response.status);
  const bytes = Buffer.from(await response.arrayBuffer());
  if (!matches(bytes)) throw new Error('Checksum mismatch for ' + path);
  await mkdir(dirname(destination), { recursive: true });
  await writeFile(destination, bytes);
}

await Promise.all([
  download(
    'vendor/lark-1.3.1-py3-none-any.whl',
    'https://files.pythonhosted.org/packages/82/3d/14ce75ef66813643812f3093ab17e46d3a206942ce7376d31ec2d36229e7/lark-1.3.1-py3-none-any.whl',
    'c629b661023a014c37da873b4ff58a817398d12635d3bbb2c5a03be7fe5d1e12',
  ),
  ...[
    ['cpython', 'python/cpython/v3.14.2/LICENSE',
      'b0e25a78cffb43f4d92de8b61ccfa1f1f98ecbc22330b54b5251e7b6ba010231'],
    ['duckdb', 'duckdb/duckdb/v1.5.4/LICENSE',
      '7e17fd31249fa875cb3b1c5e05c6c3e99b75509f6a2804ca176c217834de1dcb'],
    ['oxigraph', 'oxigraph/oxigraph/v0.5.13/LICENSE-MIT',
      '1f4f6736adc52ebfda18bb84947e0ef492bd86a408c0e83872efb75ed5e02838'],
    ['pyodide', 'pyodide/pyodide/314.0.8/LICENSE',
      '1f256ecad192880510e84ad60474eab7589218784b9a50bc7ceee34c2b91f1d5'],
  ].map(([name, path, checksum]) => download(
    'licenses/' + name + '-LICENSE.txt', 'https://raw.githubusercontent.com/' + path, checksum,
  )),
  ...Object.entries({
    mvp: '15a89d3fd0fa3449c0d8981e6cb1ca6be8df4bcaf0dfdd6660c17bcc3bdf0af8',
    eh: '993b19f7929cc305b2529c548f2842e8e7a5b112d1c88f31c84798b51901ca16',
  }).map(([platform, checksum]) => {
    // This DuckDB release must match the engine embedded in the npm package.
    const path = 'v1.5.4/wasm_' + platform + '/json.duckdb_extension.wasm';
    return download('vendor/extensions/' + path, 'https://extensions.duckdb.org/' + path, checksum);
  }),
]);

await build({
  absWorkingDir: web,
  entryPoints: ['src/worker.js'],
  outfile: 'dist/worker.js',
  bundle: true,
  format: 'esm',
  minify: true,
  legalComments: 'linked',
  external: ['./vendor/*'],
});
