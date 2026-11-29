"""Measure LNPG round trips and validate SQL counts against the Python graph."""
import argparse
from collections import Counter, defaultdict, deque
import csv
from datetime import datetime, timezone
from decimal import Decimal
import json
import os
from pathlib import Path
import platform
import sys
from tempfile import TemporaryDirectory
import time

import lark

from lnpg import rdf
from lnpg.cli import check_output_path, read_graph, write_graph
from lnpg.codec import parse, serialize
from lnpg.generator import generate
from lnpg.storage import connect, read_db, write_db

REIFIES = rdf.RDF + 'reifies'
MIN_WEIGHT = Decimal('49.5')
MAX_WEIGHT = Decimal('2147483647.5')


def timed(fn):
    start = time.perf_counter_ns()
    result = fn()
    return result, (time.perf_counter_ns() - start) / 1e6


def expected_answers(graph):
    incidence = Counter()
    dependents = defaultdict(set)
    asserted = weighted = nested = reifiers = 0
    for edge_id, edge in graph.edges.items():
        incidence[edge.source.kind, edge.target.kind] += 1
        for endpoint in (edge.source, edge.target):
            if endpoint.kind == 'E':
                dependents[endpoint.id].add(edge_id)
        if edge.asserted:
            asserted += 1
            weight = edge.props.get('weight', 'null')
            # DuckDB rounds numerical text to the nearest signed 32-bit integer.
            # The two half-integer bounds also exclude casts that overflow.
            if weight[0] in '-0123456789':
                weighted += MIN_WEIGHT <= Decimal(weight) < MAX_WEIGHT
            if edge.target.kind == 'E':
                nested += 'p0' in graph.edges[edge.target.id].labels
                reifiers += REIFIES in edge.labels

    reached = {'e0'} if 'e0' in graph.edges else set()
    queue = deque(reached)
    while queue:
        new = dependents[queue.popleft()] - reached
        reached.update(new)
        queue.extend(new)

    return {
        'q01_asserted': [(asserted,)],
        'q02_incidence': sorted((s, t, count) for (s, t), count in incidence.items()),
        'q03_dependencies': [(len(reached),)],
        'q04_properties': [(weighted,)],
        'q05_nested_pattern': [(nested,)],
        'q06_reifiers': [(reifiers,)],
    }


