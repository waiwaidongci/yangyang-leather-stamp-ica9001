-- Blind-batch model selection, late hide-cut provenance and reprint issuance.
--
-- One shared sequence orders every confirmation (seal or reveal) so a seal
-- racing a reveal is judged by which one confirmed first.
CREATE SEQUENCE blind_confirmation_seq AS bigint START WITH 1;

CREATE TABLE blind_batches (
    id uuid PRIMARY KEY,
    name text NOT NULL UNIQUE,
    dataset_id uuid NOT NULL REFERENCES datasets(id),
    created_by uuid REFERENCES users(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    revealed_at timestamptz,
    revealed_by uuid REFERENCES users(id),
    reveal_seq bigint,
    CHECK ((revealed_at IS NULL) = (revealed_by IS NULL)),
    CHECK ((revealed_at IS NULL) = (reveal_seq IS NULL))
);

CREATE TABLE blind_seals (
    id uuid PRIMARY KEY,
    batch_id uuid NOT NULL REFERENCES blind_batches(id),
    run_id uuid NOT NULL REFERENCES runs(id),
    gain double precision NOT NULL,
    metrics jsonb NOT NULL,
    confirm_seq bigint NOT NULL,
    confirmed_at timestamptz NOT NULL DEFAULT now(),
    disqualified_at timestamptz,
    disqualification text,
    UNIQUE (batch_id, run_id),
    CHECK ((disqualified_at IS NULL) = (disqualification IS NULL))
);
CREATE INDEX blind_seals_field ON blind_seals (batch_id, confirm_seq);

-- A late cut record states the hide a coupon was actually cut from.
CREATE TABLE coupon_cuts (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    dataset_id uuid NOT NULL REFERENCES datasets(id),
    coupon_id text NOT NULL,
    hide_lot text NOT NULL,
    recorded_by uuid REFERENCES users(id),
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX coupon_cuts_latest ON coupon_cuts (dataset_id, coupon_id, id DESC);

-- Issuance snapshots the model in force at claim time.
CREATE TABLE blind_issues (
    id uuid PRIMARY KEY,
    batch_id uuid NOT NULL REFERENCES blind_batches(id),
    seal_id uuid NOT NULL REFERENCES blind_seals(id),
    run_id uuid NOT NULL REFERENCES runs(id),
    capacity integer NOT NULL CHECK (capacity BETWEEN 0 AND 500),
    selection jsonb NOT NULL,
    plan jsonb NOT NULL,
    created_by uuid REFERENCES users(id),
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX blind_issues_batch ON blind_issues (batch_id, created_at DESC, id DESC);
