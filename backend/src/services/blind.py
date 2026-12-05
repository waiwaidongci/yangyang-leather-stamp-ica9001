"""Whole blind-batch model selection, late cuts and reprint issuance.

Confirmation order is global: sealing and revealing both take a number from
``blind_confirmation_seq`` while the batch row is locked, so a model whose seal
confirms after the first reveal is not part of the competing field.  The field
keeps the gain each model earned on the whole blind batch; a late hide-cut
record can only remove a model, never re-score the survivors.
"""
import hashlib
import json

from src.database import pool
from src.domain import handoff, separation, selection
from src.domain.contract import BLIND_RULE, Parameters, normalize
from src.enums import RunState
from src.errors import Problem
from src.models import audit, blind, datasets, runs


def _sha256(rows):
    return hashlib.sha256(
        json.dumps(rows, sort_keys=True, separators=(",", ":"), allow_nan=False).encode(),
    ).hexdigest()


def _lots(rows):
    return {row["hide_lot"] for row in rows}


def _dataset_rows(conn, dataset_id, code, detail):
    record = datasets.retrieve(conn, dataset_id)
    if record is None:
        raise Problem(404, code, detail)
    return record["rows"]


def _blind_rows(conn, batch):
    return _dataset_rows(conn, batch["dataset_id"], "dataset_missing", "Blind coupon batch observations were not found.")


def _fitting_rows(conn, run):
    return _dataset_rows(conn, run["dataset_id"], "dataset_missing", "Fitting coupon observations were not found.")


def _check_disjoint(dataset_rows, blind_rows):
    """The fitting batch and the blind batch must be distinct coupons on distinct hides."""
    if {row["id"] for row in dataset_rows} & {row["id"] for row in blind_rows}:
        raise Problem(422, "coupon_overlap", "Fitting and blind coupons must be distinct coupons.")
    if _lots(dataset_rows) & _lots(blind_rows):
        raise Problem(422, "hide_lots_overlap", "Fitting and blind coupons must be cut from separate hides.")


def _leaking_cuts(conn, run, blind_lots):
    """Late cuts proving this model's fitting batch came from blind hides."""
    return blind.leaking_cuts(
        conn, run["dataset_id"], [row["id"] for row in _fitting_rows(conn, run)], blind_lots,
    )


def _used_blind_hide(conn, run, dataset_id, coupon_id):
    """Whether this coupon belongs to that model's fitting batch."""
    if run["dataset_id"] != dataset_id:
        return False
    return coupon_id in {row["id"] for row in _fitting_rows(conn, run)}


def register(name, rows, actor_id):
    rows = normalize(rows)
    checksum = _sha256(rows)
    with pool.connection() as conn:
        item, created = datasets.insert(conn, name, checksum, rows, actor_id)
        if item["checksum"] != checksum:
            raise Problem(409, "blind_batch_conflict", "That blind batch name already identifies other coupons.")
        batch, same_dataset = blind.insert_batch(conn, name, item["id"], actor_id)
        if not same_dataset:
            raise Problem(409, "blind_batch_conflict", "That blind batch name is already registered.")
        if created:
            audit.record(conn, actor_id, "blind.registered", batch["id"], {"rows": len(rows), "checksum": checksum})
    return batch


def batches(limit, offset):
    with pool.connection() as conn:
        return blind.latest_batches(conn, limit, offset)


def _state(conn, batch):
    seals = blind.list_seals(conn, batch["id"])
    result = selection.decide(seals)
    if batch["revealed_at"] is None:
        result["state"] = "sealed"
    result["revealed_at"] = batch["revealed_at"]
    result["reveal_seq"] = batch["reveal_seq"]
    result["seal_ids"] = [seal["id"] for seal in seals]
    result["seals"] = [
        {
            "seal_id": seal["id"], "run_id": seal["run_id"], "gain": seal["gain"],
            "metrics": seal["metrics"], "confirm_seq": seal["confirm_seq"],
            "confirmed_at": seal["confirmed_at"], "disqualified_at": seal["disqualified_at"],
            "disqualification": seal["disqualification"],
        } for seal in seals
    ]
    return result


def selection_detail(batch_id):
    with pool.connection() as conn:
        return _state(conn, blind.retrieve_batch(conn, batch_id))


def reveal(batch_id, actor_id):
    with pool.connection() as conn:
        batch = blind.retrieve_batch(conn, batch_id, lock=True)
        if batch["revealed_at"] is not None:
            raise Problem(409, "blind_already_revealed", "This blind batch was already revealed.")
        sequence = blind.next_confirmation(conn)
        blind.reveal_batch(conn, batch_id, actor_id, sequence)
        audit.record(conn, actor_id, "blind.revealed", batch_id, {"confirm_seq": sequence})
        return _state(conn, blind.retrieve_batch(conn, batch_id))


