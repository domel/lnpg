WITH asserted_links AS (
    SELECT e.source, e.target, l.label
    FROM edges e JOIN labels l ON l.element_id = e.id
    WHERE e.asserted
), terms AS (
    SELECT element_id, json_extract_string(value_json, '$') AS value
    FROM properties
    WHERE key IN ('iri', 'lexical')
)
SELECT regexp_extract(statement_iri.value, '[^/]+$') AS statement,
       regexp_extract(person.value, '[^/]+$') AS person,
       regexp_extract(office.value, '[^/]+$') AS office,
       start_date.value AS start_date, end_date.value AS end_date,
       regexp_extract(reference_iri.value, '[^/]+$') AS reference,
       source_url.value AS source_url
FROM asserted_links reifies
JOIN edges term ON term.id = reifies.target
JOIN labels predicate ON predicate.element_id = term.id
    AND predicate.label = 'http://www.wikidata.org/prop/direct/P39'
JOIN terms statement_iri ON statement_iri.element_id = reifies.source
JOIN terms person ON person.element_id = term.source
JOIN terms office ON office.element_id = term.target
LEFT JOIN asserted_links starts ON starts.source = reifies.source
    AND starts.label = 'http://www.wikidata.org/prop/qualifier/P580'
LEFT JOIN terms start_date ON start_date.element_id = starts.target
LEFT JOIN asserted_links ends ON ends.source = reifies.source
    AND ends.label = 'http://www.wikidata.org/prop/qualifier/P582'
LEFT JOIN terms end_date ON end_date.element_id = ends.target
LEFT JOIN asserted_links refs ON refs.source = reifies.source
    AND refs.label = 'http://www.w3.org/ns/prov#wasDerivedFrom'
LEFT JOIN terms reference_iri ON reference_iri.element_id = refs.target
LEFT JOIN asserted_links urls ON urls.source = refs.target
    AND urls.label = 'http://www.wikidata.org/prop/reference/P854'
LEFT JOIN terms source_url ON source_url.element_id = urls.target
WHERE reifies.label = 'http://www.w3.org/1999/02/22-rdf-syntax-ns#reifies'
ORDER BY statement, reference, source_url;
