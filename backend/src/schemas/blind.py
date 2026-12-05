from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from src.domain.contract import Observation


class BlindBatchInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=3, max_length=120, pattern=r"^[^/\\]+$")
    rows: list[Observation] = Field(min_length=1, max_length=5000)


class BlindBatchItem(BaseModel):
    id: UUID
    name: str
    dataset_id: UUID
    created_at: datetime
    revealed_at: datetime | None
    reveal_seq: int | None


class SealInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run_id: UUID


class SealItem(BaseModel):
    id: UUID
    batch_id: UUID
    run_id: UUID
    gain: float
    metrics: dict[str, Any]
    confirm_seq: int
    confirmed_at: datetime
    disqualified_at: datetime | None
    disqualification: str | None


class CutInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    dataset_id: UUID
    coupon_id: str = Field(min_length=1, max_length=48, pattern=r"^[A-Za-z0-9._-]+$")
    hide_lot: str = Field(min_length=1, max_length=32, pattern=r"^[A-Za-z0-9._-]+$")


class IssueItem(BaseModel):
    id: UUID
    batch_id: UUID
    seal_id: UUID
    run_id: UUID
    capacity: int
    selection: dict[str, Any]
    plan: dict[str, Any]
    created_at: datetime
    issued_by: str | None
