"""Storage for blind batches, sealed models, late cuts and reprint issuance."""
from uuid import uuid4

from psycopg.types.json import Jsonb

from src.errors import Problem


BATCH_SUMMARY = "id, name, dataset_id, created_by, created_at, revealed_at, revealed_by, reveal_seq"
SEAL_SUMMARY = "id, batch_id, run_id, gain, metrics, confirm_seq, confirmed_at, disqualified_at, disqualification"


def insert_batch(conn, name, dataset_id, actor_id):
    created = conn.execute(
        f"INSERT INTO blind_batches(id,name,dataset_id,created_by) VALUES (%s,%s,%s,%s) "
        f"ON CONFLICT(name) DO NOTHING RETURNING {BATCH_SUMMARY}",
        (uuid4(), name, dataset_id, actor_id),
    ).fetchone()
    if created is not None:
        return created, True
    existing = conn.execute(f"SELECT {BATCH_SUMMARY} FROM blind_batches WHERE name=%s", (name,)).fetchone()
    return existing, existing["dataset_id"] == dataset_id


def retrieve_batch(conn, batch_id, *, lock=False):
    statement = "SELECT * FROM blind_batches WHERE id=%s"
    if lock:
        statement += " FOR UPDATE"
    record = conn.execute(statement, (batch_id,)).fetchone()
    if record is None:
        raise Problem(404, "blind_batch_missing", "Blind coupon batch was not found.")
    return record


def latest_batches(conn, limit, offset):
    return conn.execute(
        f"SELECT {BATCH_SUMMARY} FROM blind_batches ORDER BY created_at DESC, id DESC LIMIT %s OFFSET %s",
        (limit, offset),
    ).fetchall()


def next_confirmation(conn):
    return conn.execute("SELECT nextval('blind_confirmation_seq') AS value").fetchone()["value"]


def reveal_batch(conn, batch_id, actor_id, sequence):
    conn.execute(
        "UPDATE blind_batches SET revealed_at=now(), revealed_by=%s, reveal_seq=%s WHERE id=%s",
        (actor_id, sequence, batch_id),
    )


def insert_seal(conn, batch_id, run_id, gain, metrics, confirm_seq, disqualification=None):
    return conn.execute(
        f"""INSERT INTO blind_seals(id,batch_id,run_id,gain,metrics,confirm_seq,disqualified_at,disqualification)
        VALUES (%s,%s,%s,%s,%s,%s,CASE WHEN %s::text IS NULL THEN NULL ELSE now() END,%s)
        RETURNING {SEAL_SUMMARY}""",
        (uuid4(), batch_id, run_id, gain, Jsonb(metrics), confirm_seq, disqualification, disqualification),
    ).fetchone()


def seal_by_run(conn, batch_id, run_id):
    return conn.execute(
        f"SELECT {SEAL_SUMMARY} FROM blind_seals WHERE batch_id=%s AND run_id=%s",
        (batch_id, run_id),
    ).fetchone()


def list_seals(conn, batch_id):
    return conn.execute(
        f"SELECT {SEAL_SUMMARY} FROM blind_seals WHERE batch_id=%s ORDER BY confirm_seq",
        (batch_id,),
    ).fetchall()


def seal_by_id(conn, seal_id):
    return conn.execute(f"SELECT {SEAL_SUMMARY} FROM blind_seals WHERE id=%s", (seal_id,)).fetchone()


def disqualify(conn, seal_id, reason):
    conn.execute(
        "UPDATE blind_seals SET disqualified_at=now(), disqualification=%s "
        "WHERE id=%s AND disqualified_at IS NULL",
        (reason[:300], seal_id),
    )


def insert_cut(conn, dataset_id, coupon_id, hide_lot, actor_id):
    return conn.execute(
        """INSERT INTO coupon_cuts(dataset_id,coupon_id,hide_lot,recorded_by)
        VALUES (%s,%s,%s,%s) RETURNING id, dataset_id, coupon_id, hide_lot, recorded_at""",
        (dataset_id, coupon_id, hide_lot, actor_id),
    ).fetchone()


def leaking_cuts(conn, dataset_id, coupon_ids, blind_lots):
    return conn.execute(
        "SELECT id, coupon_id, hide_lot FROM coupon_cuts WHERE dataset_id=%s "
        "AND coupon_id = ANY(%s) AND hide_lot = ANY(%s) ORDER BY id",
        (dataset_id, list(coupon_ids), list(blind_lots)),
    ).fetchall()


def insert_issue(conn, batch_id, seal_id, run_id, capacity, selection_payload, plan_payload, actor_id):
    return conn.execute(
        """INSERT INTO blind_issues(id,batch_id,seal_id,run_id,capacity,selection,plan,created_by)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
        RETURNING id, batch_id, seal_id, run_id, capacity, selection, plan, created_at""",
        (uuid4(), batch_id, seal_id, run_id, capacity, Jsonb(selection_payload), Jsonb(plan_payload), actor_id),
    ).fetchone()


def list_issues(conn, batch_id, limit, offset):
    return conn.execute(
        """SELECT i.id, i.batch_id, i.seal_id, i.run_id, i.capacity, i.selection, i.plan,
            i.created_at, u.username AS issued_by
        FROM blind_issues i LEFT JOIN users u ON u.id=i.created_by
        WHERE i.batch_id=%s ORDER BY i.created_at DESC, i.id DESC LIMIT %s OFFSET %s""",
        (batch_id, limit, offset),
    ).fetchall()
