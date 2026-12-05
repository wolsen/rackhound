-- rackhound catalog schema.
--
-- Written once by `python -m rackhound.build` (see ADR-0019) and opened
-- read-only at run time. Secrets are never stored here (ADR-0015).

PRAGMA user_version = 4;

CREATE TABLE meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- One row per catalog build. The profile, filters and counts make a build
-- auditable and reproducible (ADR-0013).
CREATE TABLE build_run (
    id           INTEGER PRIMARY KEY,
    started_at   TEXT NOT NULL,
    finished_at  TEXT,
    profile      TEXT NOT NULL,
    base_url     TEXT NOT NULL,
    filters_json TEXT NOT NULL,
    counts_json  TEXT,
    error        TEXT
);

-- Provenance for every imported fact set. `sha256` is the content hash of the
-- input (a ledger file or a canonical JSON encoding of an API page).
CREATE TABLE source_bundle (
    id                 INTEGER PRIMARY KEY,
    kind               TEXT NOT NULL,
    source             TEXT NOT NULL,
    sha256             TEXT,
    generated_at       TEXT,
    host               TEXT,
    record_counts_json TEXT,
    ingested_at        TEXT NOT NULL,
    superseded_by      INTEGER REFERENCES source_bundle(id)
);

-- Location tree. Names repeat across datacentres, so identity is the path
-- (kind, name, parent) rather than the name alone (ADR-0010).
CREATE TABLE location (
    id        INTEGER PRIMARY KEY,
    name      TEXT NOT NULL,
    kind      TEXT NOT NULL DEFAULT 'unknown'
              CHECK (kind IN ('site','datacentre','room','rack','frame','shelf','unit','unknown')),
    parent_id INTEGER REFERENCES location(id) ON DELETE CASCADE,
    UNIQUE (kind, name, parent_id)
);

CREATE TABLE machine (
    canonical_id        TEXT PRIMARY KEY,
    label               TEXT,
    -- Testflinger's device ID. Often a hostname, sometimes the canonical ID.
    device_id           TEXT,
    make                TEXT,
    model               TEXT,
    arch_raw            TEXT,
    arch_canonical      TEXT,
    category            TEXT,
    state               TEXT,
    ownership           TEXT,
    is_confidential     INTEGER NOT NULL DEFAULT 0,
    -- Filter-authoritative memory (bytes). NULL means unknown, never 0.
    memory_total_bytes  INTEGER,
    memory_max_bytes    INTEGER,
    cpu_model           TEXT,
    cpu_threads         INTEGER,
    cpu_cores           INTEGER,
    location_id         INTEGER REFERENCES location(id),
    source              TEXT NOT NULL DEFAULT 'c3',
    first_seen_at       TEXT NOT NULL,
    last_seen_at        TEXT NOT NULL,
    stale               INTEGER NOT NULL DEFAULT 0,
    CHECK (memory_total_bytes IS NULL OR memory_total_bytes > 0),
    CHECK (cpu_threads IS NULL OR cpu_threads > 0)
);

CREATE INDEX machine_filter_idx  ON machine(category, cpu_threads, memory_total_bytes);
CREATE INDEX machine_arch_idx    ON machine(arch_canonical);
CREATE INDEX machine_location_idx ON machine(location_id);
CREATE INDEX machine_model_idx   ON machine(make, model);

-- Each source's own identifier for a machine, so a machine without a usable
-- canonical_id can still be matched (ADR-0008).
CREATE TABLE machine_source_id (
    machine_id TEXT NOT NULL REFERENCES machine(canonical_id) ON DELETE CASCADE,
    source     TEXT NOT NULL,
    key        TEXT NOT NULL,
    url        TEXT,
    PRIMARY KEY (machine_id, source)
);

