SELECT count(*) AS n FROM edges e JOIN edges t ON e.target=t.id
JOIN labels l ON l.element_id=e.id
WHERE e.asserted AND l.label='http://www.w3.org/1999/02/22-rdf-syntax-ns#reifies';
