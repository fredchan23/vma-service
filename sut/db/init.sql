-- Video Motion Analytics SUT: database bootstrap.
-- Runs once, as the admin user, when the Postgres container initialises an empty data directory.
--
-- One database, one schema per service, one role per schema (REQ-STORE-05):
--   analytics.jobs  written only by analytics_rw
--   store.events    written only by store_rw
--   test_ro         read-only access to both, used by the SQL validation tests
--
-- The passwords below are fixed development values for a local test fixture, not secrets.
-- There is deliberately no foreign key from store.events to analytics.jobs: the services are
-- separate owners of their own tables and the event store must not depend on the jobs table.

CREATE SCHEMA analytics;
CREATE SCHEMA store;

-- Nothing is shared through the default public schema.
REVOKE ALL ON SCHEMA public FROM PUBLIC;

CREATE ROLE analytics_rw LOGIN PASSWORD 'analytics_rw_dev';
CREATE ROLE store_rw LOGIN PASSWORD 'store_rw_dev';
CREATE ROLE test_ro LOGIN PASSWORD 'test_ro_dev';

-- ---------------------------------------------------------------------------
-- analytics.jobs (owned by the analytics service)
-- ---------------------------------------------------------------------------
CREATE TABLE analytics.jobs (
    id                uuid PRIMARY KEY,
    filename          text             NOT NULL,
    status            text             NOT NULL
                          CHECK (status IN ('queued', 'processing', 'done', 'failed')),
    sensitivity       text             NOT NULL
                          CHECK (sensitivity IN ('low', 'medium', 'high')),
    fps               double precision,
    width             integer,
    height            integer,
    frames_processed  integer          NOT NULL DEFAULT 0 CHECK (frames_processed >= 0),
    frame_count       integer,  -- container header's claim; only the results page's progress bar reads it
    failure_code      text,
    created_at        timestamptz      NOT NULL DEFAULT now(),
    finished_at       timestamptz
);

-- ---------------------------------------------------------------------------
-- store.events (owned by the event store)
-- ---------------------------------------------------------------------------
CREATE TABLE store.events (
    event_id     uuid PRIMARY KEY,
    job_id       uuid        NOT NULL,
    event_type   text        NOT NULL DEFAULT 'motion' CHECK (event_type = 'motion'),
    start_frame  integer     NOT NULL CHECK (start_frame >= 0),
    end_frame    integer     NOT NULL,
    start_ms     integer     NOT NULL CHECK (start_ms >= 0),
    end_ms       integer     NOT NULL,
    bbox_x       integer     NOT NULL,
    bbox_y       integer     NOT NULL,
    bbox_w       integer     NOT NULL CHECK (bbox_w > 0),
    bbox_h       integer     NOT NULL CHECK (bbox_h > 0),
    created_at   timestamptz NOT NULL DEFAULT now(),
    CHECK (start_frame <= end_frame),
    CHECK (start_ms <= end_ms)
);

CREATE INDEX events_job_id_idx ON store.events (job_id);

-- ---------------------------------------------------------------------------
-- Privileges (least privilege; each service writes only its own table)
-- ---------------------------------------------------------------------------
GRANT USAGE ON SCHEMA analytics TO analytics_rw, test_ro;
GRANT USAGE ON SCHEMA store     TO store_rw, test_ro;

-- The sweep and status updates need UPDATE; nothing deletes jobs.
GRANT SELECT, INSERT, UPDATE ON analytics.jobs TO analytics_rw;
-- Events are insert-only (idempotent via ON CONFLICT DO NOTHING) and readable.
GRANT SELECT, INSERT         ON store.events   TO store_rw;

GRANT SELECT ON analytics.jobs TO test_ro;
GRANT SELECT ON store.events   TO test_ro;
