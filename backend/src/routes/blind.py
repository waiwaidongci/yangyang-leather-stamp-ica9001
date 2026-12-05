"""HTTP entry points for blind-batch selection and reprint issuance."""
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from src.domain.contract import BLIND_RESOURCE, MIN_ROWS
from src.enums import Role
from src.errors import Problem
from src.schemas.blind import BlindBatchInput, BlindBatchItem, CutInput, IssueItem, SealInput, SealItem
from src.security import current_user, require
from src.services import blind


router = APIRouter(tags=["Blind coupon selection"])


@router.post(f"/{BLIND_RESOURCE}", response_model=BlindBatchItem, status_code=201)
def register(data: BlindBatchInput, user=Depends(require(Role.ANALYST))):
    if len(data.rows) < MIN_ROWS:
        raise Problem(422, "insufficient_rows", f"Blind batches require at least {MIN_ROWS} coupons.")
    return blind.register(data.name, [row.model_dump() for row in data.rows], user["id"])


@router.get(f"/{BLIND_RESOURCE}", response_model=list[BlindBatchItem])
def list_batches(
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    offset: Annotated[int, Query(ge=0)] = 0,
    _user=Depends(current_user),
):
    return blind.batches(limit, offset)


@router.post(f"/{BLIND_RESOURCE}/{{batch_id}}/seals", response_model=SealItem, status_code=201)
def seal(batch_id: UUID, data: SealInput, user=Depends(require(Role.ANALYST))):
    return blind.seal(batch_id, data.run_id, user["id"])


@router.post(f"/{BLIND_RESOURCE}/{{batch_id}}/reveal", status_code=200)
def reveal(batch_id: UUID, user=Depends(require(Role.REVIEWER))):
    return blind.reveal(batch_id, user["id"])


@router.get(f"/{BLIND_RESOURCE}/{{batch_id}}/selection")
def selection(batch_id: UUID, _user=Depends(current_user)):
    return blind.selection_detail(batch_id)


@router.post(f"/{BLIND_RESOURCE}/{{batch_id}}/issues", status_code=201)
def issue(
    batch_id: UUID,
    capacity: Annotated[int, Query(ge=0, le=500)],
    user=Depends(require(Role.ANALYST)),
):
    return blind.issue(batch_id, capacity, user["id"])


@router.get(f"/{BLIND_RESOURCE}/{{batch_id}}/issues", response_model=list[IssueItem])
def list_issues(
    batch_id: UUID,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    offset: Annotated[int, Query(ge=0)] = 0,
    _user=Depends(current_user),
):
    return blind.issues(batch_id, limit, offset)


@router.post("/coupon-cuts", status_code=201)
def record_cut(data: CutInput, user=Depends(require(Role.ANALYST))):
    return blind.record_cut(data.dataset_id, data.coupon_id, data.hide_lot, user["id"])
