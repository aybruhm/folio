from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field

from adapters.inbound.http.dependencies import (
    get_current_user,
    get_eoy_wrap_service,
)
from application.eoy_wrap_service import EoyWrapError, EoyWrapService
from domain.entities.models import User

router = APIRouter(prefix="/eoy-wraps", tags=["year-end wraps"])
public_router = APIRouter(prefix="/public/eoy-wraps", tags=["public year-end wraps"])


class CreateEoyWrapRequest(BaseModel):
    year: int = Field(ge=2000, le=2200)
    benchmark: str = Field(min_length=1, max_length=24)
    currency: str = Field(min_length=3, max_length=3)


@router.post("/", status_code=201)
async def create_wrap(
    request: CreateEoyWrapRequest,
    current_user: User = Depends(get_current_user),
    service: EoyWrapService = Depends(get_eoy_wrap_service),
):
    try:
        return await service.create(
            current_user.id, request.year, request.benchmark, request.currency
        )
    except EoyWrapError as error:
        raise HTTPException(error.status_code, detail=error.detail)


@router.get("/")
async def list_wraps(
    current_user: User = Depends(get_current_user),
    service: EoyWrapService = Depends(get_eoy_wrap_service),
):
    return await service.list_wraps(current_user.id)


@router.delete("/{wrap_id}", status_code=204)
async def revoke_wrap(
    wrap_id: UUID,
    current_user: User = Depends(get_current_user),
    service: EoyWrapService = Depends(get_eoy_wrap_service),
):
    try:
        await service.revoke(current_user.id, wrap_id)
    except EoyWrapError as error:
        raise HTTPException(error.status_code, detail=error.detail)
    return Response(status_code=204)


@public_router.get("/{token}")
async def read_public_wrap(
    token: str,
    response: Response,
    service: EoyWrapService = Depends(get_eoy_wrap_service),
):
    try:
        response.headers["Cache-Control"] = "private, no-store"
        response.headers["X-Robots-Tag"] = "noindex, nofollow, noarchive"
        response.headers["Referrer-Policy"] = "no-referrer"
        return await service.get_public(token)
    except EoyWrapError as error:
        raise HTTPException(error.status_code, detail=error.detail)
