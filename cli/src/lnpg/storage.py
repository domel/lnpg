from pathlib import Path
import csv
import os
from shutil import copyfile
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from .model import Graph, Node, Edge, Ref

_DEFAULT_CSV_LINE_SIZE = 2_000_000

def connect(path, read_only=False, *, threads=None):
    try: import duckdb
    except ImportError as e: raise RuntimeError('Install duckdb: pip install duckdb') from e
    config = {} if threads is None else {'threads': threads}
    return duckdb.connect(str(path), read_only=read_only, config=config)

def write_db(g: Graph, path, *, threads=None):
    """Publish a complete DB at a new path without overwriting existing files."""
    _publish_db(g, path, threads, _load_db)

def _publish_db(g, path, threads, load):
    path = Path(path)
    if os.path.lexists(path): raise FileExistsError(path)
    g.validate()
    with TemporaryDirectory(prefix='.lnpg-', dir=path.parent) as tmp:
        staging = Path(tmp) / 'graph.duckdb'
        if '?' in str(staging.absolute()):
            # DuckDB inserts the WAL suffix before the first question mark in its path.
            with TemporaryDirectory(prefix='lnpg-db-') as scratch:
                scratch_db = Path(scratch) / staging.name
                load(g, scratch_db, threads)
                copyfile(scratch_db, staging)
        else:
            load(g, staging, threads)
        os.link(staging, path)

def _stage_csv(path, rows):
    longest_record = 0
    with path.open('wb') as out:
        def write_record(record):
            nonlocal longest_record
            size = out.write(record.encode('utf8'))
            longest_record = max(longest_record, size)

        sink = SimpleNamespace(write=write_record)
        csv.writer(sink, dialect='excel', quoting=csv.QUOTE_ALL).writerows(rows)
    return longest_record

def _edge_tables(g, ids):
    rows = ((ids[Ref('E', i)], ids[e.source], ids[e.target], e.asserted)
            for i, e in g.edges.items())
    return [('edges', rows)]

def _copy_sql(table, path, longest_record):
    line_limit = (f', MAX_LINE_SIZE {longest_record}'
                  if longest_record > _DEFAULT_CSV_LINE_SIZE else '')
    csv_path = str(path).replace("'", "''")
    return (
        f"COPY {table} FROM '{csv_path}' (FORMAT CSV, HEADER FALSE, AUTO_DETECT FALSE, "
        "DELIMITER ',', QUOTE '\"', ESCAPE '\"', NEW_LINE '\\r\\n', "
        f"NULLSTR '\\N', ALLOW_QUOTED_NULLS FALSE{line_limit})"
    )

def _load_db(g: Graph, path: Path, threads):
    schema = Path(__file__).with_name('schema.sql').read_text(encoding='utf8')
    _load_graph_tables(g, path, threads, schema, _edge_tables)

def _graph_tables(g, relationship_tables=_edge_tables):
    refs = [Ref(k,i) for k,m in [('N',g.nodes),('E',g.edges)] for i in sorted(m)]
    ids = {r:i for i,r in enumerate(refs,1)}
    def elements():
        for r in refs: yield ids[r],r.kind,r.id
    def labels():
        for r in refs:
            for l in sorted((g.nodes if r.kind=='N' else g.edges)[r.id].labels): yield ids[r],l
    def props():
        for r in refs:
            for k,v in sorted((g.nodes if r.kind=='N' else g.edges)[r.id].props.items()): yield ids[r],k,v
    return [('elements', elements()), *relationship_tables(g, ids),
            ('labels', labels()), ('properties', props())]

def _load_graph_tables(g, path, threads, schema, relationship_tables):
    con = connect(path, threads=threads)
    try:
        con.execute('BEGIN TRANSACTION')
        con.execute(schema)
        # CSV staging avoids individual INSERT calls; quote all fields, preserve empty strings.
        for table, rows in _graph_tables(g, relationship_tables):
            f = path.parent / f'{table}.csv'
            longest_record = _stage_csv(f, rows)
            if longest_record:
                con.execute(_copy_sql(table, f, longest_record))
            f.unlink()
        con.execute('COMMIT')
        con.execute('CHECKPOINT')
    finally:
        con.close()

_GRAPH_SELECTS = {
    'elements': 'SELECT id,kind,external_id FROM elements',
    'edges': 'SELECT id,source,target,asserted FROM edges',
    'labels': 'SELECT element_id,label FROM labels',
    'properties': 'SELECT element_id,key,value_json FROM properties',
}

def _read_graph(fetch):
    refs = {i: Ref(k, x) for i, k, x in fetch('elements')}
    graph = Graph({ref.id: Node() for ref in refs.values() if ref.kind == 'N'})
    seen = set()
    for i, source, target, asserted in fetch('edges'):
        if refs[i].kind != 'E':
            raise ValueError('Edge row has non-edge element')
        graph.edges[refs[i].id] = Edge(refs[source], refs[target], asserted=asserted)
        seen.add(i)
    if seen != {i for i, ref in refs.items() if ref.kind == 'E'}:
        raise ValueError('Missing edge rows')

    def element(i):
        ref = refs[i]
        return (graph.nodes if ref.kind == 'N' else graph.edges)[ref.id]

    for i, label in fetch('labels'):
        element(i).labels.add(label)
    for i, key, value in fetch('properties'):
        element(i).props[key] = value
    return graph.validate()

def read_db(path, *, threads=None) -> Graph:
    con = connect(path, read_only=True, threads=threads)
    try:
        return _read_graph(lambda table: con.execute(_GRAPH_SELECTS[table]).fetchall())
    finally: con.close()
