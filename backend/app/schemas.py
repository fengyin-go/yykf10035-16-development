"""通用接口契约；模块字段由领域服务持有，不再为每个模块复制一份模型类。"""
from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class PageResult(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int = 1
    size: int = 20


class ActionResult(BaseModel):
    ok: bool
    message: str
    entry: dict[str, Any] | None = None


class EntryPayload(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)
    remark: str | None = None


class ActionPayload(BaseModel):
    action: str
    remark: str | None = None


class PackageApplyPayload(BaseModel):
    station_code: str
    seal_batch: str
    observation_ids: list[int] = Field(default_factory=list)
    applicant: str = "档案员"


class CorrectReadingPayload(BaseModel):
    field_name: str
    new_value: str
    reason: str = ""
    operator: str = "值班员"


class OpenReviewPayload(BaseModel):
    station_code: str
    reviewer: str
    todo: str = ""


class SubmitReviewPayload(BaseModel):
    result: str
    reviewer: str | None = None
    conclusion: str = ""