CREATE TABLE placement (
    id           INTEGER PRIMARY KEY,
    machine_id   TEXT NOT NULL REFERENCES machine(canonical_id) ON DELETE CASCADE,
    location_id  INTEGER REFERENCES location(id),
    datacentre   TEXT,
    rack         TEXT,
    frame        TEXT,
    shelf        TEXT,
    slot         TEXT,
    pdu_make     TEXT,
    pdu_ip       TEXT,
    outlet       TEXT,
    switch_make  TEXT,
    switch_ip    TEXT,
    switch_port  TEXT,
    as_of        TEXT,
    source       TEXT NOT NULL,
    bundle_id    INTEGER REFERENCES source_bundle(id)
);
CREATE INDEX placement_machine_idx ON placement(machine_id);
CREATE INDEX placement_location_idx ON placement(location_id);

-- A device model is shared by every machine that contains it (ADR-0011).
-- `media` and `bus` are independent facts.
CREATE TABLE device_model (
    id             INTEGER PRIMARY KEY,
    normalized_key TEXT NOT NULL UNIQUE,
    category       TEXT NOT NULL,
    subsystem      TEXT,
    bus            TEXT,
    media          TEXT NOT NULL DEFAULT 'unknown'
                   CHECK (media IN ('nvme','ssd','rotational','hybrid','persistent-memory','unknown')),
    vendor         TEXT,
    model          TEXT,
    form_factor    TEXT,
    -- Lowercased vendor+model with separators removed, for device searches.
    search_key     TEXT
);
CREATE INDEX device_model_census_idx ON device_model(category, media, vendor, model);

CREATE TABLE device_instance (
    id                   INTEGER PRIMARY KEY,
    machine_id           TEXT NOT NULL REFERENCES machine(canonical_id) ON DELETE CASCADE,
    device_model_id      INTEGER NOT NULL REFERENCES device_model(id),
    bundle_id            INTEGER REFERENCES source_bundle(id),
    count                INTEGER NOT NULL DEFAULT 1 CHECK (count > 0),
    size_bytes           INTEGER,
    rotational           INTEGER CHECK (rotational IN (0, 1) OR rotational IS NULL),
    serial               TEXT,
    firmware             TEXT,
    identifier           TEXT,
    subsystem_identifier TEXT,
    notes                TEXT,
    as_of                TEXT,
    source               TEXT NOT NULL,
    UNIQUE (machine_id, device_model_id, identifier, source)
);
CREATE INDEX device_instance_machine_idx ON device_instance(machine_id);
CREATE INDEX device_instance_model_idx   ON device_instance(device_model_id);

-- Installed DIMM layout, from the report's DMI records (ADR-0012).
CREATE TABLE memory_module (
    id           INTEGER PRIMARY KEY,
    machine_id   TEXT NOT NULL REFERENCES machine(canonical_id) ON DELETE CASCADE,
    locator      TEXT,
    bank_locator TEXT,
    size_bytes   INTEGER,
    speed_mts    INTEGER,
    part_number  TEXT,
    rank         INTEGER,
    form_factor  TEXT,
    bundle_id    INTEGER REFERENCES source_bundle(id),
    as_of        TEXT,
    source       TEXT NOT NULL
);
CREATE INDEX memory_module_machine_idx ON memory_module(machine_id);

CREATE TABLE network_port (
    id               INTEGER PRIMARY KEY,
    machine_id       TEXT NOT NULL REFERENCES machine(canonical_id) ON DELETE CASCADE,
    name             TEXT,
    hardware_address TEXT,
    port_type        TEXT,
    speed            INTEGER,
    use              TEXT,
    switch_make      TEXT,
    switch_ip        TEXT,
    switch_port      TEXT,
    outlet           TEXT,
    location_id      INTEGER REFERENCES location(id),
    as_of            TEXT,
    source           TEXT NOT NULL,
    bundle_id        INTEGER REFERENCES source_bundle(id)
);
CREATE INDEX network_port_machine_idx ON network_port(machine_id);

