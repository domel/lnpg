"""Compare direct endpoints with relationship nodes and role arcs in DuckDB."""

import argparse
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import platform
import sys
from tempfile import TemporaryDirectory

import duckdb

from lnpg.cli import read_graph
from lnpg.generator import generate
from lnpg.model import Ref
from lnpg.storage import _load_graph_tables, _publish_db, read_db, write_db

from run import expected_answers, run_queries, timed


BENCHMARKS = Path(__file__).resolve().parent
EDGE_NODES = BENCHMARKS / 'edge_as_node'
QUERIES = ('q01_asserted', 'q03_dependencies', 'q06_reifiers')


def relationship_tables(graph, ids):
    relationships = ((ids[Ref('E', key)], edge.asserted) for key, edge in graph.edges.items())
    incidences = (
        (ids[Ref('E', key)], role, ids[endpoint])
        for key, edge in graph.edges.items()
        for role, endpoint in enumerate((edge.source, edge.target))
    )
    return [('relationship_nodes', relationships), ('incidences', incidences)]


def load_edge_nodes(graph, path, threads):
    schema = (EDGE_NODES / 'schema.sql').read_text(encoding='utf8')
    _load_graph_tables(graph, path, threads, schema, relationship_tables)


def write_edge_nodes(graph, path, *, threads):
    _publish_db(graph, path, threads, load_edge_nodes)


def workloads(quick):
    edges = 1000 if quick else 10_000
    for depth in (0, 5):
        for seed in ((42,) if quick else (42, 43, 44)):
            yield 'synthetic', depth, seed, generate(edges // 5, edges, depth, .3, .2, seed)
    dataset = BENCHMARKS / 'wikidata'
    yield 'wikidata-rdf', None, None, read_graph(dataset / 'tenures.ttl')
    yield 'wikidata-pg', None, None, read_graph(dataset / 'tenures.yarspg')


def measure(graph, write, queries, expected):
    with TemporaryDirectory(prefix='lnpg-layout-') as directory:
        path = Path(directory) / 'graph.duckdb'
        _, import_ms = timed(lambda: write(graph, path, threads=1))
        size = path.stat().st_size
        if read_db(path, threads=1) != graph:
            raise RuntimeError(f'{write.__name__} could not reconstruct the input graph')
        return {'import_ms': import_ms, 'db_bytes': size,
                **run_queries(path, 1, queries, expected)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path, help='new output directory')
    parser.add_argument('--quick', action='store_true', help='one pair per input for a smoke check')
    args = parser.parse_args()
    try:
        args.output.mkdir(parents=True)
    except OSError as error:
        parser.error(str(error))

    layouts = [('lnpg', write_db, BENCHMARKS / 'queries'),
               ('edge_as_node', write_edge_nodes, EDGE_NODES)]
    queries = {layout: {q: (directory / f'{q}.sql').read_text(encoding='utf8') for q in QUERIES}
               for layout, _, directory in layouts}
    fields = [
        'dataset', 'edges', 'nodes', 'depth_cap', 'depth', 'nested_edges', 'seed',
        'rep', 'position', 'layout', 'import_ms', 'db_bytes',
        *[q + suffix for q in QUERIES for suffix in ('_ms', '_answer')],
    ]
    start = datetime.now(timezone.utc)
    repeats = 1 if args.quick else 5
    with (args.output / 'layouts.csv').open('w', newline='', encoding='utf8') as stream:
        writer = csv.DictWriter(stream, fields)
        writer.writeheader()
        for index, (dataset, depth_cap, seed, graph) in enumerate(workloads(args.quick)):
            stats = graph.stats()
            expected = {q: answer for q, answer in expected_answers(graph).items() if q in QUERIES}
            common = dict(dataset=dataset, depth_cap=depth_cap, depth=stats['max_depth'],
                          edges=stats['edges'], nodes=stats['nodes'], seed=seed,
                          nested_edges=stats['edges'] - stats['NN'])
            for rep in range(repeats):
                order = layouts if (index + rep) % 2 == 0 else layouts[::-1]
                for position, (layout, write, _) in enumerate(order, 1):
                    measured = measure(graph, write, queries[layout], expected)
                    writer.writerow(dict(common, layout=layout, rep=rep, position=position, **measured))
                stream.flush()
            print(f'{dataset}: depth={stats["max_depth"]}, seed={seed}, pairs={repeats}',
                  file=sys.stderr, flush=True)

    metadata = {
        'started_utc': start.isoformat(), 'finished_utc': datetime.now(timezone.utc).isoformat(),
        'platform': platform.platform(), 'python': platform.python_version(), 'duckdb': duckdb.__version__,
        'threads': 1, 'repeats': repeats, 'quick': args.quick, 'queries': QUERIES,
        'synthetic_edges': 1000 if args.quick else 10_000, 'depth_caps': [0, 5],
        'seeds': [42] if args.quick else [42, 43, 44], 'nested_ratio': .3, 'unasserted_ratio': .2,
        'fixtures': ['benchmarks/wikidata/tenures.ttl', 'benchmarks/wikidata/tenures.yarspg'],
        'protocol': (
            'Each pair uses the same in-memory graph and alternates the first layout. Import includes '
            'graph validation, CSV staging, loading, checkpoint and publication. File size is measured '
            'before reconstruction. Both layouts must reconstruct the input graph. Query answers must '
            'match the independent graph computation on warm-up and during the timed run.'
        ),
    }
    (args.output / 'layouts.csv.meta.json').write_text(json.dumps(metadata, indent=2) + '\n', encoding='utf8')


if __name__ == '__main__':
    main()
