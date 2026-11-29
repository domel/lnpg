SELECT count(*) AS n
FROM relationship_nodes r JOIN incidences i ON i.relationship_id=r.id AND i.role=1
JOIN relationship_nodes t ON t.id=i.endpoint_id
JOIN labels l ON l.element_id=r.id
WHERE r.asserted AND l.label='http://www.w3.org/1999/02/22-rdf-syntax-ns#reifies';
