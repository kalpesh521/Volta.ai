"""HTTP contracts for document upload, review, and citations."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.modules.knowledge.enums import DocType, ReviewStatus, Scope


class BillOut(BaseModel):
    units_kwh: float | None = None
    tariff_category: str | None = None
    sanctioned_load_kw: float | None = None
    amount_inr: float | None = None


class ReviewOut(BaseModel):
    decision: str
    note: str | None = None
    created_at: datetime


class VersionOut(BaseModel):
    id: uuid.UUID
    version_number: int
    status: str
    title: str
    effective_date: date | None = None
    created_at: datetime


class DocumentOut(BaseModel):
    id: uuid.UUID
    scope: Scope
    doc_type: DocType
    status: ReviewStatus
    title: str
    filename: str | None = Field(default=None, description="The uploaded file's name, extension included.")
    household_id: str | None = Field(default=None, description="The home it belongs to; null = every home of the owner.")
    brand: str | None = None
    discom: str | None = None
    effective_date: date | None = None
    version_group_id: uuid.UUID
    version_number: int
    page_count: int
    chunk_count: int
    byte_size: int
    created_at: datetime
    quarantined_chunk_count: int = Field(default=0, description="Chunks withheld from retrieval as instruction-like text.")
    masked_value_count: int = Field(default=0, description="Personal values masked in the searchable text.")
    extraction_method: Literal["text", "ocr", "mixed"] = Field(
        default="text", description="text: text file or PDF text layer; ocr: read from a photo or scan; mixed: both."
    )
    extraction_quality: Literal["good", "low"] = Field(
        default="good", description="low: OCR confidence was low or pages were skipped, so some text may be missing."
    )
    ocr_confidence: float | None = Field(default=None, description="Mean OCR word confidence 0-100; null without OCR.")
    ocr_page_count: int = Field(default=0, description="Pages read with OCR.")
    bill: BillOut | None = None
    reviews: list[ReviewOut] = Field(default_factory=list)
    versions: list[VersionOut] = Field(default_factory=list)


class ReviewRequest(BaseModel):
    decision: Literal["approve", "reject"]
    note: str | None = Field(default=None, max_length=1000)
