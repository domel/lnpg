import init, * as oxigraph from './vendor/oxigraph/web.js';

const options = { format: 'text/turtle' };
let initialization;

export async function initTurtle() {
  initialization ??= init();
  await initialization;
}

function iriValue(iri) {
  try {
    return iri.value;
  } finally {
    iri.free();
  }
}

function fromAtom(term) {
  try {
    const type = term.termType;
    if (type === 'NamedNode') return { iri: term.value };
    if (type === 'BlankNode') return { blank: term.value };
    if (type === 'Literal') {
      const result = { lexical: term.value, datatype: iriValue(term.datatype) };
      const { language, direction } = term;
      if (language) result.language = language;
      if (direction) result.direction = direction;
      return result;
    }
    throw new Error('Unsupported RDF term: ' + type);
  } finally {
    term.free();
  }
}

function fromTriple(term) {
  // The JS/Python boundary carries a flat sequence of subjects and predicates.
  const steps = [];
  while (term.termType === 'Quad') {
    const triple = term;
    try {
      steps.push([fromAtom(triple.subject), iriValue(triple.predicate)]);
      term = triple.object;
    } finally {
      triple.free();
    }
  }
  return [steps, fromAtom(term)];
}

export function parseTurtle(text) {
  return JSON.stringify(oxigraph.parse(text, {
    ...options, base_iri: 'https://example.org/input.ttl',
  }).map(fromTriple));
}

function termText(term) {
  try {
    return term.toString();
  } finally {
    term.free();
  }
}

function atomText(term) {
  if ('iri' in term) return termText(oxigraph.namedNode(term.iri));
  if ('blank' in term) return termText(oxigraph.blankNode(term.blank));
  if (term.language) {
    const { language, direction } = term;
    return termText(oxigraph.literal(term.lexical, { language, direction }));
  }
  const datatype = oxigraph.namedNode(term.datatype);
  try {
    return termText(oxigraph.literal(term.lexical, datatype));
  } finally {
    datatype.free();
  }
}

function tripleText([steps, object]) {
  const prefixes = steps.map(([subject, predicate]) =>
    atomText(subject) + ' ' + termText(oxigraph.namedNode(predicate)) + ' ');
  return prefixes.join('<<( ') + atomText(object) + ' )>>'.repeat(steps.length - 1) + ' .';
}

export function serializeTurtle(text) {
  // Oxigraph Store.dump normalizes some typed literals. Rendering each
  // RDF/JS atomic term directly keeps the lexical forms.
  return ['VERSION "1.2"', ...JSON.parse(text).map(tripleText), ''].join('\n');
}
