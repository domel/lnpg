"""Turtle 1.2 adapter backed by the Oxigraph parser and serializer."""

import json
from pathlib import Path

from pyoxigraph import BaseDirection, BlankNode, Literal, NamedNode, RdfFormat, Triple
from pyoxigraph import parse, serialize

from . import rdf


def _term_from_rdf(term):
    if isinstance(term, NamedNode):
        return {'iri': term.value}
    if isinstance(term, BlankNode):
        return {'blank': term.value}
    data = {'lexical': term.value, 'datatype': term.datatype.value}
    if term.language is not None:
        data['language'] = term.language
        if term.direction is not None:
            data['direction'] = term.direction.value
    return data


def _triple_from_rdf(triple):
    frames = []
    while True:
        frames.append((_term_from_rdf(triple.subject), triple.predicate.value))
        obj = triple.object
        if not isinstance(obj, Triple):
            break
        triple = obj
    term = _term_from_rdf(obj)
    for subject, predicate in reversed(frames):
        term = {'triple': [subject, predicate, term]}
    return term['triple']


def read_turtle(path):
    path = Path(path)
    triples = parse(path=path, format=RdfFormat.TURTLE, base_iri=path.absolute().as_uri())
    return rdf.encode([_triple_from_rdf(triple) for triple in triples])


def _term_to_rdf(term, blank_nodes):
    if 'iri' in term:
        return NamedNode(term['iri'])
    if 'blank' in term:
        return blank_nodes[term['blank']]
    if 'language' in term:
        direction = {'ltr': BaseDirection.LTR, 'rtl': BaseDirection.RTL}.get(term.get('direction'))
        return Literal(term['lexical'], language=term['language'], direction=direction)
    return Literal(term['lexical'], datatype=NamedNode(term['datatype']))


def _triple_to_rdf(triple, blank_nodes):
    chain = list(rdf.triple_chain(triple))
    term = _term_to_rdf(chain[-1][2], blank_nodes)
    for subject, predicate, _ in reversed(chain):
        term = Triple(_term_to_rdf(subject, blank_nodes), NamedNode(predicate), term)
    return term


def _turtle_blank_nodes(graph):
    tokens = {json.loads(node.props['blank']) for node in graph.nodes.values() if 'blank' in node.props}
    blank_nodes = {}
    next_id = 1
    for token in sorted(tokens):
        try:
            blank_nodes[token] = BlankNode(token)
        except ValueError:
            # Abstract blank-node identifiers need not be Turtle labels.
            while f'b{next_id}' in tokens:
                next_id += 1
            blank_nodes[token] = BlankNode(f'b{next_id}')
            next_id += 1
    return blank_nodes


def serialize_turtle(graph):
    terms = rdf.decode(graph)
    blank_nodes = _turtle_blank_nodes(graph)
    triples = (_triple_to_rdf(triple, blank_nodes) for triple in terms)
    body = serialize(triples, format=RdfFormat.TURTLE).decode('utf8')
    return 'VERSION "1.2"\n' + body
