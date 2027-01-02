-- Accent-insensitive search of runs (`GET /runs?q=`). `unaccent` is a contrib extension shipped with
-- the postgres images and a "trusted" one; cerebro-docs creates the same one in `public`.
CREATE EXTENSION IF NOT EXISTS unaccent WITH SCHEMA public;
