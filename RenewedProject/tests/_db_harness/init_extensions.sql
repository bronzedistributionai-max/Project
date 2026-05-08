-- tests/_db_harness/init_extensions.sql
--
-- PostgreSQL 16 extension setup for test harness.
-- Loaded automatically by `postgres:16-alpine` from `/docker-entrypoint-initdb.d/`.
--
-- Source-of-Truth:
-- - `decisions/baseline/A2_postgresql.md` line 47: pg_trgm — substring search على Arabic + English.
-- - `decisions/baseline/A2_postgresql.md` line 48: pgcrypto — UUID/cryptographic ops إن لَزِمَ.
-- - `02_database/future/00_*.md §9.2`: "pg_trgm extension + GIN index على searchable fields".
--
-- This script runs ONCE at first container start (per postgres:16-alpine docs).

-- ── pg_trgm extension (substring search support) ─────────────────────────
-- Required for Arabic + English substring search via GIN indexes.
-- Available in PostgreSQL 9.6+ (per A2 line 31).
CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- ── pgcrypto extension (UUID + cryptographic helpers) ────────────────────
-- Available in PostgreSQL 9.x+.
-- Used by application for UUID generation if needed (server-side gen_random_uuid()).
CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- Verify extensions installed.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'pg_trgm') THEN
        RAISE EXCEPTION 'pg_trgm extension failed to install';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'pgcrypto') THEN
        RAISE EXCEPTION 'pgcrypto extension failed to install';
    END IF;
    RAISE NOTICE 'Extensions installed: pg_trgm, pgcrypto';
END $$;
