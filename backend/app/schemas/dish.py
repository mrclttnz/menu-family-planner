from datetime import datetime
from typing import Any, List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.validators import normalize_title, validate_hex_color


class DishSourceInfo(BaseModel):
    source_type_id: Optional[int] = None
    source_type_name: Optional[str] = None
    source_type_icon: Optional[str] = None
    source_reference: Optional[str] = None
    source_url: Optional[str] = None


class CourseSummary(BaseModel):
    id: int
    name: str

    model_config = ConfigDict(from_attributes=True)


class StatusSummary(BaseModel):
    id: int
    code: str
    name: str
    color: str

    model_config = ConfigDict(from_attributes=True)


class MemberPreferenceSummary(BaseModel):
    member_id: int
    member_name: str
    avatar_color: Optional[str]
    rating: str  # 'favorite' | 'neutral' | 'dislike'


class TagSummary(BaseModel):
    id: int
    name: str
    color: str

    model_config = ConfigDict(from_attributes=True)


class DishTagInput(BaseModel):
    name: str = Field(..., min_length=1, max_length=50)
    color: Optional[str] = Field("#16a34a", max_length=20)

    model_config = ConfigDict(extra="forbid")

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        clean = v.strip()
        if "," in clean:
            raise ValueError("Tag name cannot contain commas")
        if not clean:
            raise ValueError("Tag name cannot be empty")
        return clean

    @field_validator("color")
    @classmethod
    def validate_color(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and v.strip():
            return validate_hex_color(v, what="Tag color")
        return "#16a34a"


class DishCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=200, description="Dish title")
    description: Optional[str] = Field(None, max_length=2000)
    notes: Optional[str] = Field(None, max_length=2000)
    status_id: int = Field(..., description="Foreign key to dish_statuses")
    course_ids: List[int] = Field(..., min_length=1, max_length=50, description="One or more course types (Primo, Secondo, etc.)")
    source_type_id: Optional[int] = None
    source_reference: Optional[str] = Field(None, max_length=255)
    source_url: Optional[str] = Field(None, max_length=1000)
    tags: Optional[List[DishTagInput]] = Field(default_factory=list, description="Associated tags")

    model_config = ConfigDict(extra="forbid")

    @field_validator("title", mode="before")
    @classmethod
    def validate_title(cls, v: Any) -> str:
        if isinstance(v, str):
            v_clean = normalize_title(v)
            if not v_clean:
                raise ValueError("Dish title cannot be empty or whitespace only")
            return v_clean
        return v

    @field_validator("source_url")
    @classmethod
    def validate_url(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and v.strip():
            v_clean = v.strip()
            if not (v_clean.startswith("http://") or v_clean.startswith("https://")):
                raise ValueError("source_url must start with http:// or https://")
            return v_clean
        return None


class DishUpdate(BaseModel):
    title: Optional[str] = Field(None, min_length=1, max_length=200)
    description: Optional[str] = Field(None, max_length=2000)
    notes: Optional[str] = Field(None, max_length=2000)
    status_id: Optional[int] = None
    course_ids: Optional[List[int]] = Field(None, max_length=50)
    source_type_id: Optional[int] = None
    source_reference: Optional[str] = Field(None, max_length=255)
    source_url: Optional[str] = Field(None, max_length=1000)
    tags: Optional[List[DishTagInput]] = None

    model_config = ConfigDict(extra="forbid")

    @field_validator("title", mode="before")
    @classmethod
    def validate_title(cls, v: Any) -> str:
        if isinstance(v, str):
            v_clean = normalize_title(v)
            if not v_clean:
                raise ValueError("Dish title cannot be empty or whitespace only")
            return v_clean
        return v

    @field_validator("source_url")
    @classmethod
    def validate_url(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and v.strip():
            v_clean = v.strip()
            if not (v_clean.startswith("http://") or v_clean.startswith("https://")):
                raise ValueError("source_url must start with http:// or https://")
            return v_clean
        return None


class DishResponse(BaseModel):
    id: int
    household_id: int
    title: str
    description: Optional[str]
    notes: Optional[str]
    status: StatusSummary
    courses: List[CourseSummary]
    tags: List[TagSummary] = Field(default_factory=list)
    source: DishSourceInfo
    preferences: List[MemberPreferenceSummary]
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class DishImportRowError(BaseModel):
    row: int
    dish_title: Optional[str] = None
    error: str


class DishImportResult(BaseModel):
    total_rows: int
    created: int
    updated: int
    skipped: int
    errors: List[DishImportRowError]
    # Names of courses and sources that did not exist and were created by this import (a typo shows up here)
    created_courses: List[str] = []
    created_sources: List[str] = []
