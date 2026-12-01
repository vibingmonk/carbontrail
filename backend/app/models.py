"""Core data shapes shared by parsing, extraction, the API and the eval harness.

The form (list of fields) is configuration, never code: everything downstream
works off `FormDef`, so any field set a user defines goes through the same engine.
"""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

FieldType = Literal["number", "percent", "text", "longtext", "date", "year", "enum", "boolean"]


class FieldDef(BaseModel):
    key: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    label: str
    description: str = ""
    type: FieldType = "text"
    unit: Optional[str] = None  # target unit for numbers, e.g. "tCO2e", "MWh"
    options: list[str] = []  # for enum fields
    group: str = "General"
    required: bool = False
    hints: str = ""  # synonyms / where it usually lives, helps extraction


class RuleDef(BaseModel):
    """Cross-field validation rule.

    sum_approx: sum(fields) ~= target (within tolerance, relative)
    lte:        fields[0] <= target
    """
    type: Literal["sum_approx", "lte"]
    fields: list[str]
    target: str
    tolerance: float = 0.05
    message: str = ""


class FormDef(BaseModel):
    id: str
    name: str
    description: str = ""
    instructions: str = ""  # domain context given to the extractor
    fields: list[FieldDef]  # the field library
    defaults: list[str] = []  # keys a new upload starts with (empty = all fields)
    rules: list[RuleDef] = []

    def default_fields(self) -> list[FieldDef]:
        if not self.defaults:
            return list(self.fields)
        keep = set(self.defaults)
        return [f for f in self.fields if f.key in keep]

    def with_fields(self, fields: list[FieldDef]) -> "FormDef":
        return self.model_copy(update={"fields": fields})

    def groups(self) -> dict[str, list[FieldDef]]:
        out: dict[str, list[FieldDef]] = {}
        for f in self.fields:
            out.setdefault(f.group, []).append(f)
        return out


class Chunk(BaseModel):
    """One locatable piece of evidence from an uploaded file."""
    id: str  # e.g. "D2-C14"
    doc_index: int
    file: str
    location: str  # human readable, e.g. "Sheet 'Emissions', row 14"
    text: str
    kind: Literal["text", "table_row", "chart", "image"] = "text"
    ref: dict = {}  # structured position for the preview: sheet/row/cells, slide/role, page/bbox, para/style...


class ParsedDoc(BaseModel):
    index: int
    file: str
    file_type: str
    chunks: list[Chunk]
    page_count: int = 0  # PDFs: pages rendered as images in the preview
    images: list[dict] = []  # {"chunk_id", "media_type", "data"(b64)} for scanned/visual pages
    warnings: list[str] = []


class Alternative(BaseModel):
    value: Optional[str]
    unit: Optional[str] = None
    chunk_id: Optional[str] = None
    quote: Optional[str] = None
    note: str = ""


class FieldResult(BaseModel):
    key: str
    status: Literal["found", "derived", "conflicting", "not_found"]
    raw_value: Optional[str] = None
    raw_unit: Optional[str] = None
    value: Optional[str] = None  # normalized, in the field's target unit
    unit: Optional[str] = None
    source_chunk_ids: list[str] = []
    quote: Optional[str] = None
    reasoning: str = ""
    model_confidence: Literal["high", "medium", "low"] = "low"
    alternatives: list[Alternative] = []
    # filled by verification / scoring
    evidence_verified: bool = False
    confidence: float = 0.0
    band: Literal["high", "medium", "low", "missing"] = "missing"
    reasons: list[str] = []
    issues: list[str] = []
