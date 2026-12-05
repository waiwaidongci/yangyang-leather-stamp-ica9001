"""Create the three local accounts and deterministic observations once."""
import json

from src.config import settings
from src.database import pool
from src.domain.contract import SAMPLE_FILE
from src.domain.fixture import sample_rows
from src.enums import Role
from src.models import blind, datasets, users
from src.schemas.datasets import DatasetInput
from src.security import password_digest
from src.services.datasets import prepare


BLIND_FILE = "qiyu-leather-relief-R31-blind.csv"
FITTING_FILE = "qiyu-leather-relief-R31-fitting.csv"
BLIND_LOTS = {"QY-07", "QY-08"}


def split_rows(rows):
    """Blind coupons are cut from hides the fitting batch never uses."""
    blind_rows = [
        dict(row, id=f"qy-blind-{index + 1:03d}")
        for index, row in enumerate(rows) if row["hide_lot"] in BLIND_LOTS
    ]
    fitting_rows = [row for row in rows if row["hide_lot"] not in BLIND_LOTS]
    return fitting_rows, blind_rows


def seed():
    if len(settings.demo_password) < 12:
        raise RuntimeError("Set DEMO_PASSWORD before seeding.")
    rows, checksum = prepare(DatasetInput(name=SAMPLE_FILE, rows=sample_rows()))
    fitting_rows, blind_rows = split_rows(rows)
    prepared_fitting, fitting_checksum = prepare(DatasetInput(name=FITTING_FILE, rows=fitting_rows))
    prepared_blind, blind_checksum = prepare(DatasetInput(name=BLIND_FILE, rows=blind_rows))
    with pool.connection() as conn:
        for role in Role:
            if users.by_username(conn, role.value) is None:
                users.insert(conn, role.value, role.value, password_digest(settings.demo_password))
        datasets.insert(conn, SAMPLE_FILE, checksum, rows, None)
        fitting_dataset, _ = datasets.insert(conn, FITTING_FILE, fitting_checksum, prepared_fitting, None)
        blind_dataset, _ = datasets.insert(conn, BLIND_FILE, blind_checksum, prepared_blind, None)
        if conn.execute("SELECT 1 FROM blind_batches WHERE name=%s", (BLIND_FILE,)).fetchone() is None:
            blind.insert_batch(conn, BLIND_FILE, blind_dataset["id"], None)
        return conn.execute(
            "SELECT (SELECT count(*) FROM users) AS users, (SELECT count(*) FROM datasets) AS datasets, "
            "(SELECT count(*) FROM blind_batches) AS blind_batches, "
            "(SELECT id FROM datasets WHERE name=%s) AS fitting_dataset_id", (FITTING_FILE,),
        ).fetchone()


if __name__ == "__main__":
    pool.open(wait=True)
    try:
        print(json.dumps(seed()))
    finally:
        pool.close()
