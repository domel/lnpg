SELECT count(*) AS n FROM properties p JOIN edges e ON p.element_id=e.id
WHERE p.key='weight' AND TRY_CAST(p.value_json AS INTEGER)>=50 AND e.asserted;
