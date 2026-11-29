SELECT s.kind AS source_kind,t.kind AS target_kind,count(*) AS n
FROM edges e JOIN elements s ON e.source=s.id JOIN elements t ON e.target=t.id
GROUP BY ALL ORDER BY ALL;
