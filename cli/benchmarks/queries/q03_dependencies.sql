WITH RECURSIVE reverse_incidence (endpoint_id, edge_id) AS (
  SELECT source, id FROM edges
  UNION ALL
  SELECT target, id FROM edges
), deps(id) AS (
  SELECT e.id FROM edges e JOIN elements x ON x.id=e.id WHERE x.external_id='e0'
  UNION
  SELECT r.edge_id FROM reverse_incidence r JOIN deps d ON r.endpoint_id=d.id
)
SELECT count(*) AS n FROM deps;