-- Relationship kinds are data, not an enum (ADR-0009).
CREATE TABLE link_kind (
    key         TEXT PRIMARY KEY,
    label       TEXT NOT NULL,
    inverse_key TEXT,
    symmetric   INTEGER NOT NULL DEFAULT 0 CHECK (symmetric IN (0, 1))
);

CREATE TABLE machine_link (
    id                  INTEGER PRIMARY KEY,
    machine_id          TEXT NOT NULL REFERENCES machine(canonical_id) ON DELETE CASCADE,
    related_machine_id  TEXT,
    kind                TEXT NOT NULL REFERENCES link_kind(key),
    directed            INTEGER NOT NULL DEFAULT 1 CHECK (directed IN (0, 1)),
    notes               TEXT,
    as_of               TEXT,
    source              TEXT NOT NULL,
    bundle_id           INTEGER REFERENCES source_bundle(id),
    UNIQUE (machine_id, related_machine_id, kind, source)
);
CREATE INDEX machine_link_machine_idx ON machine_link(machine_id);
CREATE INDEX machine_link_related_idx ON machine_link(related_machine_id);

-- The unmodified JSON, retained so the relational view can be re-derived
-- without another request (ADR-0008). Never exported (ADR-0015).
CREATE TABLE source_record (
    id          INTEGER PRIMARY KEY,
    bundle_id   INTEGER REFERENCES source_bundle(id),
    entity      TEXT NOT NULL,
    key         TEXT NOT NULL,
    raw         TEXT NOT NULL,
    ingested_at TEXT NOT NULL
);
CREATE INDEX source_record_key_idx ON source_record(entity, key);

-- Reachability facts from a local scan, never inferred from a switch port.
CREATE TABLE connectivity_check (
    id          INTEGER PRIMARY KEY,
    machine_id  TEXT NOT NULL REFERENCES machine(canonical_id) ON DELETE CASCADE,
    target      TEXT NOT NULL,
    ok          INTEGER NOT NULL CHECK (ok IN (0, 1)),
    method      TEXT,
    latency_ms  REAL,
    detail      TEXT,
    as_of       TEXT,
    source      TEXT NOT NULL,
    bundle_id   INTEGER REFERENCES source_bundle(id)
);
CREATE INDEX connectivity_machine_idx ON connectivity_check(machine_id);
CREATE INDEX connectivity_target_idx ON connectivity_check(target, ok);

-- Data-quality findings surfaced by `rackhound status`.
CREATE TABLE data_issue (
    id          INTEGER PRIMARY KEY,
    kind        TEXT NOT NULL,
    machine_id  TEXT,
    detail      TEXT NOT NULL,
    detected_at TEXT NOT NULL
);
CREATE INDEX data_issue_kind_idx ON data_issue(kind);

-- Full-text search over the human-facing identifiers (ADR-0014).
CREATE VIRTUAL TABLE machine_fts USING fts5(
    canonical_id UNINDEXED,
    make,
    model,
    label,
    device_id,
    devices,
    tokenize = 'unicode61'
);

INSERT INTO link_kind (key, label, inverse_key, symmetric) VALUES
    ('hosts',             'Hosts',              'hosted_by',   0),
    ('hosted_by',         'Hosted by',          'hosts',       0),
    ('supported_by',      'Supported by',       'supports',    0),
    ('supports',          'Supports',           'supported_by',0),
    ('peer_of',           'Peer of',            NULL,          1),
    ('in_chassis',        'In chassis',         'contains',    0),
    ('contains',          'Contains',           'in_chassis',  0),
    ('cluster_peer',      'Cluster peer',       NULL,          1),
    ('cabled_to',         'Cabled to',          NULL,          1),
    ('spare_of',          'Spare of',           NULL,          0),
    ('replacement_of',    'Replacement of',     NULL,          0),
    ('same_platform',     'Same platform',      NULL,          1),
    ('related',           'Related',            NULL,          1);
