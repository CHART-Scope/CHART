from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class InstallationReport(BaseModel):
    """Everything an installation sends. Anything else is refused."""

    model_config = ConfigDict(extra="forbid")

    installation_id: UUID
    version: str = Field(max_length=32, pattern=r"^[0-9A-Za-z.+-]+$")
    schema_revision: str = Field(max_length=64, pattern=r"^[0-9a-z_]+$")


class TelemetrySummary(BaseModel):
    known: int
    active_last_30_days: int
    active_by_version: dict[str, int]
