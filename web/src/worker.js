import * as duckdb from '@duckdb/duckdb-wasm';
import { loadPyodide } from './vendor/pyodide/pyodide.mjs';
import { initTurtle, parseTurtle, serializeTurtle } from './turtle.js';

const url = path => new URL(path, import.meta.url).href;
const sources = [
  'bridge.py', 'lnpg/__init__.py', 'lnpg/model.py', 'lnpg/codec.py',
  'lnpg/grammar.lark', 'lnpg/rdf.py', 'lnpg/yarspg.py', 'lnpg/yarspg.lark',
  'lnpg/storage.py', 'vendor/lark-1.3.1-py3-none-any.whl',
];
const examples = {
  ttl: ['tenures.ttl', 'turtle.sql'],
  yarspg: ['tenures.yarspg', 'yarspg.sql'],
};

async function download(path) {
  const response = await fetch(url(path));
  if (!response.ok) throw new Error('Could not load ' + path + ' (HTTP ' + response.status + ')');
  return response;
}
const readText = async path => (await download(path)).text();

async function openPython() {
  const py = await loadPyodide({ indexURL: url('./vendor/pyodide/') });
  py.FS.mkdir('/lnpg-web');
  py.FS.mkdir('/lnpg-web/lnpg');
  py.FS.mkdir('/lnpg-web/vendor');
  await Promise.all(sources.map(async path => {
    const data = await (await download(path)).arrayBuffer();
    py.FS.writeFile('/lnpg-web/' + path, new Uint8Array(data));
  }));
  py.runPython(`
import sys
sys.path.insert(0, '/lnpg-web')
sys.path.insert(0, '/lnpg-web/vendor/lark-1.3.1-py3-none-any.whl')
`);
  return py.pyimport('bridge');
}

async function openDuckDB() {
  const bundle = await duckdb.selectBundle({
    mvp: {
      mainModule: url('./vendor/duckdb/duckdb-mvp.wasm'),
      mainWorker: url('./vendor/duckdb/duckdb-browser-mvp.worker.js'),
    },
    eh: {
      mainModule: url('./vendor/duckdb/duckdb-eh.wasm'),
      mainWorker: url('./vendor/duckdb/duckdb-browser-eh.worker.js'),
    },
  });
  const worker = new Worker(bundle.mainWorker);
  try {
    const db = new duckdb.AsyncDuckDB(new duckdb.VoidLogger(), worker);
    await db.instantiate(bundle.mainModule);
    return db;
  } catch (error) {
    worker.terminate();
    throw error;
  }
}

let runtime;
function loadRuntime() {
  runtime ??= Promise.all([openPython(), openDuckDB(), readText('schema.sql')]);
  return runtime;
}

function sqlRows(table) {
  const columns = table.schema.fields.map(field => field.name);
  const rows = Array.from(table, row => columns.map(column => {
    const value = row[column];
    return typeof value === 'bigint' ? value.toString() : value;
  }));
  return { columns, rows };
}

async function throughDatabase(db, schema, python, graph, sql) {
  await db.open({ path: ':memory:' });
  const conn = await db.connect();
  try {
    const repository = url('./vendor/extensions').replaceAll("'", "''");
    await conn.query("SET custom_extension_repository = '" + repository + "'");
    await conn.query('BEGIN TRANSACTION');
    await conn.query(schema);
    for (const [name, csv, query] of JSON.parse(python.graph_for_duckdb(graph))) {
      await db.registerFileText(name, csv);
      try {
        await conn.query(query);
      } finally {
        await db.dropFile(name);
      }
    }
    await conn.query('COMMIT');
    const tables = {};
    for (const [table, query] of Object.entries(JSON.parse(python.graph_selects()))) {
      tables[table] = sqlRows(await conn.query(query)).rows;
    }
    const recovered = python.graph_from_duckdb(JSON.stringify(tables));
    if (recovered !== graph) throw new Error('DuckDB graph reconstruction changed the input graph.');
    const answer = sql ? sqlRows(await conn.query(sql)) : null;
    return { recovered, answer };
  } finally {
    await conn.close();
  }
}

async function roundTrip(format, text) {
  if (!Object.hasOwn(examples, format)) throw new Error('Unknown graph format.');
  const [inputFile, sqlFile] = examples[format];
  const isTurtle = format === 'ttl';
  const [[python, db, schema], input, sql, csv] = await Promise.all([
    loadRuntime(),
    text ?? readText('wikidata/' + inputFile),
    text === undefined ? readText('wikidata/' + sqlFile) : null,
    text === undefined ? readText('wikidata/expected.csv') : null,
    isTurtle ? initTurtle() : null,
  ]);
  const parse = value => python.graph_from_input(format, isTurtle ? parseTurtle(value) : value);
  const inputGraph = parse(input);
  const before = await throughDatabase(db, schema, python, inputGraph, sql);
  const graphOutput = python.graph_to_output(format, before.recovered);
  const output = isTurtle ? serializeTurtle(graphOutput) : graphOutput;
  const after = await throughDatabase(db, schema, python, parse(output), sql);
  const graphMatches = python.graph_signature(format, before.recovered) ===
    python.graph_signature(format, after.recovered);
  const expected = csv ? JSON.parse(python.reference_rows(csv)) : null;
  const rowsMatch = expected && [before.answer, after.answer].every(
    answer => JSON.stringify(answer) === JSON.stringify(expected),
  );
  return {
    input, sql, lnpg: before.recovered, output,
    before: before.answer, after: after.answer, expected, graphMatches, rowsMatch,
  };
}

self.onmessage = async ({ data: { format, text } }) => {
  try {
    self.postMessage({ result: await roundTrip(format, text) });
  } catch (error) {
    self.postMessage({ error: error.message });
  }
};
