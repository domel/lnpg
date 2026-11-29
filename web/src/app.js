const form = document.querySelector('#run-form');
const run = document.querySelector('#run');
const status = document.querySelector('#status');
const results = document.querySelector('#results');
const comparison = document.querySelector('#comparison');
const table = document.querySelector('#rows');
const download = document.querySelector('#download');
const formats = {
  ttl: { name: 'Turtle 1.2', type: 'text/turtle' },
  yarspg: { name: 'YARS-PG Core', type: 'text/plain' },
};
const resultColumns = [
  ['person', 'Person'], ['start_date', 'Start date'], ['end_date', 'End date'],
  ['office', 'Office'], ['statement', 'Statement'],
  ['reference', 'Reference ID'], ['source_url', 'Source URL'],
];

let worker;
let current;
let downloadUrl;

function runRoundTrip(format) {
  worker ??= new Worker(new URL('./worker.js', import.meta.url), { type: 'module' });
  return new Promise((resolve, reject) => {
    worker.onmessage = ({ data }) => {
      if (data.error) reject(new Error(data.error));
      else resolve(data.result);
    };
    worker.onerror = event => reject(new Error(event.message || 'The processing worker failed.'));
    worker.postMessage({ format });
  });
}

function addRow(parent, values, heading = false) {
  const row = parent.insertRow();
  for (const value of values) {
    const cell = document.createElement(heading ? 'th' : 'td');
    if (heading) cell.scope = 'col';
    cell.textContent = value ?? 'None';
    row.append(cell);
  }
}

function showRows(view) {
  for (const button of comparison.querySelectorAll('button')) {
    button.setAttribute('aria-pressed', String(button.dataset.view === view));
  }
  const { columns, rows } = current[view];
  const indexes = resultColumns.map(([name]) => columns.indexOf(name));
  table.replaceChildren();
  addRow(table.createTHead(), resultColumns.map(([, label]) => label), true);
  const body = table.createTBody();
  for (const row of rows) addRow(body, indexes.map(index => row[index]));
}

comparison.addEventListener('click', event => {
  const view = event.target.closest('button')?.dataset.view;
  if (view && current) showRows(view);
});

form.addEventListener('submit', async event => {
  event.preventDefault();
  const format = new FormData(form).get('format');
  run.disabled = true;
  form.querySelector('fieldset').disabled = true;
  results.hidden = true;
  status.dataset.state = 'working';
  status.textContent = 'Running the ' + formats[format].name + ' round trip…';

  try {
    current = await runRoundTrip(format);
    for (const field of ['sql', 'input', 'lnpg', 'output']) {
      document.getElementById(field).textContent = current[field];
    }
    showRows('before');
    if (downloadUrl) URL.revokeObjectURL(downloadUrl);
    downloadUrl = URL.createObjectURL(new Blob([current.output], { type: formats[format].type }));
    download.href = downloadUrl;
    download.download = 'wikidata-tenures.' + format;
    results.hidden = false;

    if (current.graphMatches && current.rowsMatch) {
      status.dataset.state = 'success';
      status.textContent = 'Graph recovered. All ' + current.expected.rows.length +
        ' reference rows match before export and after reimport.';
    } else {
      status.dataset.state = 'error';
      status.textContent = 'Verification failed. ' +
        (!current.graphMatches ? 'The reconstructed graph differs. ' : '') +
        (!current.rowsMatch ? 'The query results differ from the reference rows.' : '');
    }
  } catch (error) {
    worker?.terminate();
    worker = null;
    status.dataset.state = 'error';
    status.textContent = error.message;
  } finally {
    run.disabled = false;
    form.querySelector('fieldset').disabled = false;
  }
});
