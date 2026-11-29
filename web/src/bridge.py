"""Connect the browser worker to the existing Python graph model."""

from contextlib import contextmanager
import csv
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from lnpg import codec, rdf, storage, yarspg


@contextmanager
def _release_triples(triples):
    try:
        yield triples
    finally:
        # Pyodide can exhaust the WASM stack when CPython frees a deep chain
        # of nested lists and dictionaries. Detach each link before release.
        for triple in triples:
            while 'triple' in triple[2]:
                term = triple[2]['triple']
                triple[2] = {}
                triple = term


def _decode_triples(text):
    """Rebuild RDF triples from flat chains of subject and predicate pairs."""
    triples = []
    for steps, term in json.loads(text):
        for subject, predicate in reversed(steps):
            triple = [subject, predicate, term]
            term = {'triple': triple}
        triples.append(term['triple'])
    return triples


def _encode_triples(graph):
    result = []
    with _release_triples(rdf.decode(graph)) as triples:
        for triple in triples:
            steps = []
            for subject, predicate, term in rdf.triple_chain(triple):
                steps.append([subject, predicate])
            result.append([steps, term])
    return json.dumps(result, ensure_ascii=True)


def graph_from_input(format_name, text):
    if format_name == 'ttl':
        with _release_triples(_decode_triples(text)) as triples:
            graph = rdf.encode(triples)
    else:
        graph = yarspg.parse_yarspg(text)
    return codec.serialize(graph)


def graph_to_output(format_name, text):
    graph = codec.parse(text)
    if format_name == 'ttl':
        return _encode_triples(graph)
    return yarspg.serialize_yarspg(graph)


def graph_signature(format_name, text):
    if format_name == 'ttl':
        with _release_triples(rdf.decode(codec.parse(text))) as triples:
            return json.dumps(sorted(rdf.key(triple) for triple in triples))
    return text


def graph_for_duckdb(text):
    tables = []
    with TemporaryDirectory() as temp:
        for table, rows in storage._graph_tables(codec.parse(text)):
            name = f'lnpg-{table}.csv'
            path = Path(temp) / name
            max_record = storage._stage_csv(path, rows)
            if max_record:
                tables.append([name, path.read_bytes().decode('utf8'), storage._copy_sql(table, name, max_record)])
    return json.dumps(tables)


def graph_from_duckdb(text):
    tables = json.loads(text)
    return codec.serialize(storage._read_graph(tables.__getitem__))


def graph_selects():
    return json.dumps(storage._GRAPH_SELECTS)


def reference_rows(text):
    rows = csv.reader(io.StringIO(text, newline=''))
    columns = next(rows)
    return json.dumps({'columns': columns, 'rows': [[value or None for value in row] for row in rows]})
