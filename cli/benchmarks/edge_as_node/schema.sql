CREATE TABLE elements (
 id BIGINT PRIMARY KEY, kind VARCHAR NOT NULL CHECK(kind IN ('N','E')),
 external_id VARCHAR NOT NULL, UNIQUE(kind,external_id)
);
CREATE TABLE relationship_nodes (
 id BIGINT PRIMARY KEY REFERENCES elements(id), asserted BOOLEAN NOT NULL
);
CREATE TABLE incidences (
 relationship_id BIGINT REFERENCES relationship_nodes(id),
 role UTINYINT CHECK(role IN (0,1)),
 endpoint_id BIGINT NOT NULL REFERENCES elements(id),
 PRIMARY KEY(relationship_id,role)
);
CREATE TABLE labels (
 element_id BIGINT NOT NULL REFERENCES elements(id), label VARCHAR NOT NULL,
 PRIMARY KEY(element_id,label)
);
CREATE TABLE properties (
 element_id BIGINT NOT NULL REFERENCES elements(id), key VARCHAR NOT NULL,
 value_json VARCHAR NOT NULL CHECK(json_valid(value_json)), PRIMARY KEY(element_id,key)
);

-- The shared decoder reads the original graph through this view.
CREATE VIEW edges AS
SELECT r.id, s.endpoint_id AS source, t.endpoint_id AS target, r.asserted
FROM relationship_nodes r
JOIN incidences s ON s.relationship_id = r.id AND s.role = 0
JOIN incidences t ON t.relationship_id = r.id AND t.role = 1;
