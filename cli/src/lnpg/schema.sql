CREATE TABLE elements (
 id BIGINT PRIMARY KEY, kind VARCHAR NOT NULL CHECK(kind IN ('N','E')),
 external_id VARCHAR NOT NULL, UNIQUE(kind,external_id)
);
CREATE TABLE edges (
 id BIGINT PRIMARY KEY REFERENCES elements(id),
 source BIGINT NOT NULL REFERENCES elements(id),
 target BIGINT NOT NULL REFERENCES elements(id), asserted BOOLEAN NOT NULL
);
CREATE TABLE labels (
 element_id BIGINT NOT NULL REFERENCES elements(id), label VARCHAR NOT NULL,
 PRIMARY KEY(element_id,label)
);
CREATE TABLE properties (
 element_id BIGINT NOT NULL REFERENCES elements(id), key VARCHAR NOT NULL,
 value_json VARCHAR NOT NULL CHECK(json_valid(value_json)), PRIMARY KEY(element_id,key)
);
