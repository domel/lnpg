WITH RECURSIVE deps(id) AS (
  SELECT r.id FROM relationship_nodes r JOIN elements x ON x.id=r.id WHERE x.external_id='e0'
  UNION
  SELECT i.relationship_id FROM incidences i JOIN deps d ON i.endpoint_id=d.id
)
SELECT count(*) AS n FROM deps;