def seal(batch_id, run_id, actor_id):
    with pool.connection() as conn:
        batch = blind.retrieve_batch(conn, batch_id, lock=True)
        if batch["revealed_at"] is not None:
            raise Problem(409, "blind_already_revealed", "A revealed blind batch accepts no new models.")
        run = runs.require_run(conn, run_id)
        if run["created_by"] != actor_id:
            raise Problem(403, "forbidden", "Only the analyst who submitted the run may seal it.")
        if run["state"] != RunState.SUCCEEDED:
            raise Problem(409, "run_not_complete", "Only a succeeded run can be sealed as a model.")
        if blind.seal_by_run(conn, batch_id, run_id) is not None:
            raise Problem(409, "seal_duplicate", "This run is already sealed against this blind batch.")
        dataset_rows = _fitting_rows(conn, run)
        blind_rows = _blind_rows(conn, batch)
        if _sha256(dataset_rows) != run["report"]["dataset_sha256"]:
            raise Problem(409, "fitting_rows_mismatch", "The run was not fitted on these coupons.")
        _check_disjoint(dataset_rows, blind_rows)
        confirm_seq = blind.next_confirmation(conn)
        try:
            metrics = separation.blind_gain(dataset_rows, blind_rows)
        except ValueError as error:
            raise Problem(422, "blind_score_failed", str(error)) from None
        leak = _leaking_cuts(conn, run, _lots(blind_rows))
        disqualification = (
            "A late cut record shows a fitting coupon came from a blind hide." if leak else None
        )
        record = blind.insert_seal(
            conn, batch_id, run_id, metrics["blind_separation_gain"], metrics, confirm_seq, disqualification,
        )
        audit.record(conn, actor_id, "blind.sealed", record["id"], {
            "batch_id": str(batch_id), "run_id": str(run_id),
            "gain": metrics["blind_separation_gain"], "confirm_seq": record["confirm_seq"],
            "disqualified": disqualification is not None,
        })
        if disqualification is not None:
            audit.record(conn, actor_id, "blind.disqualified", record["id"], {
                "cuts": [dict(row) for row in leak], "reason": disqualification,
            })
        return record


def record_cut(dataset_id, coupon_id, hide_lot, actor_id):
    """Register a late hide-cut record and re-judge the competing field.

    A model is disqualified when one of its fitting coupons is the coupon on
    the record and ``hide_lot`` is a hide the blind batch was cut from.  This
    applies to seals confirmed before the reveal as well as after it, because a
    disqualified seal must never enter the field.  Survivors are re-judged on
    their original scores, so the runner-up is backfilled; a revealed blind
    batch never accepts a new model.
    """
    with pool.connection() as conn:
        record = blind.insert_cut(conn, dataset_id, coupon_id, hide_lot, actor_id)
        consequences = []
        for batch in conn.execute(
            "SELECT * FROM blind_batches ORDER BY created_at, id FOR UPDATE",
        ).fetchall():
            blind_rows = _blind_rows(conn, batch)
            if hide_lot not in _lots(blind_rows):
                continue
            field = blind.list_seals(conn, batch["id"])
            before = selection.decide(field)
            affected = []
            for seal in field:
                if seal["disqualified_at"] is not None:
                    continue
                run = runs.require_run(conn, seal["run_id"])
                if not _used_blind_hide(conn, run, dataset_id, coupon_id):
                    continue
                blind.disqualify(
                    conn, seal["id"],
                    "A late cut record shows a fitting coupon came from a blind hide.",
                )
                affected.append(str(seal["id"]))
            if not affected:
                continue
            after = selection.decide(blind.list_seals(conn, batch["id"]))
            consequences.append({
                "batch_id": str(batch["id"]), "revealed": batch["revealed_at"] is not None,
                "affected_seal_ids": affected, "before": before, "after": after,
            })
            audit.record(conn, actor_id, "blind.cut_recorded", batch["id"], {
                "dataset_id": str(dataset_id), "coupon_id": coupon_id, "hide_lot": hide_lot,
                "affected_seal_ids": affected, "before": before, "after": after,
            })
        audit.record(conn, actor_id, "cut.recorded", dataset_id, {
            "coupon_id": coupon_id, "hide_lot": hide_lot, "affected": len(consequences),
        })
    return {"cut": record, "consequences": consequences}


def _current_selection(conn, batch):
    state = _state(conn, batch)
    if state["state"] == "deferred":
        raise Problem(409, "selection_deferred", "The top blind gain is tied. Selection is deferred.")
    if state["state"] != "selected":
        raise Problem(409, "selection_missing", "No sealed model meets the blind separation gate.")
    return state, blind.seal_by_id(conn, state["seal_id"])


def issue(batch_id, capacity, actor_id):
    with pool.connection() as conn:
        batch = blind.retrieve_batch(conn, batch_id, lock=True)
        if batch["revealed_at"] is None:
            raise Problem(409, "blind_not_revealed", "Reveal the blind batch before issuing reprints.")
        state, seal = _current_selection(conn, batch)
        run = runs.require_run(conn, seal["run_id"])
        dataset_rows = _fitting_rows(conn, run)
        blind_rows = _blind_rows(conn, batch)
        _check_disjoint(dataset_rows, blind_rows)
        parameters = Parameters.model_validate(run["parameters"])
        try:
            records = separation.record_blind_for_run(dataset_rows, blind_rows, parameters.review_quantile)
        except ValueError as error:
            raise Problem(422, "blind_score_failed", str(error)) from None
        plan = handoff.plan(records, capacity)
        snapshot = {
            "state": state["state"], "seal_id": str(seal["id"]), "run_id": str(seal["run_id"]),
            "gain": seal["gain"], "metrics": dict(seal["metrics"]),
            "confirmed_at": seal["confirmed_at"].isoformat(),
        }
        item = blind.insert_issue(conn, batch_id, seal["id"], seal["run_id"], capacity, snapshot, plan, actor_id)
        audit.record(conn, actor_id, "blind.issued", item["id"], {
            "batch_id": str(batch_id), "seal_id": str(seal["id"]), "run_id": str(seal["run_id"]),
            "capacity": capacity,
        })
    return {
        **plan, "capacity": capacity, "batch_id": batch_id, "issue_id": item["id"],
        "seal_id": seal["id"], "run_id": seal["run_id"],
        "model": {"run_id": seal["run_id"], "seal_id": seal["id"], "gain": seal["gain"], "metrics": seal["metrics"]},
        "selection": state, "action": BLIND_RULE["success_action"],
    }


def issues(batch_id, limit, offset):
    with pool.connection() as conn:
        blind.retrieve_batch(conn, batch_id)
        return blind.list_issues(conn, batch_id, limit, offset)
