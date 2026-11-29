"""Project the pinned Wikidata slice and verify both exchange round trips."""

import argparse
import csv
from datetime import date
import json
from pathlib import Path
import subprocess
import sys

from pyoxigraph import NamedNode

from lnpg import rdf
from lnpg.cli import read_graph, write_graph
from lnpg.storage import connect, read_db, write_db


DIRECT_P39 = 'http://www.wikidata.org/prop/direct/P39'
ENTITY = 'http://www.wikidata.org/entity/'
DIRECT_OFFICE = 'wdt:P39'
TURTLE_HEADER = '''VERSION "1.2"
PREFIX wd: <http://www.wikidata.org/entity/>
PREFIX wds: <http://www.wikidata.org/entity/statement/>
PREFIX wdt: <http://www.wikidata.org/prop/direct/>
PREFIX wdref: <http://www.wikidata.org/reference/>
PREFIX pq: <http://www.wikidata.org/prop/qualifier/>
PREFIX pr: <http://www.wikidata.org/prop/reference/>
PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
PREFIX prov: <http://www.w3.org/ns/prov#>
PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
'''


def gregorian_day(value):
    if value['precision'] != 11 or value['calendarmodel'] != ENTITY + 'Q1985727':
        raise ValueError('The projection requires Gregorian dates with day precision')
    day, _, time = value['time'].removeprefix('+').partition('T')
    if time != '00:00:00Z' or any(value[field] for field in ('before', 'after', 'timezone')):
        raise ValueError('The projection requires an exact day with no time offset')
    return date.fromisoformat(day).isoformat()


def write_projections(snapshot, output):
    office = snapshot['office']
    base_triples, annotations, pg = set(), set(), []
    pg_nodes = {office}
    for person in snapshot['people']:
        person_id = person['id']
        pg_nodes.add(person_id)
        term = f'wd:{person_id} {DIRECT_OFFICE} wd:{office}'
        for claim in person['claims']:
            statement = person_id + '-' + claim['id'].split('$', 1)[1]
            start, end = gregorian_day(claim['start']), gregorian_day(claim['end'])
            base_triples.add(term + ' .')
            annotations.update([
                f'wds:{statement} rdf:reifies <<( {term} )>> .',
                f'wds:{statement} pq:P580 "{start}"^^xsd:date .',
                f'wds:{statement} pq:P582 "{end}"^^xsd:date .',
            ])
            links = []
            for ref in claim['references']:
                ref_id = ref['hash']
                annotations.add(f'wds:{statement} prov:wasDerivedFrom wdref:{ref_id} .')
                for url in ref['urls']:
                    annotations.add(f'wdref:{ref_id} pr:P854 {NamedNode(url)} .')
                    links.append([ref_id, url])
            properties = f'"start": {json.dumps(start)}, "end": {json.dumps(end)}'
            if links:
                properties += ', "references": ' + json.dumps(sorted(links), ensure_ascii=False)
            edge_id = statement.replace('-', '_')
            pg.append(f'({person_id})-({edge_id} {{"P39"}} [{properties}])->({office})')

    turtle = output / 'tenures.ttl'
    property_graph = output / 'tenures.yarspg'
    turtle.write_text(TURTLE_HEADER + '\n'.join(sorted(base_triples) + sorted(annotations)) + '\n',
                      encoding='utf8')
    declarations = [f'({node})' for node in sorted(pg_nodes)]
    property_graph.write_text('\n'.join(declarations + sorted(pg)) + '\n', encoding='utf8')
    return turtle, property_graph


def rdf_signature(graph):
    return {rdf.key(triple) for triple in rdf.decode(graph)}


def check_roundtrip(source, output, check):
    output.mkdir()
    before = output / 'before.duckdb'
    after = output / 'after.duckdb'
    exported = output / source.name
    graph = read_graph(source)
    write_db(graph, before, threads=1)
    restored = read_db(before, threads=1)
    if restored != graph:
        raise RuntimeError(f'Graph changed in storage: {source}')
    write_graph(exported, restored)
    write_db(read_graph(exported), after, threads=1)
    reconstructed = read_db(after, threads=1)
    check(before, graph)
    check(after, reconstructed)
    if source.suffix == '.ttl':
        equal = rdf_signature(graph) == rdf_signature(reconstructed)
    else:
        equal = graph == reconstructed
    if not equal:
        raise RuntimeError(f'Graph changed after export and reimport: {source}')
    return graph.stats()


def check_tenure_rows(database, sql, expected):
    con = connect(database, read_only=True, threads=1)
    try:
        rows = con.execute(sql).fetchall()
    finally:
        con.close()
    if rows != expected:
        raise RuntimeError(f'Tenure rows differ in {database}: {rows!r}')


def check_assertions(graph, expected):
    actual = {(s['iri'], o['iri']) for s, predicate, o in rdf.decode(graph)
              if predicate == DIRECT_P39}
    if actual != expected:
        raise RuntimeError(f'Expected P39 assertions {expected!r}, found {actual!r}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path, help='new output directory')
    parser.add_argument('--repeats', type=int, default=5)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error('--repeats must be positive')

    output = args.output.resolve()
    try:
        output.mkdir(parents=True)
    except OSError as error:
        parser.error(str(error))

    case = Path(__file__).resolve().parent
    snapshot = json.loads((case / 'snapshot.json').read_text(encoding='utf8'))
    with (case / 'expected.csv').open(newline='', encoding='utf8') as stream:
        rows = csv.reader(stream)
        next(rows)
        expected = [tuple(value or None for value in row) for row in rows]
    expected_assertions = {(ENTITY + row[1], ENTITY + row[2]) for row in expected}

    turtle, property_graph = write_projections(snapshot, output)
    for source, kind in [(turtle, 'turtle'), (property_graph, 'yarspg')]:
        sql = (case / f'{kind}.sql').read_text(encoding='utf8')

        def check(database, graph):
            check_tenure_rows(database, sql, expected)
            if kind == 'turtle':
                check_assertions(graph, expected_assertions)

        counts = check_roundtrip(source, output / kind, check)
        print(f'{kind}: {len(expected)} source-confirmed rows before and after exchange, {counts}',
              flush=True)

    control_term = '<urn:lnpg:person> wdt:P39 <urn:lnpg:office>'
    control = TURTLE_HEADER + f'<urn:lnpg:claim> rdf:reifies <<( {control_term} )>> .\n'
    for asserted in (False, True):
        label = 'asserted' if asserted else 'unasserted'
        source = output / f'{label}.ttl'
        source.write_text(control + (control_term + ' .\n' if asserted else ''), encoding='utf8')
        assertions = {('urn:lnpg:person', 'urn:lnpg:office')} if asserted else set()
        check_roundtrip(source, output / label, lambda _, graph: check_assertions(graph, assertions))
    print('Assertion controls passed in both round trips.', flush=True)

    subprocess.run(
        [sys.executable, str(case.parent / 'run.py'), '--fixtures-only', '--threads', '1',
         '--rdf-input', str(turtle), '--pg-input', str(property_graph),
         '--repeats', str(args.repeats), '--output', str(output / 'wikidata.csv')],
        check=True,
    )


if __name__ == '__main__':
    main()
