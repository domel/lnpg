from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
from runpy import run_path
import pytest
from lnpg.codec import parse,serialize
from lnpg.generator import generate
from lnpg import rdf
from lnpg.model import Graph, Node, quote
from lnpg.storage import read_db,write_db
from lnpg.turtle import read_turtle
ROOT=Path(__file__).resolve().parents[1]

def test_mixed():
    g=parse((ROOT/'examples/mixed.yarslnpg').read_text()); assert g==parse(serialize(g)); assert g.stats()==dict(nodes=5,edges=7,asserted=6,unasserted=1,max_depth=2,NN=3,NE=2,EN=1,EE=1)

def test_forward_and_namespaces():
    g=parse('(a)-(a)->(&b)\n(a)-(b)->(a)'); assert g.depths()=={'a':1,'b':0}; assert g==parse(serialize(g))

@pytest.mark.parametrize('s',['(a)-(e)->(&e)','(a)-(e)->(&f)\n(b)-(f)->(&e)','(a)-(e)->(&missing)','(a)-(e)->(b)\n(a)-(e)->(b)','(a ["x":1,"x":2])','~(a)','(a {"a","a"})','(a)-(e)->(b ["x":1])'])
def test_invalid(s):
    with pytest.raises(ValueError): parse(s)

def test_values():
    g=parse('("ą" {"#"} ["": "", "p": [true,false,null,0.1234567890123456789012345,{"b":2,"a":1}],"s":"a\\n\\\"b"])'); assert g==parse(serialize(g)); assert '0.1234567890123456789012345' in serialize(g)

@pytest.mark.parametrize('text', ['(a {})-(e)->(b)', '(a)-(e)->(b [])'])
def test_empty_endpoint_annotations_are_rejected(text):
    with pytest.raises(ValueError, match='bare endpoints'):
        parse(text)

def test_comment_ends_at_carriage_return():
    assert parse('# comment\r(a)\r') == parse('(a)')

@pytest.mark.parametrize('text', [
    r'("\ud800")',
    r'(a {"\ud800"})',
    r'(a ["\ud800": "value"])',
    r'(a ["data": [{"key": "\ud800"}]])',
    r'(a ["data": [{"\ud800": "value"}]])',
])
def test_unpaired_surrogates_are_rejected(text):
    with pytest.raises(ValueError, match='Unpaired Unicode surrogate'):
        parse(text)

def test_surrogate_pair_is_decoded_to_a_scalar():
    assert parse(r'("\ud83d\ude00" ["data": "\ud83d\ude00"])') == parse('("😀" ["data": "😀"])')

def test_large_integer_roundtrip():
    digits = '9' * 5000
    graph = parse(f'(a ["value":{digits}])')
    assert graph.nodes['a'].props['value'] == digits
    assert parse(serialize(graph)) == graph

@pytest.mark.parametrize('seed',range(10))
def test_random(seed):
    g=generate(20,200,5,.7,.3,seed); assert g==parse(serialize(g)); assert g.stats()['max_depth']<=5

def test_rdf():
    g=read_turtle(ROOT/'examples/rdf12.ttl'); ts=rdf.decode(g)
    assert len(g.edges)==5; assert g.stats()['unasserted']==1; assert g.stats()['max_depth']==2
    assert {rdf.key(t) for t in ts}=={rdf.key(t) for t in rdf.decode(parse(serialize(g)))}
    ts.append(ts[0][2]['triple']); g=rdf.encode(ts); assert g.stats()['unasserted']==0

def test_rdf_lexical():
    ts=[[{'blank':'a'},'urn:p',{'lexical':x,'datatype':rdf.XSD+'integer'}] for x in ['01','1']]; g=rdf.encode(ts); assert len(g.nodes)==3; assert rdf.decode(g)==ts