def datasets(args):
    if not args.fixtures_only:
        for n in args.edges:
            for depth in args.depths:
                yield 'synthetic', depth, generate(
                    max(1, n // 5), n, depth, args.nested_ratio, args.unasserted_ratio, args.seed
                ), None
    for dataset, path in [('rdf', args.rdf_input), ('pg', args.pg_input)]:
        if path:
            fixture = Path(path)
            yield dataset, None, read_graph(fixture), fixture


def check_fixture_roundtrip(graph, restored, fixture, directory):
    output = Path(directory) / fixture.name
    write_graph(output, restored)
    reparsed = read_graph(output)
    if fixture.suffix.lower() == '.ttl':
        matches = {rdf.key(t) for t in rdf.decode(graph)} == {rdf.key(t) for t in rdf.decode(reparsed)}
    else:
        matches = graph == reparsed
    if not matches:
        raise RuntimeError(f'External round-trip failed for {fixture}')


def run_queries(path, threads, queries, expected):
    observations = {}
    con = connect(path, read_only=True, threads=threads)
    try:
        for name, sql in queries.items():
            warm_answer = con.execute(sql).fetchall()
            if warm_answer != expected[name]:
                raise RuntimeError(f'{name}: expected {expected[name]}, got {warm_answer} on warm-up')
            answer, elapsed = timed(lambda: con.execute(sql).fetchall())
            if answer != expected[name]:
                raise RuntimeError(f'{name}: expected {expected[name]}, got {answer}')
            observations[name + '_ms'] = elapsed
            observations[name + '_answer'] = json.dumps(answer, separators=(',', ':'))
    finally:
        con.close()
    return observations


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--edges', nargs='+', type=int, default=[1000, 10000])
    parser.add_argument('--depths', nargs='+', type=int, default=[0, 2, 5])
    parser.add_argument('--repeats', type=int, default=5)
    parser.add_argument('--output', default='results.csv')
    parser.add_argument('--seed', type=int, default=42)
    parser.add_argument('--threads', type=int, default=1)
    parser.add_argument('--nested-ratio', type=float, default=.3)
    parser.add_argument('--unasserted-ratio', type=float, default=.2)
    parser.add_argument('--rdf-input', help='Add a Turtle (.ttl) fixture')
    parser.add_argument('--pg-input', help='Add a YARS-PG (.yarspg) fixture')
    parser.add_argument('--fixtures-only', action='store_true')
    parser.add_argument('--text-only', action='store_true')
    args = parser.parse_args()
    if args.repeats < 1 or args.threads < 1:
        parser.error('positive repeats and threads required')
    if min(args.edges) < 0 or min(args.depths) < 0:
        parser.error('edge counts and depths must be nonnegative')
    if not all(0 <= ratio <= 1 for ratio in (args.nested_ratio, args.unasserted_ratio)):
        parser.error('ratios must be between 0 and 1')
    if args.fixtures_only and not (args.rdf_input or args.pg_input):
        parser.error('--fixtures-only requires --rdf-input or --pg-input')
    for path, suffix in [(args.rdf_input, '.ttl'), (args.pg_input, '.yarspg')]:
        if path is None:
            continue
        if Path(path).suffix.lower() != suffix:
            parser.error(f'expected a {suffix} fixture')
        for output in (args.output, args.output + '.meta.json'):
            try:
                check_output_path(path, output)
            except ValueError as error:
                parser.error(str(error))
    if args.text_only:
        duckdb_version = None
    else:
        import duckdb
        duckdb_version = duckdb.__version__

    query_dir = Path(__file__).with_name('queries')
    queries = {p.stem: p.read_text(encoding='utf8') for p in sorted(query_dir.glob('*.sql'))}
    fields = [
        'dataset', 'edges', 'nodes', 'requested_depth', 'actual_depth', 'actual_nested',
        'NN', 'NE', 'EN', 'EE', 'unasserted', 'rep', 'seed', 'text_bytes', 'db_bytes',
        'parse_ms', 'validate_ms', 'import_ms', 'read_ms', 'export_ms',
    ] + [name + suffix for name in queries for suffix in ('_ms', '_answer')]
    started = datetime.now(timezone.utc)
    with open(args.output, 'w', newline='', encoding='utf8') as out:
        writer = csv.DictWriter(out, fieldnames=fields)
        writer.writeheader()
        for dataset, depth, original, fixture in datasets(args):
            text = serialize(original)
            stats = original.stats()
            expected = expected_answers(original) if not args.text_only else {}
            if not args.text_only and queries.keys() != expected.keys():
                raise RuntimeError('SQL workload and reference answers differ')
            common = dict(
                dataset=dataset, edges=stats['edges'], nodes=stats['nodes'],
                requested_depth=depth, actual_depth=stats['max_depth'],
                actual_nested=stats['edges'] - stats['NN'], unasserted=stats['unasserted'],
                seed=args.seed if dataset == 'synthetic' else None, text_bytes=len(text.encode('utf8')),
                **{kind: stats[kind] for kind in ('NN', 'NE', 'EN', 'EE')},
            )
            for rep in range(args.repeats):
                parsed, parse_ms = timed(lambda: parse(text))
                _, validate_ms = timed(parsed.validate)
                row = dict(common, rep=rep, parse_ms=parse_ms, validate_ms=validate_ms)
                if args.text_only:
                    restored = parsed
                else:
                    with TemporaryDirectory() as tmp:
                        db = Path(tmp) / 'bench.duckdb'
                        _, import_ms = timed(lambda: write_db(parsed, db, threads=args.threads))
                        restored, read_ms = timed(lambda: read_db(db, threads=args.threads))
                        row.update(import_ms=import_ms, read_ms=read_ms, db_bytes=db.stat().st_size)
                        row.update(run_queries(db, args.threads, queries, expected))
                if fixture:
                    with TemporaryDirectory() as tmp:
                        check_fixture_roundtrip(original, restored, fixture, tmp)
                exported, row['export_ms'] = timed(lambda: serialize(restored))
                if parsed != original or restored != original or parse(exported) != original:
                    raise RuntimeError('Round-trip failed')
                writer.writerow(row)
                out.flush()
                print(f'{dataset} edges={stats["edges"]} depth={depth} repetition={rep + 1}',
                      file=sys.stderr, flush=True)
    metadata = {
        'started_utc': started.isoformat(),
        'finished_utc': datetime.now(timezone.utc).isoformat(),
        'platform': platform.platform(), 'logical_cpus': os.cpu_count(),
        'python': platform.python_version(), 'lark': lark.__version__, 'duckdb': duckdb_version,
        'configuration': vars(args),
        'notes': (
            'Parse and export include validation. Validate is a separate repeated measurement. '
            'Import includes validation, CSV staging, checkpoint and publication of a new file. '
            'Read includes opening, reconstruction and validation. Each query is warmed once '
            'on the same connection. Threads applies to all DuckDB connections.'
        ),
    }
    Path(args.output + '.meta.json').write_text(json.dumps(metadata, indent=2) + '\n', encoding='utf8')


if __name__ == '__main__':
    main()
