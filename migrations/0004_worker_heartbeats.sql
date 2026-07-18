-- Observable liveness for the independently supervised worker daemon.

CREATE TABLE worker_heartbeats (
    worker_id    text PRIMARY KEY,
    last_seen_at timestamptz NOT NULL,
    queue        text,
    note         text,
    updated_at   timestamptz DEFAULT now()
);

COMMENT ON TABLE worker_heartbeats IS
    'Application-level worker liveness. systemd owns recovery; this table only '
    'makes running, idle, stopped, and stale workers observable.';