def test_rdf_encode_rejects_cyclic_term():
    triple = [{'iri': 'urn:s'}, 'urn:p', {}]
    triple[2]['triple'] = triple
    with pytest.raises(ValueError, match='Cyclic RDF triple term'):
        rdf.encode([triple])

def test_duckdb(tmp_path):
    pytest.importorskip('duckdb'); g=parse((ROOT/'examples/mixed.yarslnpg').read_text()); p=tmp_path/'g.duckdb'; write_db(g,p); assert read_db(p)==g
    with pytest.raises(FileExistsError): write_db(g,p)

def test_benchmark_q4_matches_integer_casts(tmp_path):
    pytest.importorskip('duckdb')
    benchmark = run_path(str(ROOT / 'benchmarks' / 'run.py'))
    weights = ['49.49', '49.5', '5e1', '2147483647.49', '2147483647.5',
               '"50"', 'true', '9' * 5000]
    assertions = [f'(a)-(e{i} ["weight":{weight}])->(b)' for i, weight in enumerate(weights)]
    graph = parse('\n'.join([*assertions, '(a ["weight":80])', '~(a)-(e9 ["weight":80])->(b)']))
    database = tmp_path / 'weights.duckdb'
    write_db(graph, database, threads=1)
    query = (ROOT / 'benchmarks' / 'queries' / 'q04_properties.sql').read_text()
    expected = benchmark['expected_answers'](graph)
    answer = benchmark['run_queries'](database, 1, {'q04_properties': query}, expected)
    assert answer['q04_properties_answer'] == '[[3]]'

def test_empty_duckdb(tmp_path):
    pytest.importorskip('duckdb'); g=parse(''); p=tmp_path/'empty.duckdb'; write_db(g,p); assert read_db(p)==g

def test_duckdb_escaping(tmp_path):
    pytest.importorskip('duckdb')
    g = parse(r'("\r" {"", "\\N", "a\rb", "a\nb", "a\r\nb", "\""} ["": "", "a\rb": "a\nb"])')
    directory = tmp_path / "it's a directory"
    directory.mkdir()
    p = directory / 'escape.duckdb'
    write_db(g, p)
    assert read_db(p) == g

def test_duckdb_large_csv_records(tmp_path):
    pytest.importorskip('duckdb')
    label = 'ą' * 1_050_000
    g = Graph(nodes={'a': Node({label}, {'payload': quote('x' * 2_100_000)})})
    path = tmp_path / 'large.duckdb'
    write_db(g, path, threads=1)
    assert read_db(path, threads=1) == g

@pytest.mark.skipif(os.name == 'nt', reason='Windows excludes question marks in path names')
def test_duckdb_question_mark_in_parent_path(tmp_path):
    pytest.importorskip('duckdb')
    directory = tmp_path / 'question?mark'
    directory.mkdir()
    path = directory / 'graph.duckdb'
    graph = parse('(a)-(e)->(b)')
    write_db(graph, path, threads=1)
    assert read_db(path, threads=1) == graph

def test_duckdb_concurrent_creation(tmp_path):
    pytest.importorskip('duckdb')
    graphs = [parse('(first)'), parse('(second)')]
    path = tmp_path / 'shared.duckdb'

    def try_write(graph):
        try:
            write_db(graph, path, threads=1)
        except FileExistsError:
            return None
        return graph

    with ThreadPoolExecutor(max_workers=2) as pool:
        written = [graph for graph in pool.map(try_write, graphs) if graph is not None]
    assert len(written) == 1
    assert read_db(path) == written[0]

def test_rdf_duckdb(tmp_path):
    pytest.importorskip('duckdb')
    graph = read_turtle(ROOT / 'examples/rdf12.ttl')
    triples = rdf.decode(graph)
    path = tmp_path / 'rdf.duckdb'
    write_db(parse(serialize(graph)), path)
    restored = parse(serialize(read_db(path)))
    assert restored == graph
    assert {rdf.key(t) for t in rdf.decode(restored)} == {rdf.key(t) for t in triples}
