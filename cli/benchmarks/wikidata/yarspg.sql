SELECT replace(statement.external_id, '_', '-') AS statement,
       person.external_id AS person, office.external_id AS office,
       json_extract_string(starts.value_json, '$') AS start_date,
       json_extract_string(ends.value_json, '$') AS end_date,
       json_extract_string(ref.value, '$[0]') AS reference,
       json_extract_string(ref.value, '$[1]') AS source_url
FROM edges e
JOIN elements statement ON statement.id = e.id
JOIN elements person ON person.id = e.source
JOIN elements office ON office.id = e.target
JOIN labels predicate ON predicate.element_id = e.id AND predicate.label = 'P39'
JOIN properties starts ON starts.element_id = e.id AND starts.key = 'start'
JOIN properties ends ON ends.element_id = e.id AND ends.key = 'end'
LEFT JOIN properties refs ON refs.element_id = e.id AND refs.key = 'references'
LEFT JOIN LATERAL json_each(refs.value_json) ref ON true
WHERE e.asserted
ORDER BY statement, reference, source_url;
