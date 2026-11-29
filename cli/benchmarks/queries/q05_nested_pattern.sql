SELECT count(*) AS n FROM edges outer_e JOIN edges inner_e ON outer_e.target=inner_e.id
JOIN labels l ON l.element_id=inner_e.id
WHERE outer_e.asserted AND l.label='p0';
