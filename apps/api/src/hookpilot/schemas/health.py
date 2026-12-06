"""System health response schema."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    """Structured health check payload returned by GET /api/v1/health."""

    status: Literal["ok", "degraded"] = Field(description="Overall service status")
    service: str = Field(description="Service name")
    version: str = Field(description="Semantic API version")
    environment: str = Field(description="Active runtime environment")
    database: Literal["connected", "unavailable"] = Field(
        description="PostgreSQL connectivity status"
    )
    timestamp: datetime = Field(description="UTC timestamp of the health probe")
