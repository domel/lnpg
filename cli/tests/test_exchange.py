from pathlib import Path
import os
from subprocess import run
import sys

import pytest
from pyoxigraph import Literal, NamedNode, RdfFormat, Triple, parse

from lnpg import rdf
from lnpg.cli import main
from lnpg.codec import parse as parse_lnpg
from lnpg.turtle import read_turtle, serialize_turtle
from lnpg.yarspg import parse_yarspg, serialize_yarspg

EXAMPLES = Path(__file__).resolve().parents[1] / 'examples'


def test_turtle12_cli_roundtrip(tmp_path):
    source = tmp_path / 'graph.ttl'
    source.write_text('''VERSION "1.2"
BASE <https://example.org/>
PREFIX : <https://example.org/>
PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
:r1 rdf:reifies <<( <a> :knows _:b )>> .
:r2 rdf:reifies <<( <a> :knows _:b )>> .
:r3 :about <<( :r1 rdf:reifies <<( <a> :knows _:b )>> )>> .
<a> :knows _:b ~ :r4 {| :source :r1 |} .
_:b :number "01"^^xsd:integer, "1"^^xsd:integer ; :message "سلام"@ar--rtl .
''', encoding='utf8')
    expected = set(parse(path=source, format=RdfFormat.TURTLE))
    assert read_turtle(source).stats()['max_depth'] == 2
    assert any(term.object == Literal('01', datatype=NamedNode('http://www.w3.org/2001/XMLSchema#integer'))
               for term in expected)
    assert sum(isinstance(term.object, Triple) for term in expected) == 4
    database = tmp_path / 'graph.duckdb'
    output = tmp_path / 'output.ttl'
    assert main(['import', str(source), '--database', str(database)]) == 0
    assert main(['export', str(database), '--output', str(output)]) == 0
    assert output.read_text(encoding='utf8').startswith('VERSION "1.2"\n')
    assert set(parse(path=output, format=RdfFormat.TURTLE)) == expected

def test_deep_turtle12_roundtrip(tmp_path):
    depth = 1_200
    source = tmp_path / 'deep.ttl'
    objects = '<<( <urn:s> <urn:p> ' * depth + '<urn:o>' + ' )>>' * depth
    source.write_text(f'VERSION "1.2"\n<urn:s> <urn:p> {objects} .\n', encoding='utf8')
    expected = read_turtle(source)
    assert expected.stats()['max_depth'] == depth

    output = tmp_path / 'restored.ttl'
    output.write_text(serialize_turtle(expected), encoding='utf8')
    restored = read_turtle(output)
    assert {rdf.key(t) for t in rdf.decode(restored)} == {rdf.key(t) for t in rdf.decode(expected)}

def test_turtle_renames_blank_identifiers_outside_turtle_syntax():
    graph = rdf.encode([
        [{'blank': 'b1'}, 'urn:p', {'blank': 'id with a space'}],
        [{'blank': 'id with a space'}, 'urn:p', {'blank': 'b1'}],
    ])
    triples = list(parse(serialize_turtle(graph), format=RdfFormat.TURTLE))
    assert len(triples) == 2
    assert triples[0].subject == triples[1].object
    assert triples[0].object == triples[1].subject
    assert triples[0].subject != triples[0].object
    assert 'b1' in {triple.subject.value for triple in triples}

@pytest.mark.skipif(os.name == 'nt', reason='Creating symlinks can require privileges on Windows')
def test_turtle_relative_iris_use_the_requested_path(tmp_path):
    actual_dir = tmp_path / 'elsewhere'
    actual_dir.mkdir()
    source = actual_dir / 'graph.ttl'
    source.write_text('<s> <p> <o> .', encoding='utf8')
    alias = tmp_path / 'alias.ttl'
    alias.symlink_to(source)
    [triple] = rdf.decode(read_turtle(alias))
    assert triple == [
        {'iri': (tmp_path / 's').as_uri()},
        (tmp_path / 'p').as_uri(),
        {'iri': (tmp_path / 'o').as_uri()},
    ]

def test_export_refuses_to_overwrite_database_through_alias(tmp_path, capsys):
    database = tmp_path / 'graph.duckdb'
    assert main(['import', str(EXAMPLES / 'mixed.yarslnpg'), '--database', str(database)]) == 0
    alias = tmp_path / 'same.yarslnpg'
    alias.hardlink_to(database)
    before = database.read_bytes()
    assert main(['export', str(database), '--output', str(alias)]) == 1
    assert 'overwrite the input file' in capsys.readouterr().err
    assert database.read_bytes() == before

def test_benchmark_refuses_to_overwrite_fixture(tmp_path):
    source = tmp_path / 'source.ttl'
    source.write_text('<urn:s> <urn:p> <urn:o> .\n', encoding='utf8')
    before = source.read_bytes()
    result = run([
        sys.executable, str(EXAMPLES.parent / 'benchmarks' / 'run.py'),
        '--fixtures-only', '--rdf-input', str(source), '--output', str(source),
    ], capture_output=True, text=True)
    assert result.returncode == 2
    assert 'overwrite the input file' in result.stderr
    assert source.read_bytes() == before


def test_yarspg_cli_roundtrip(tmp_path):
    source = EXAMPLES / 'property.yarspg'
    expected = parse_yarspg(source.read_text(encoding='utf8'))
    assert len(expected.edges) == 2
    assert {'e1', 'knows1'} == expected.edges.keys()
    database = tmp_path / 'graph.duckdb'
    output = tmp_path / 'output.yarspg'
    assert main(['import', str(source), '--database', str(database)]) == 0
    assert main(['export', str(database), '--output', str(output)]) == 0
    assert parse_yarspg(output.read_text(encoding='utf8')) == expected


def test_yarspg_collections_and_anonymous_edges():
    graph = parse_yarspg(r'''(a ["name": "O\'Jones", "bag": {"b", "a", "a"},
                                 "struct": {"$yarspg:collection": ["x"]}])
                             (a)-()->(a)
                             (a)-(e1)->(b)
                             (a)-()->(b)''')
    assert {'e1', 'e2', 'e3'} == graph.edges.keys()
    output = serialize_yarspg(graph)
    assert '"bag": {"a", "a", "b"}' in output
    assert parse_yarspg(output) == graph


@pytest.mark.parametrize('text', ['(a)-(e)-(b)', 'S(a)', '/Graph/', '(a ["age": 30])'])
def test_yarspg_rejects_input_outside_profile(text):
    with pytest.raises(ValueError):
        parse_yarspg(text)


@pytest.mark.parametrize('text', ['~(a)-(e)->(b)', '(a ["age": 30])'])
def test_yarspg_rejects_lossy_export(text):
    with pytest.raises(ValueError):
        serialize_yarspg(parse_lnpg(text))
