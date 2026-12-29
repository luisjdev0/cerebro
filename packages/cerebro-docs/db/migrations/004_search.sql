-- Search that ignores accents and Spanish inflections ("restauracion" finds the accented word,
-- "respaldos" finds "respaldo"). See packages/cerebro-docs/evals/RESULTS.md for the numbers.
--
-- `unaccent` is a contrib extension shipped with the postgres images, and a "trusted" one (no
-- superuser needed). Installed in `public` so it is not tied to this service's schema.
CREATE EXTENSION IF NOT EXISTS unaccent WITH SCHEMA public;

-- Word tokens go through unaccent and then the Spanish snowball stemmer (which also drops
-- Spanish stopwords). Numbers, URLs, e-mail addresses and file names stay as in 'simple'.
-- A text search configuration, unlike an unaccent() call, is allowed in a generated column.
CREATE TEXT SEARCH CONFIGURATION cerebro_docs.search (COPY = pg_catalog.simple);
ALTER TEXT SEARCH CONFIGURATION cerebro_docs.search
    ALTER MAPPING FOR asciiword, asciihword, hword_asciipart, word, hword, hword_part
    WITH public.unaccent, pg_catalog.spanish_stem;

-- Recomputes the vector of every existing document (rewrites the table once). Dropping the
-- column also drops its index.
ALTER TABLE documents DROP COLUMN search_vector;
ALTER TABLE documents ADD COLUMN search_vector TSVECTOR
    GENERATED ALWAYS AS (to_tsvector('cerebro_docs.search', title || ' ' || content)) STORED;
CREATE INDEX documents_search_vector_idx ON documents USING gin (search_vector);
