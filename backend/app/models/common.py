"""Shared Pydantic base models and mixins."""

from datetime import datetime
from pydantic import BaseModel, ConfigDict


class AppBaseModel(BaseModel):
    """Base schema with strict whitespace stripping and clean serialization."""

    model_config = ConfigDict(
        populate_by_name=True,
        str_strip_whitespace=True,
        from_attributes=True,
    )


class TimestampMixin(AppBaseModel):
    """Standard created/updated timestamps."""

    created_at: datetime
    updated_at: datetime
