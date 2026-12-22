from __future__ import annotations

import enum
from datetime import date, datetime

from geoalchemy2 import Geometry
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    desc,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base


class DataLabel(str, enum.Enum):
    modeled = "modeled"
    observed = "observed"
    reanalysis = "reanalysis"
    forecast = "forecast"
    projection = "projection"
    sample = "sample"


class CountryGeoConfig(Base):
    """Country-specific display labels for the user-facing place hierarchy."""

    __tablename__ = "country_geo_config"

    country_code: Mapped[str] = mapped_column(String(8), primary_key=True)
    level_key: Mapped[str] = mapped_column(String(32), primary_key=True)
    level_label: Mapped[str] = mapped_column(String(64), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    sort_order: Mapped[int] = mapped_column(nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class AppGeography(Base):
    """The place selected by users in CHART."""

    __tablename__ = "geographies"

    id: Mapped[str] = mapped_column(String(128), primary_key=True)
    country_code: Mapped[str] = mapped_column(String(8), nullable=False)
    level: Mapped[str] = mapped_column(String(32), nullable=False)
    level_label: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    parent_id: Mapped[str | None] = mapped_column(
        ForeignKey("geographies.id", ondelete="SET NULL")
    )
    external_code: Mapped[str | None] = mapped_column(String(128))
    path: Mapped[str] = mapped_column(String(512), nullable=False)
    sort_order: Mapped[int] = mapped_column(nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    admin_unit: Mapped[AdminUnit | None] = relationship(back_populates="app_geography")

    __table_args__ = (
        ForeignKeyConstraint(
            ["country_code", "level"],
            ["country_geo_config.country_code", "country_geo_config.level_key"],
            name="geographies_country_level_country_geo_config_fk",
            ondelete="RESTRICT",
        ),
        Index("geographies_path_unique", "path", unique=True),
        Index("geographies_country_level_idx", "country_code", "level", "sort_order"),
        Index("geographies_parent_idx", "parent_id", "sort_order"),
    )


class Geography(Base):
    __tablename__ = "chart_geographies"

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    country: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)

    admin_units: Mapped[list[AdminUnit]] = relationship(back_populates="geography")


class AppUser(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(128), primary_key=True)
    username: Mapped[str] = mapped_column(String(128), nullable=False)
    email: Mapped[str | None] = mapped_column(String(256))
    phone: Mapped[str | None] = mapped_column(String(64))
    display_name: Mapped[str] = mapped_column(String(256), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="active")
    identity_provider: Mapped[str] = mapped_column(
        String(64), nullable=False, default="keycloak"
    )
    created_by_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Installation-wide administrator (docs/access-control.md).
    is_platform_admin: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        Index("users_username_unique", "username", unique=True),
        Index("users_email_unique", "email", unique=True),
        Index("users_status_idx", "status"),
    )


class SetupStateRecord(Base):
    __tablename__ = "setup_state"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    completed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    phase: Mapped[str] = mapped_column(
        String(32), nullable=False, default="uninitialized"
    )
    provisioning_token: Mapped[str | None] = mapped_column(String(64))
    provisioning_request_hash: Mapped[str | None] = mapped_column(String(64))
    provisioning_started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    last_error_code: Mapped[str | None] = mapped_column(String(128))
    country_code: Mapped[str | None] = mapped_column(String(8))
    country_name: Mapped[str | None] = mapped_column(String(128))
    root_geography_id: Mapped[str | None] = mapped_column(
        ForeignKey("geographies.id", ondelete="SET NULL")
    )
    first_admin_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    first_admin_email: Mapped[str | None] = mapped_column(String(256))
    primary_sector_id: Mapped[str | None] = mapped_column(String(64))
    collaborating_sector_ids: Mapped[list[str]] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"), nullable=False, default=list
    )
    # Random, made only when this installation reports telemetry.
    installation_id: Mapped[str | None] = mapped_column(String(36))
    selected_hazards: Mapped[list[dict]] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"), nullable=False, default=list
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class WorkspaceRecord(Base):
    __tablename__ = "workspaces"

    id: Mapped[str] = mapped_column(String(128), primary_key=True)
    name: Mapped[str] = mapped_column(String(256), nullable=False)
    # One workspace per country; null only on rows from before migration 035
    # that no country claimed.
    country_code: Mapped[str | None] = mapped_column(String(8))
    planning_cycle: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="active")
    geography_id: Mapped[str | None] = mapped_column(
        ForeignKey("geographies.id", ondelete="SET NULL")
    )
    created_by_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        Index("workspaces_geography_idx", "geography_id"),
        Index("workspaces_country_unique", "country_code", unique=True),
    )


class AdminUnit(Base):
    __tablename__ = "admin_unit"

    id: Mapped[int] = mapped_column(primary_key=True)
    geography_id: Mapped[int] = mapped_column(
        ForeignKey("chart_geographies.id"), nullable=False
    )
    app_geography_id: Mapped[str | None] = mapped_column(
        ForeignKey("geographies.id", ondelete="SET NULL"), unique=True
    )
    level: Mapped[str] = mapped_column(String(32), nullable=False)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    bbox_north: Mapped[float | None] = mapped_column(Float)
    bbox_west: Mapped[float | None] = mapped_column(Float)
    bbox_south: Mapped[float | None] = mapped_column(Float)
    bbox_east: Mapped[float | None] = mapped_column(Float)
    boundary: Mapped[str | None] = mapped_column(
        Text().with_variant(
            Geometry("MULTIPOLYGON", srid=4326, spatial_index=False), "postgresql"
        )
    )
    boundary_provenance: Mapped[dict | None] = mapped_column(JSON)
    boundary_version: Mapped[str | None] = mapped_column(String(128))
    note: Mapped[str | None] = mapped_column(Text)

    geography: Mapped[Geography] = relationship(back_populates="admin_units")
    app_geography: Mapped[AppGeography | None] = relationship(
        back_populates="admin_unit"
    )
    district_climate: Mapped[list[DistrictClimate]] = relationship(
        back_populates="admin_unit"
    )

    __table_args__ = (
        UniqueConstraint("geography_id", "code", name="uq_admin_unit_geography_code"),
        Index(
            "ix_admin_unit_boundary_gist",
            "boundary",
            postgresql_using="gist",
        ),
    )


class DataSource(Base):
    __tablename__ = "data_source"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    kind: Mapped[str] = mapped_column(String(64), nullable=False)
    provider: Mapped[str | None] = mapped_column(String(128))
    product: Mapped[str | None] = mapped_column(String(128))
    version: Mapped[str | None] = mapped_column(String(128))
    access_method: Mapped[str | None] = mapped_column(String(64))
    source_uri: Mapped[str | None] = mapped_column(Text)
    license: Mapped[str | None] = mapped_column(String(256))
    cadence: Mapped[str | None] = mapped_column(String(64))
    geography_id: Mapped[int | None] = mapped_column(ForeignKey("chart_geographies.id"))
    last_refreshed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    climate_runs: Mapped[list[ClimateRun]] = relationship(back_populates="data_source")

    __table_args__ = (
        UniqueConstraint(
            "name",
            "geography_id",
            name="uq_data_source_name_geography",
        ),
    )


class Provenance(Base):
    __tablename__ = "provenance"

    id: Mapped[int] = mapped_column(primary_key=True)
    source_uri: Mapped[str] = mapped_column(Text, nullable=False)
    input_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    git_commit: Mapped[str | None] = mapped_column(String(64))
    license: Mapped[str | None] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    climate_runs: Mapped[list[ClimateRun]] = relationship(back_populates="provenance")


class ClimateRun(Base):
    __tablename__ = "climate_run"

    id: Mapped[int] = mapped_column(primary_key=True)
    data_source_id: Mapped[int] = mapped_column(
        ForeignKey("data_source.id"), nullable=False
    )
    provenance_id: Mapped[int] = mapped_column(
        ForeignKey("provenance.id"), nullable=False
    )
    tier: Mapped[str] = mapped_column(String(32), nullable=False)
    source_class: Mapped[str | None] = mapped_column(String(32))
    source_name: Mapped[str | None] = mapped_column(String(128))
    source_version: Mapped[str | None] = mapped_column(String(128))
    source_uri: Mapped[str | None] = mapped_column(Text)
    source_license: Mapped[str | None] = mapped_column(String(256))
    input_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    scenario: Mapped[str | None] = mapped_column(String(64))
    resolution: Mapped[str | None] = mapped_column(String(64))
    data_label: Mapped[DataLabel] = mapped_column(
        Enum(DataLabel, name="data_label"), nullable=False
    )
    window_start_year: Mapped[int | None] = mapped_column()
    window_end_year: Mapped[int | None] = mapped_column()
    generated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    issue_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    valid_from: Mapped[date | None] = mapped_column(Date)
    valid_to: Mapped[date | None] = mapped_column(Date)
    fresh_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ensemble_summary: Mapped[str | None] = mapped_column(String(128))
    bias_adjustment: Mapped[str | None] = mapped_column(String(128))
    boundary_version: Mapped[str | None] = mapped_column(String(128))
    aggregation_version: Mapped[str | None] = mapped_column(String(128))
    downscaling_method: Mapped[str | None] = mapped_column(String(128))
    quality_status: Mapped[str | None] = mapped_column(String(32))
    raw_object_uri: Mapped[str | None] = mapped_column(Text)
    raw_object_hash: Mapped[str | None] = mapped_column(String(64))

    data_source: Mapped[DataSource] = relationship(back_populates="climate_runs")
    provenance: Mapped[Provenance] = relationship(back_populates="climate_runs")
    district_climate: Mapped[list[DistrictClimate]] = relationship(
        back_populates="climate_run"
    )


class DistrictClimate(Base):
    __tablename__ = "district_climate"

    id: Mapped[int] = mapped_column(primary_key=True)
    admin_unit_id: Mapped[int] = mapped_column(
        ForeignKey("admin_unit.id"), nullable=False
    )
    climate_run_id: Mapped[int] = mapped_column(
        ForeignKey("climate_run.id"), nullable=False
    )
    period_month: Mapped[date] = mapped_column(Date, nullable=False)
    variable: Mapped[str] = mapped_column(String(64), nullable=False)
    value: Mapped[float] = mapped_column(Float, nullable=False)
    agg_method: Mapped[str] = mapped_column(
        String(64), nullable=False, default="bbox_mean"
    )
    unit: Mapped[str | None] = mapped_column(String(32))
    observed_days: Mapped[int | None] = mapped_column()
    expected_days: Mapped[int | None] = mapped_column()
    quality_status: Mapped[str | None] = mapped_column(String(32))
    record_hash: Mapped[str | None] = mapped_column(String(64))

    admin_unit: Mapped[AdminUnit] = relationship(back_populates="district_climate")
    climate_run: Mapped[ClimateRun] = relationship(back_populates="district_climate")

    __table_args__ = (
        UniqueConstraint(
            "admin_unit_id",
            "climate_run_id",
            "period_month",
            "variable",
            name="uq_district_climate_grain",
        ),
        Index("ix_district_climate_admin_period", "admin_unit_id", "period_month"),
        Index(
            "ix_district_climate_selection",
            "admin_unit_id",
            "period_month",
            "variable",
            "climate_run_id",
        ),
    )


class DistrictClimateDay(Base):
    """One day's area-aggregated climate value for an admin unit.

    The sibling of :class:`DistrictClimate`, at day grain. It exists because
    the under-five association models are fitted on daily maximum temperature
    with daily lags, and a monthly mean cannot stand in for that: feeding a
    month's mean of daily maxima into a model expecting four consecutive days
    answers a different question than the one the model was fitted to.

    Same aggregation, provenance and quality columns as the monthly grain, so
    a day and a month are traceable to the same climate run.
    """

    __tablename__ = "district_climate_day"

    id: Mapped[int] = mapped_column(primary_key=True)
    admin_unit_id: Mapped[int] = mapped_column(
        ForeignKey("admin_unit.id"), nullable=False
    )
    climate_run_id: Mapped[int] = mapped_column(
        ForeignKey("climate_run.id"), nullable=False
    )
    period_date: Mapped[date] = mapped_column(Date, nullable=False)
    variable: Mapped[str] = mapped_column(String(64), nullable=False)
    value: Mapped[float] = mapped_column(Float, nullable=False)
    agg_method: Mapped[str] = mapped_column(
        String(64), nullable=False, default="bbox_mean"
    )
    unit: Mapped[str | None] = mapped_column(String(32))
    quality_status: Mapped[str | None] = mapped_column(String(32))
    record_hash: Mapped[str | None] = mapped_column(String(64))

    admin_unit: Mapped[AdminUnit] = relationship()
    climate_run: Mapped[ClimateRun] = relationship()

    __table_args__ = (
        UniqueConstraint(
            "admin_unit_id",
            "climate_run_id",
            "period_date",
            "variable",
            name="uq_district_climate_day_grain",
        ),
        Index(
            "ix_district_climate_day_selection",
            "admin_unit_id",
            "period_date",
            "variable",
        ),
    )


class ClimateInputDayRecord(Base):
    """One day of a day-grain input window, at a known lag.

    ``lag_index`` 0 is the target day and counts backwards, matching the
    ``newest_first`` ordering the model manifests declare.
    """

    __tablename__ = "climate_input_day"

    id: Mapped[int] = mapped_column(primary_key=True)
    climate_input_window_id: Mapped[int] = mapped_column(
        ForeignKey("climate_input_window.id", ondelete="CASCADE"), nullable=False
    )
    district_climate_day_id: Mapped[int] = mapped_column(
        ForeignKey("district_climate_day.id"), nullable=False
    )
    lag_index: Mapped[int] = mapped_column(nullable=False)

    window: Mapped[ClimateInputWindowRecord] = relationship(back_populates="days")
    climate_value: Mapped[DistrictClimateDay] = relationship()

    __table_args__ = (
        UniqueConstraint(
            "climate_input_window_id",
            "lag_index",
            name="uq_climate_input_window_day_lag",
        ),
        UniqueConstraint(
            "climate_input_window_id",
            "district_climate_day_id",
            name="uq_climate_input_window_day_value",
        ),
    )


class ModelRelease(Base):
    """One immutable, versioned model release supplied by a modelling team."""

    __tablename__ = "model_release"

    id: Mapped[str] = mapped_column(String(128), primary_key=True)
    module: Mapped[str] = mapped_column(String(64), nullable=False)
    outcome: Mapped[str] = mapped_column(String(64), nullable=False)
    version: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="uploaded")
    climate_hazard: Mapped[str | None] = mapped_column(String(64))
    health_domain: Mapped[str | None] = mapped_column(String(64))
    model_files: Mapped[list[dict]] = mapped_column(JSON, nullable=False)
    input_spec: Mapped[dict] = mapped_column(JSON, nullable=False)
    release_notes: Mapped[str | None] = mapped_column(Text)
    source_git_ref: Mapped[str | None] = mapped_column(String(128))
    release_file_uri: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    area_mappings: Mapped[list[ModelAreaMapping]] = relationship(
        back_populates="model_release", cascade="all, delete-orphan"
    )

    __table_args__ = (
        UniqueConstraint("module", "outcome", "version", name="uq_model_release"),
        Index("ix_model_release_status", "module", "outcome", "status"),
    )


class ModelAreaMapping(Base):
    """Connect a CHART place to the matching area inside a model file."""

    __tablename__ = "model_area_mapping"

    id: Mapped[int] = mapped_column(primary_key=True)
    model_release_id: Mapped[str] = mapped_column(
        ForeignKey("model_release.id", ondelete="CASCADE"), nullable=False
    )
    admin_unit_id: Mapped[int] = mapped_column(
        ForeignKey("admin_unit.id", ondelete="CASCADE"), nullable=False
    )
    model_area_key: Mapped[str] = mapped_column(String(128), nullable=False)
    model_file: Mapped[str] = mapped_column(String(256), nullable=False)
    validated_pregnancy_windows: Mapped[list[int]] = mapped_column(
        JSON, nullable=False, default=lambda: [1, 2, 3]
    )

    model_release: Mapped[ModelRelease] = relationship(back_populates="area_mappings")
    admin_unit: Mapped[AdminUnit] = relationship()

    __table_args__ = (
        UniqueConstraint(
            "model_release_id",
            "admin_unit_id",
            name="uq_model_area_release_admin",
        ),
    )


class ActiveModelAssignment(Base):
    """The active model release for one place and outcome."""

    __tablename__ = "active_model_assignment"

    admin_unit_id: Mapped[int] = mapped_column(
        ForeignKey("admin_unit.id", ondelete="CASCADE"), primary_key=True
    )
    module: Mapped[str] = mapped_column(String(64), primary_key=True)
    outcome: Mapped[str] = mapped_column(String(64), primary_key=True)
    model_release_id: Mapped[str] = mapped_column(
        ForeignKey("model_release.id", ondelete="CASCADE"), nullable=False
    )
    activated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (Index("ix_active_model_assignment_release", "model_release_id"),)


class ClimateInputWindowRecord(Base):
    """The exact three monthly values prepared for one model call."""

    __tablename__ = "climate_input_window"

    id: Mapped[int] = mapped_column(primary_key=True)
    admin_unit_id: Mapped[int] = mapped_column(
        ForeignKey("admin_unit.id"), nullable=False
    )
    target_end_month: Mapped[date] = mapped_column(Date, nullable=False)
    # "month" or "day". A window records exactly which observations were fed
    # to a model, and the two model families read different grains, so the
    # grain has to be part of the record rather than inferred from which
    # member list happens to be populated.
    grain: Mapped[str] = mapped_column(String(16), nullable=False, default="month")
    # The last day of a day-grain window. Null for month-grain windows, whose
    # target is already fully described by target_end_month.
    target_end_date: Mapped[date | None] = mapped_column(Date)
    input_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    contract_version: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    months: Mapped[list[ClimateInputMonthRecord]] = relationship(
        back_populates="window", cascade="all, delete-orphan"
    )
    days: Mapped[list[ClimateInputDayRecord]] = relationship(
        back_populates="window", cascade="all, delete-orphan"
    )


class ClimateInputMonthRecord(Base):
    __tablename__ = "climate_input_month"

    id: Mapped[int] = mapped_column(primary_key=True)
    climate_input_window_id: Mapped[int] = mapped_column(
        ForeignKey("climate_input_window.id", ondelete="CASCADE"), nullable=False
    )
    district_climate_id: Mapped[int] = mapped_column(
        ForeignKey("district_climate.id"), nullable=False
    )
    lag_index: Mapped[int] = mapped_column(nullable=False)

    window: Mapped[ClimateInputWindowRecord] = relationship(back_populates="months")
    climate_value: Mapped[DistrictClimate] = relationship()

    __table_args__ = (
        UniqueConstraint(
            "climate_input_window_id",
            "lag_index",
            name="uq_climate_input_window_lag",
        ),
        UniqueConstraint(
            "climate_input_window_id",
            "district_climate_id",
            name="uq_climate_input_window_value",
        ),
    )


class PredictionRequestRecord(Base):
    __tablename__ = "prediction_request"

    id: Mapped[int] = mapped_column(primary_key=True)
    request_key: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    location_slug: Mapped[str] = mapped_column(String(64), nullable=False)
    timeframe_id: Mapped[str] = mapped_column(String(64), nullable=False)
    end_month: Mapped[str | None] = mapped_column(String(7))
    admin_unit_id: Mapped[int | None] = mapped_column(ForeignKey("admin_unit.id"))
    planning_date: Mapped[date | None] = mapped_column(Date)
    climate_input_window_id: Mapped[int | None] = mapped_column(
        ForeignKey("climate_input_window.id")
    )
    model_release_id: Mapped[str | None] = mapped_column(ForeignKey("model_release.id"))
    model_artifact_sha256: Mapped[str | None] = mapped_column(String(64))
    requested_by_user_id: Mapped[str | None] = mapped_column(String(128))
    available_from: Mapped[date | None] = mapped_column(Date)
    pipeline_version: Mapped[str | None] = mapped_column(String(64))
    request_payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    source_as_of_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="queued")
    stage: Mapped[str] = mapped_column(String(32), nullable=False, default="queued")
    attempt_count: Mapped[int] = mapped_column(nullable=False, default=1)
    dagster_run_id: Mapped[str | None] = mapped_column(String(64))
    lease_token: Mapped[str | None] = mapped_column(String(64))
    lease_owner: Mapped[str | None] = mapped_column(String(128))
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    climate_run_id: Mapped[int | None] = mapped_column(ForeignKey("climate_run.id"))
    result_payload: Mapped[dict | None] = mapped_column(JSON)
    error_code: Mapped[str | None] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint(
            "status IN ('waiting', 'queued', 'running', 'completed', 'failed')",
            name="ck_prediction_request_status",
        ),
        CheckConstraint(
            "stage IN ('waiting_for_data', 'queued', 'preparing_climate', "
            "'climate_ready', 'predicting', 'completed', 'failed')",
            name="ck_prediction_request_stage",
        ),
        Index("ix_prediction_request_status_created", "status", "created_at"),
        Index(
            "ix_prediction_request_lease",
            "status",
            "lease_expires_at",
            "next_attempt_at",
        ),
        Index(
            "ix_prediction_request_waiting_available",
            "status",
            "available_from",
        ),
        Index(
            "ix_prediction_request_user_location_created",
            "requested_by_user_id",
            "location_slug",
            "created_at",
        ),
    )


class AuditEventRecord(Base):
    """One user action recorded from the frontend Activity buffer."""

    __tablename__ = "audit_event"

    # BigInteger on Postgres (matches migration); Integer on SQLite so the
    # test suite's rowid-backed autoincrement fires.
    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer(), "sqlite"),
        primary_key=True,
        autoincrement=True,
    )
    user_id: Mapped[str] = mapped_column(
        String(128), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    session_id: Mapped[str] = mapped_column(String(64), nullable=False)
    flush_id: Mapped[str] = mapped_column(String(64), nullable=False)
    client_seq: Mapped[int] = mapped_column(nullable=False)
    event_type: Mapped[str] = mapped_column(String(48), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    geography_id: Mapped[str | None] = mapped_column(String(128))
    admin_unit_id: Mapped[int | None] = mapped_column(
        ForeignKey("admin_unit.id", ondelete="SET NULL")
    )
    prediction_request_id: Mapped[int | None] = mapped_column(
        ForeignKey("prediction_request.id", ondelete="SET NULL")
    )
    # JSONB on Postgres (matches migration 018); portable JSON on SQLite so
    # the unit tests can render the table. SQLAlchemy resolves the variant per
    # dialect, and both encode/decode the same dict shape.
    payload: Mapped[dict] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"), nullable=False, default=dict
    )

    __table_args__ = (
        UniqueConstraint(
            "session_id",
            "flush_id",
            "client_seq",
            name="uq_audit_event_client_dedupe",
        ),
        Index(
            "ix_audit_event_user_occurred",
            "user_id",
            desc("occurred_at"),
        ),
        Index("ix_audit_event_received_at", "received_at"),
        Index("ix_audit_event_geography", "geography_id"),
    )


class IngestionLeaseRecord(Base):
    """Single-flight ownership for one immutable provider acquisition."""

    __tablename__ = "ingestion_lease"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="running")
    owner_token: Mapped[str] = mapped_column(String(64), nullable=False)
    lease_expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    attempt_count: Mapped[int] = mapped_column(nullable=False, default=1)
    result_climate_run_id: Mapped[int | None] = mapped_column(
        ForeignKey("climate_run.id", ondelete="SET NULL")
    )
    error_code: Mapped[str | None] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('running', 'completed', 'failed')",
            name="ck_ingestion_lease_status",
        ),
        Index("ix_ingestion_lease_status_expiry", "status", "lease_expires_at"),
    )


class ErfParameters(Base):
    """One fitted exposure-response curve, published by the modeler.

    CHART never fits. Rows here are produced offline (R, DHS data) and
    handed to CHART through the modeler-handoff endpoint. A row is
    identified by the (geography, outcome, git_ref) tuple, so re-publishing
    the same curve is a no-op and a new fit gets a new row rather than
    silently overwriting the previous one.
    """

    __tablename__ = "erf_parameters"

    id: Mapped[int] = mapped_column(primary_key=True)
    geography_id: Mapped[int] = mapped_column(
        ForeignKey("chart_geographies.id", ondelete="RESTRICT"), nullable=False
    )
    outcome: Mapped[str] = mapped_column(String(64), nullable=False)
    spline_coefficients: Mapped[dict] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=False
    )
    lag_window: Mapped[dict] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=False
    )
    reference_percentile_milli: Mapped[int] = mapped_column(nullable=False)
    projection_source: Mapped[str | None] = mapped_column(String(128))
    git_ref: Mapped[str] = mapped_column(String(128), nullable=False)
    published_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    notes: Mapped[str | None] = mapped_column(Text)

    geography: Mapped[Geography] = relationship()
    health_impacts: Mapped[list[HealthImpact]] = relationship(
        back_populates="erf_parameters"
    )

    __table_args__ = (
        UniqueConstraint(
            "geography_id",
            "outcome",
            "git_ref",
            name="uq_erf_parameters_geography_outcome_git_ref",
        ),
        CheckConstraint(
            "reference_percentile_milli BETWEEN 0 AND 100000",
            name="erf_parameters_reference_percentile_range",
        ),
        Index(
            "ix_erf_parameters_geography_outcome",
            "geography_id",
            "outcome",
        ),
    )


class Covariate(Base):
    """Population or pollution overlay used to convert AF into a case count.

    Scoped by admin_unit and by the socioeconomic pathway of the overlay.
    Population under SSP2 is the default for both dashboard tabs: climate
    varies, socio stays fixed, so the user sees a pure climate signal.
    """

    __tablename__ = "covariate"

    id: Mapped[int] = mapped_column(primary_key=True)
    admin_unit_id: Mapped[int] = mapped_column(
        ForeignKey("admin_unit.id", ondelete="CASCADE"), nullable=False
    )
    provenance_id: Mapped[int] = mapped_column(
        ForeignKey("provenance.id", ondelete="RESTRICT"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    scenario_socio: Mapped[str] = mapped_column(
        String(32), nullable=False, default="ssp2"
    )
    valid_year: Mapped[int] = mapped_column(nullable=False)
    value: Mapped[float] = mapped_column(Float, nullable=False)
    unit: Mapped[str | None] = mapped_column(String(32))
    data_label: Mapped[DataLabel] = mapped_column(
        Enum(DataLabel, name="data_label"), nullable=False
    )

    admin_unit: Mapped[AdminUnit] = relationship()
    provenance: Mapped[Provenance] = relationship()

    __table_args__ = (
        UniqueConstraint(
            "admin_unit_id",
            "kind",
            "scenario_socio",
            "valid_year",
            name="uq_covariate_grain",
        ),
        Index(
            "ix_covariate_admin_kind_year",
            "admin_unit_id",
            "kind",
            "valid_year",
        ),
    )


class HealthImpact(Base):
    """Precomputed attributable metrics for one place x scenario x horizon.

    One row = the number the dashboard renders for a specific
    (admin_unit, scenario, horizon, valid_month) grain. Values are stored
    as fixed-point milli-units so the wire format is integer-only and
    round-trip stable.
    """

    __tablename__ = "health_impact"

    id: Mapped[int] = mapped_column(primary_key=True)
    admin_unit_id: Mapped[int] = mapped_column(
        ForeignKey("admin_unit.id", ondelete="CASCADE"), nullable=False
    )
    erf_parameters_id: Mapped[int] = mapped_column(
        ForeignKey("erf_parameters.id", ondelete="RESTRICT"), nullable=False
    )
    climate_run_id: Mapped[int] = mapped_column(
        ForeignKey("climate_run.id", ondelete="RESTRICT"), nullable=False
    )
    scenario: Mapped[str] = mapped_column(String(32), nullable=False)
    horizon: Mapped[str] = mapped_column(String(16), nullable=False)
    valid_month: Mapped[date] = mapped_column(Date, nullable=False)
    relative_risk_milli: Mapped[int] = mapped_column(nullable=False)
    rr_ci_low_milli: Mapped[int] = mapped_column(nullable=False)
    rr_ci_high_milli: Mapped[int] = mapped_column(nullable=False)
    attributable_fraction_milli: Mapped[int] = mapped_column(nullable=False)
    attributable_number: Mapped[int | None] = mapped_column()
    ensemble_spread_milli: Mapped[int | None] = mapped_column()
    data_label: Mapped[DataLabel] = mapped_column(
        Enum(DataLabel, name="data_label"), nullable=False
    )
    computed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    admin_unit: Mapped[AdminUnit] = relationship()
    erf_parameters: Mapped[ErfParameters] = relationship(
        back_populates="health_impacts"
    )
    climate_run: Mapped[ClimateRun] = relationship()

    __table_args__ = (
        UniqueConstraint(
            "admin_unit_id",
            "scenario",
            "horizon",
            "valid_month",
            name="uq_health_impact_grain",
        ),
        CheckConstraint(
            "rr_ci_low_milli <= relative_risk_milli",
            name="health_impact_ci_low_le_rr",
        ),
        CheckConstraint(
            "relative_risk_milli <= rr_ci_high_milli",
            name="health_impact_rr_le_ci_high",
        ),
        CheckConstraint(
            "attributable_number IS NULL OR attributable_number >= 0",
            name="health_impact_attributable_number_nonneg",
        ),
        Index(
            "ix_health_impact_dashboard_read",
            "admin_unit_id",
            "scenario",
            "valid_month",
        ),
        Index(
            "ix_health_impact_climate_run",
            "climate_run_id",
        ),
    )


class PredictionResult(Base):
    """One model result, keyed by what actually identifies it.

    The sibling of :class:`PredictionRequestRecord`, and the division of
    labour between them is the point: a request records *a job* - who asked,
    when, its lease, its attempts, its result payload - while a row here
    records *a fact about a place and a month*, independent of who asked for
    it or on which day.

    That split exists because request identity legitimately includes the
    requester and the submission date (see ``request_key``), so the same month
    forks a new request row per user per day. Reading predictions out of those
    rows meant scanning every completed request for a user and filtering in
    Python, and meant one planner could never see a month another had already
    computed. The grain below is the answer to "has this month been computed?"
    in a form SQL can answer.

    Deliberately carries no ``requested_by_user_id``: a result is shared.
    ``health_impact`` is left alone for the exposure-response direction it was
    designed for - its grain has no outcome, and it cannot be written at all
    without a fitted ERF row.
    """

    __tablename__ = "prediction_result"

    id: Mapped[int] = mapped_column(primary_key=True)
    admin_unit_id: Mapped[int] = mapped_column(
        ForeignKey("admin_unit.id", ondelete="CASCADE"), nullable=False
    )
    outcome: Mapped[str] = mapped_column(String(64), nullable=False)
    model_release_id: Mapped[str] = mapped_column(
        ForeignKey("model_release.id"), nullable=False
    )
    valid_month: Mapped[date] = mapped_column(Date, nullable=False)
    scenario: Mapped[str] = mapped_column(String(32), nullable=False)
    horizon: Mapped[str] = mapped_column(String(16), nullable=False)
    # Part of the grain: a prediction for the middle trimester is a different
    # prediction from one for the final trimester, and leaving it out would
    # let one silently overwrite the other. ``0`` means the model has no
    # pregnancy window at all (under five), rather than NULL - Postgres treats
    # NULLs as distinct in a unique constraint, so a nullable column here
    # would stop the grain from constraining anything for those models.
    pregnancy_window: Mapped[int] = mapped_column(
        nullable=False, default=0, server_default="0"
    )

    # Floats, not milli-integers: the scorer returns floats and the dashboard
    # renders them, so rounding on the way in would make the stored number
    # disagree with the one already shown.
    odds_ratio: Mapped[float] = mapped_column(Float, nullable=False)
    ci95_low: Mapped[float] = mapped_column(Float, nullable=False)
    ci95_high: Mapped[float] = mapped_column(Float, nullable=False)
    # Computed once, with the below-reference clamp applied, so the stored
    # value is the value on screen rather than a second opinion.
    attributable_fraction_milli: Mapped[int] = mapped_column(nullable=False)

    reference_temperature_c: Mapped[float | None] = mapped_column(Float)
    reference_kind: Mapped[str | None] = mapped_column(String(32))
    on_training_support: Mapped[bool] = mapped_column(nullable=False, default=True)
    warning: Mapped[str | None] = mapped_column(Text)

    model_version: Mapped[str] = mapped_column(String(64), nullable=False)
    model_artifact_sha256: Mapped[str | None] = mapped_column(String(64))
    n_training: Mapped[int | None] = mapped_column()
    n_events: Mapped[int | None] = mapped_column()
    n_subjects: Mapped[int | None] = mapped_column()
    # The exposure vector scored, lag 0 first - three months for low birth
    # weight, four days for under five - and the observed days behind it when
    # the model reads days.
    exposure_values_c: Mapped[list] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"), nullable=False, default=list
    )
    exposure_dates: Mapped[list] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"), nullable=False, default=list
    )
    input_statistic: Mapped[str | None] = mapped_column(String(64))
    data_label: Mapped[DataLabel] = mapped_column(
        Enum(DataLabel, name="data_label"), nullable=False
    )

    climate_input_window_id: Mapped[int | None] = mapped_column(
        ForeignKey("climate_input_window.id")
    )
    # Which job produced this, so a number on screen can be traced back to its
    # run, its lease and its raw result payload.
    prediction_request_id: Mapped[int | None] = mapped_column(
        ForeignKey("prediction_request.id", ondelete="SET NULL")
    )
    computed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    admin_unit: Mapped[AdminUnit] = relationship()

    __table_args__ = (
        UniqueConstraint(
            "admin_unit_id",
            "outcome",
            "model_release_id",
            "valid_month",
            "scenario",
            "horizon",
            "pregnancy_window",
            name="uq_prediction_result_grain",
        ),
        Index(
            "ix_prediction_result_dashboard_read",
            "admin_unit_id",
            "outcome",
            "valid_month",
        ),
    )


class ClimateIngestionJob(Base):
    """One operator-triggered climate pull, so it can be watched.

    Climate used to arrive only as a side effect of asking for a prediction,
    which made a slow Copernicus queue look like a broken dashboard. This is
    the same work asked for deliberately, with somewhere for the UI to read
    progress from - the API cannot hold the request open while it runs,
    because the web proxy times out after 15 seconds and a pull takes minutes.

    Scoped to a country rather than an area: one download covers every
    deployed area in it, which is the whole reason the bulk path exists.
    """

    __tablename__ = "climate_ingestion_job"

    id: Mapped[int] = mapped_column(primary_key=True)
    country_code: Mapped[str] = mapped_column(String(8), nullable=False)
    #: Months requested, as "YYYY-MM" strings, oldest first.
    months: Mapped[list] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"), nullable=False, default=list
    )
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="queued", server_default="queued"
    )
    stage: Mapped[str] = mapped_column(
        String(32), nullable=False, default="queued", server_default="queued"
    )
    #: Progress, so a country of 47 areas does not look stalled while it works.
    areas_total: Mapped[int] = mapped_column(nullable=False, default=0)
    areas_done: Mapped[int] = mapped_column(nullable=False, default=0)
    climate_run_id: Mapped[int | None] = mapped_column(
        ForeignKey("climate_run.id", ondelete="SET NULL")
    )
    requested_by_user_id: Mapped[str | None] = mapped_column(String(128))
    dagster_run_id: Mapped[str | None] = mapped_column(String(64))
    error_code: Mapped[str | None] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint(
            "status IN ('queued','running','completed','failed')",
            name="ck_climate_ingestion_job_status",
        ),
        Index(
            "ix_climate_ingestion_job_live",
            "country_code",
            "status",
        ),
    )


class LearningTrack(Base):
    """One stop on the Learning Hub pathway.

    The eight tracks are an ordered curriculum: a planner who works through
    them in ``position`` order meets the climate-health link before the
    evidence, the evidence before the funding argument, and the funding
    argument before the action. Seeded from ``chart/learning/seed.json``;
    ``slug`` is the natural identity that survives a reseed.
    """

    __tablename__ = "learning_track"

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(160), nullable=False, unique=True)
    title: Mapped[str] = mapped_column(String(256), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    position: Mapped[int] = mapped_column(nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class LearningResource(Base):
    """A curated item in the Learning Hub catalogue.

    Mostly embeddable videos, but the source reference sheet also carries
    courses, journal articles, reports and resource portals, so ``kind``
    decides whether the web app renders a player or an outbound link card.

    ``embed_status`` is a publish gate rather than a hint: only
    ``embeddable`` rows may be played inline, because the rest have not been
    checked for permission to reframe them.

    ``tracks`` and ``tags`` are denormalised label arrays. The taxonomy is
    derived from them at read time instead of being stored in join tables.
    """

    __tablename__ = "learning_resource"

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(160), nullable=False, unique=True)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    canonical_url: Mapped[str] = mapped_column(Text, nullable=False)
    youtube_id: Mapped[str | None] = mapped_column(String(32))
    kind: Mapped[str] = mapped_column(String(32), nullable=False, default="video")
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    provider: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    objectives: Mapped[str] = mapped_column(Text, nullable=False, default="")
    audience_summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    location_label: Mapped[str] = mapped_column(String(256), nullable=False, default="")
    # JSONB on Postgres (matches migration 020); portable JSON on SQLite so
    # unit tests that hit Base.metadata.create_all can render the table.
    countries: Mapped[list] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"), nullable=False, default=list
    )
    languages: Mapped[list] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"), nullable=False, default=list
    )
    duration_seconds: Mapped[int | None] = mapped_column(Integer)
    duration_label: Mapped[str | None] = mapped_column(String(64))
    format_label: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    published_on: Mapped[date | None] = mapped_column(Date)
    access_label: Mapped[str] = mapped_column(Text, nullable=False, default="")
    embed_status: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default="open_unverified"
    )
    tracks: Mapped[list] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"), nullable=False, default=list
    )
    tags: Mapped[list] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"), nullable=False, default=list
    )
    # Derived at ingest from the free text. Often empty: much of the catalogue
    # is general climate-health material that is not about one outcome.
    health_outcomes: Mapped[list] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"), nullable=False, default=list
    )
    is_published: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # The hand-picked shortlist. The hub shows only these today; the rest of
    # the catalogue is seeded and reachable through the API behind
    # ``include=all``, ready for when the wider library is opened up.
    is_featured: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    sort_weight: Mapped[int] = mapped_column(nullable=False, default=0)
    source: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default="seed"
    )
    synced_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        Index("ix_learning_resource_kind", "kind"),
        Index("ix_learning_resource_published", "is_published", "sort_weight"),
        Index("ix_learning_resource_featured", "is_featured", "sort_weight"),
    )


class LearningProgressRecord(Base):
    """How far one user has got through one resource.

    Written from the player when it closes, so ``seconds_watched`` is a
    best-effort high-water mark rather than an exact viewing log. Feeds both
    the "Continue watching" card and the per-track progress rings.
    """

    __tablename__ = "learning_progress"

    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    resource_id: Mapped[int] = mapped_column(
        ForeignKey("learning_resource.id", ondelete="CASCADE"), primary_key=True
    )
    seconds_watched: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (Index("ix_learning_progress_user", "user_id", "last_seen_at"),)


class LearningPreferenceRecord(Base):
    """What a user told us they care about, for ranking the catalogue.

    Distinct from access: a role granted at a place governs what someone may
    do, whereas ``audience_id`` is a self-declared "this is the job I am
    doing" used only to order recommendations. One row per user.
    """

    __tablename__ = "learning_preference"

    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    audience_id: Mapped[str | None] = mapped_column(String(64))
    interested_track_slugs: Mapped[list] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"), nullable=False, default=list
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class ModelDisplaySetting(Base):
    """Which model options one country offers for one outcome.

    ``settings`` only narrows what the published tables and the active model
    releases support (see ``chart.model_settings``); a missing row means the
    agreed defaults. Every write is mirrored by a ``model_settings_changed``
    audit event carrying the before and after values.
    """

    __tablename__ = "model_display_setting"

    id: Mapped[int] = mapped_column(primary_key=True)
    country_code: Mapped[str] = mapped_column(String(8), nullable=False)
    outcome: Mapped[str] = mapped_column(String(64), nullable=False)
    settings: Mapped[dict] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"), nullable=False
    )
    updated_by_user_id: Mapped[str | None] = mapped_column(
        String(128), ForeignKey("users.id", ondelete="SET NULL")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        UniqueConstraint(
            "country_code", "outcome", name="uq_model_display_setting_country_outcome"
        ),
    )


_JSON = JSON().with_variant(JSONB(), "postgresql")


class VraIndicator(Base):
    """One indicator in the vulnerability and resilience catalogue.

    Synced from ``chart/vra/catalogue.json``; ``code`` is the stable key. The
    direction is always relative to risk: +1 means more of it is worse.
    """

    __tablename__ = "vra_indicator"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    component: Mapped[str] = mapped_column(String(32), nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(256), nullable=False)
    unit: Mapped[str] = mapped_column(String(64), nullable=False)
    direction_to_risk: Mapped[int] = mapped_column(nullable=False)
    route: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    ceew_ref: Mapped[str | None] = mapped_column(String(64))
    catalogue_version: Mapped[str] = mapped_column(String(64), nullable=False)
    synced_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class VraIngestion(Base):
    """One checked CSV upload of indicator values for a frame's areas."""

    __tablename__ = "vra_ingestion"

    id: Mapped[int] = mapped_column(primary_key=True)
    frame_geography_id: Mapped[str] = mapped_column(
        ForeignKey("geographies.id", ondelete="CASCADE"), nullable=False
    )
    route: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    file_name: Mapped[str | None] = mapped_column(String(256))
    file_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    rows_accepted: Mapped[int] = mapped_column(nullable=False)
    rows_rejected: Mapped[int] = mapped_column(nullable=False)
    rejections: Mapped[list] = mapped_column(_JSON, nullable=False, default=list)
    requested_by: Mapped[str | None] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (Index("ix_vra_ingestion_frame", "frame_geography_id", "id"),)


class VraIndicatorValue(Base):
    """One indicator value for one area and vintage, with where it came from.

    Uploaded values carry the row's source and the ingestion; values CHART
    computes from climate data carry the ``climate_run`` they were read from.
    """

    __tablename__ = "vra_indicator_value"

    id: Mapped[int] = mapped_column(primary_key=True)
    indicator_id: Mapped[int] = mapped_column(
        ForeignKey("vra_indicator.id", ondelete="CASCADE"), nullable=False
    )
    admin_unit_id: Mapped[int] = mapped_column(
        ForeignKey("admin_unit.id", ondelete="CASCADE"), nullable=False
    )
    vintage: Mapped[str] = mapped_column(String(32), nullable=False)
    value: Mapped[float] = mapped_column(Float, nullable=False)
    #: "observed" for uploads, "computed" for values derived by CHART.
    method: Mapped[str] = mapped_column(String(32), nullable=False)
    quality_flags: Mapped[dict] = mapped_column(_JSON, nullable=False, default=dict)
    source_name: Mapped[str | None] = mapped_column(String(256))
    source_url: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    ingestion_id: Mapped[int | None] = mapped_column(
        ForeignKey("vra_ingestion.id", ondelete="SET NULL")
    )
    climate_run_id: Mapped[int | None] = mapped_column(
        ForeignKey("climate_run.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        UniqueConstraint(
            "indicator_id",
            "admin_unit_id",
            "vintage",
            name="uq_vra_indicator_value_grain",
        ),
        Index("ix_vra_indicator_value_admin_unit", "admin_unit_id"),
    )


class VraRun(Base):
    """One scoring of a frame's child areas, with everything needed to redo it."""

    __tablename__ = "vra_run"

    id: Mapped[int] = mapped_column(primary_key=True)
    frame_geography_id: Mapped[str] = mapped_column(
        ForeignKey("geographies.id", ondelete="CASCADE"), nullable=False
    )
    method_version: Mapped[str] = mapped_column(String(32), nullable=False)
    catalogue_version: Mapped[str] = mapped_column(String(64), nullable=False)
    #: Percentiles, coverage rule, floor, per-indicator bounds and class breaks.
    params: Mapped[dict] = mapped_column(_JSON, nullable=False)
    input_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    output_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[str | None] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (Index("ix_vra_run_frame", "frame_geography_id", "id"),)


class VraResult(Base):
    """One area's component scores, risk, class and drivers in one run."""

    __tablename__ = "vra_result"

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(
        ForeignKey("vra_run.id", ondelete="CASCADE"), nullable=False
    )
    admin_unit_id: Mapped[int] = mapped_column(
        ForeignKey("admin_unit.id", ondelete="CASCADE"), nullable=False
    )
    hazard: Mapped[float | None] = mapped_column(Float)
    exposure: Mapped[float | None] = mapped_column(Float)
    sensitivity: Mapped[float | None] = mapped_column(Float)
    adaptive_capacity: Mapped[float | None] = mapped_column(Float)
    vulnerability: Mapped[float | None] = mapped_column(Float)
    risk: Mapped[float | None] = mapped_column(Float)
    risk_class: Mapped[str | None] = mapped_column(String(16))
    rank: Mapped[int | None] = mapped_column()
    missing_reason: Mapped[str | None] = mapped_column(String(32))
    coverage: Mapped[dict] = mapped_column(_JSON, nullable=False, default=dict)
    drivers: Mapped[list] = mapped_column(_JSON, nullable=False, default=list)

    __table_args__ = (
        UniqueConstraint("run_id", "admin_unit_id", name="uq_vra_result_area"),
    )


class VraResultIndicator(Base):
    """One indicator's raw value, score and contribution for one area in a run."""

    __tablename__ = "vra_result_indicator"

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(
        ForeignKey("vra_run.id", ondelete="CASCADE"), nullable=False
    )
    admin_unit_id: Mapped[int] = mapped_column(
        ForeignKey("admin_unit.id", ondelete="CASCADE"), nullable=False
    )
    indicator_id: Mapped[int] = mapped_column(
        ForeignKey("vra_indicator.id", ondelete="CASCADE"), nullable=False
    )
    value_id: Mapped[int | None] = mapped_column(
        ForeignKey("vra_indicator_value.id", ondelete="SET NULL")
    )
    vintage: Mapped[str | None] = mapped_column(String(32))
    raw: Mapped[float | None] = mapped_column(Float)
    normalised: Mapped[float | None] = mapped_column(Float)
    weight: Mapped[float | None] = mapped_column(Float)
    contribution: Mapped[float | None] = mapped_column(Float)
    excluded_reason: Mapped[str | None] = mapped_column(String(32))

    __table_args__ = (
        UniqueConstraint(
            "run_id",
            "admin_unit_id",
            "indicator_id",
            name="uq_vra_result_indicator_grain",
        ),
    )


class SavedPlan(Base):
    """A dashboard view one user saved to plan from.

    ``choices`` are the dashboard selections that reopen the view, resolved
    by the API at save time. ``figure`` is the estimate the published model
    gave for them then, so a plan keeps the modelling it was made from even
    after a newer release replaces it. Plans are private to their owner.

    The Configure plan wizard fills in the rest step by step: a ``draft``
    until it is saved, the dates it runs between and the hazard and health
    outcomes it addresses.
    """

    __tablename__ = "saved_plan"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    geography_id: Mapped[str] = mapped_column(
        ForeignKey("geographies.id", ondelete="CASCADE"), nullable=False
    )
    admin_unit_id: Mapped[str | None] = mapped_column(
        ForeignKey("geographies.id", ondelete="CASCADE")
    )
    outcome: Mapped[str] = mapped_column(String(64), nullable=False)
    choices: Mapped[dict] = mapped_column(_JSON, nullable=False)
    figure: Mapped[dict] = mapped_column(_JSON, nullable=False)
    # The last generated insight with the provider, model and ranking it was
    # written for; reused until any of them changes, so a page view does not
    # call the language model again.
    insight: Mapped[dict | None] = mapped_column(_JSON)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="saved", server_default="saved"
    )
    start_date: Mapped[date | None] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    hazard: Mapped[str] = mapped_column(String(64), nullable=False)
    outcomes: Mapped[list] = mapped_column(_JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        Index("ix_saved_plan_user", "user_id", "created_at"),
        CheckConstraint("status IN ('draft', 'saved')", name="ck_saved_plan_status"),
        CheckConstraint(
            "(start_date IS NULL) = (end_date IS NULL) AND end_date >= start_date",
            name="ck_saved_plan_timeline",
        ),
    )


class PlanDistrict(Base):
    """A district a plan focuses on, chosen in the Configure plan wizard.

    ``rank``, ``value_percent`` and ``source`` are the ranking the planner
    chose from (the published outlook, else the observed risk map), kept so
    the plan's report shows the figures it was made with.
    """

    __tablename__ = "plan_district"

    plan_id: Mapped[str] = mapped_column(
        ForeignKey("saved_plan.id", ondelete="CASCADE"), primary_key=True
    )
    geography_id: Mapped[str] = mapped_column(
        ForeignKey("geographies.id", ondelete="CASCADE"), primary_key=True
    )
    rank: Mapped[int | None] = mapped_column(Integer)
    value_percent: Mapped[float | None] = mapped_column(Float)
    suggested: Mapped[bool] = mapped_column(Boolean, nullable=False)
    source: Mapped[str] = mapped_column(String(16), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        CheckConstraint(
            "source IN ('projection', 'observed')", name="ck_plan_district_source"
        ),
    )


class PlanAction(Base):
    """An action a plan includes (Configure plan, step 4).

    ``action_id`` is the action feed's id; the title, seasons and cost are
    copied in, since the feed changes after the plan is made. The owner is a
    department of the plan's country.
    """

    __tablename__ = "plan_action"

    plan_id: Mapped[str] = mapped_column(
        ForeignKey("saved_plan.id", ondelete="CASCADE"), primary_key=True
    )
    action_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    seasons: Mapped[list] = mapped_column(_JSON, nullable=False)
    cost_level: Mapped[str | None] = mapped_column(String(64))
    rank: Mapped[int] = mapped_column(Integer, nullable=False)
    owner_department_id: Mapped[int | None] = mapped_column(
        ForeignKey("department.id", ondelete="SET NULL")
    )
    due_date: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class RecommendationSetting(Base):
    """How the installation ranks actions and writes the insight beside them.

    One row (id 1); no row means the rules ranking and the template insight.
    Credentials never live here: provider keys and endpoints come from the
    server environment (see ``chart.recommendations.providers``).
    """

    __tablename__ = "recommendation_setting"

    id: Mapped[int] = mapped_column(primary_key=True)
    ranker: Mapped[str] = mapped_column(String(32), nullable=False)
    insight_provider: Mapped[str] = mapped_column(String(32), nullable=False)
    insight_model: Mapped[str | None] = mapped_column(String(200))
    updated_by_user_id: Mapped[str | None] = mapped_column(
        String(128), ForeignKey("users.id", ondelete="SET NULL")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class HeatSeasonSetting(Base):
    """A place's heat-season calendar: before, during and after months.

    ``months`` holds one letter per calendar month, January first: ``b``
    before (preparation), ``d`` during (response), ``a`` after (review) or
    ``o`` outside the cycle. A place without a row inherits its nearest
    ancestor's; a country without one uses its official season
    (``chart.heat_seasons``).
    """

    __tablename__ = "heat_season_setting"

    geography_id: Mapped[str] = mapped_column(
        String(128), ForeignKey("geographies.id", ondelete="CASCADE"), primary_key=True
    )
    months: Mapped[str] = mapped_column(String(12), nullable=False)
    source: Mapped[str | None] = mapped_column(String(200))
    updated_by_user_id: Mapped[str | None] = mapped_column(
        String(128), ForeignKey("users.id", ondelete="SET NULL")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        # Portable for the SQLite test stores; migration 033 checks the
        # letters too on PostgreSQL, and the service validates the cycle.
        CheckConstraint("length(months) = 12", name="ck_heat_season_months"),
    )


class Department(Base):
    """A department taking part in planning in a workspace (Health, Water, …).

    Rows, never an enum: a workspace starts with a seeded list and its
    members add, rename and archive their own (docs/access-control.md).
    """

    __tablename__ = "department"

    id: Mapped[int] = mapped_column(primary_key=True)
    country_code: Mapped[str] = mapped_column(String(8), nullable=False)
    workspace_id: Mapped[str | None] = mapped_column(
        String(128), ForeignKey("workspaces.id", ondelete="CASCADE")
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by_user_id: Mapped[str | None] = mapped_column(
        String(128), ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        Index("department_country_name_unique", "country_code", "name", unique=True),
    )


class AccessRole(Base):
    """A named bundle of capability levels in a workspace (Planning lead, …)."""

    __tablename__ = "access_role"

    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[str] = mapped_column(
        String(128), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    key: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        Index("access_role_workspace_key_unique", "workspace_id", "key", unique=True),
    )


class AccessRoleCapability(Base):
    """A role's level (read, write or manage) on one module."""

    __tablename__ = "access_role_capability"

    role_id: Mapped[int] = mapped_column(
        ForeignKey("access_role.id", ondelete="CASCADE"), primary_key=True
    )
    module: Mapped[str] = mapped_column(String(32), primary_key=True)
    level: Mapped[str] = mapped_column(String(16), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "level IN ('read', 'write', 'manage')", name="ck_access_role_level"
        ),
    )


class Membership(Base):
    """A person's standing in a workspace: their grants and departments."""

    __tablename__ = "membership"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(
        String(128), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    workspace_id: Mapped[str] = mapped_column(
        String(128), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    invited_by_user_id: Mapped[str | None] = mapped_column(
        String(128), ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        Index(
            "membership_user_workspace_unique", "user_id", "workspace_id", unique=True
        ),
        CheckConstraint(
            "status IN ('active', 'disabled')", name="ck_membership_status"
        ),
    )


class MembershipGrant(Base):
    """A role at a place: covers the geography and everything below it."""

    __tablename__ = "membership_grant"

    id: Mapped[int] = mapped_column(primary_key=True)
    membership_id: Mapped[int] = mapped_column(
        ForeignKey("membership.id", ondelete="CASCADE"), nullable=False
    )
    role_id: Mapped[int] = mapped_column(
        # Checked at commit (migration 035).
        ForeignKey("access_role.id", deferrable=True, initially="DEFERRED"),
        nullable=False,
    )
    geography_id: Mapped[str] = mapped_column(
        String(128), ForeignKey("geographies.id", ondelete="CASCADE"), nullable=False
    )

    __table_args__ = (
        Index(
            "membership_grant_place_unique",
            "membership_id",
            "geography_id",
            unique=True,
        ),
    )


class MembershipDepartment(Base):
    """The departments a member works in, within their workspace."""

    __tablename__ = "membership_department"

    membership_id: Mapped[int] = mapped_column(
        ForeignKey("membership.id", ondelete="CASCADE"), primary_key=True
    )
    department_id: Mapped[int] = mapped_column(
        ForeignKey("department.id", ondelete="CASCADE"), primary_key=True
    )


class DepartmentOwnership(Base):
    """A data source or VRA indicator group a department owns for writes."""

    __tablename__ = "department_ownership"

    id: Mapped[int] = mapped_column(primary_key=True)
    department_id: Mapped[int] = mapped_column(
        ForeignKey("department.id", ondelete="CASCADE"), nullable=False
    )
    resource_kind: Mapped[str] = mapped_column(String(32), nullable=False)
    resource_key: Mapped[str] = mapped_column(String(128), nullable=False)

    __table_args__ = (
        Index(
            "department_ownership_unique",
            "department_id",
            "resource_kind",
            "resource_key",
            unique=True,
        ),
        Index("department_ownership_resource_idx", "resource_kind", "resource_key"),
        CheckConstraint(
            "resource_kind IN ('data_source', 'vra_indicator_group')",
            name="ck_department_ownership_kind",
        ),
    )


class Invitation(Base):
    """An invitation to join a workspace with the grants and departments set."""

    __tablename__ = "invitation"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(
        String(128), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    email: Mapped[str] = mapped_column(String(256), nullable=False)
    #: The name the inviter typed, for the account a resend may recreate.
    name: Mapped[str | None] = mapped_column(String(256))
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    invited_by_user_id: Mapped[str | None] = mapped_column(
        String(128), ForeignKey("users.id", ondelete="SET NULL")
    )
    user_id: Mapped[str | None] = mapped_column(
        String(128), ForeignKey("users.id", ondelete="SET NULL")
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        Index("invitation_workspace_email_idx", "workspace_id", "email"),
        CheckConstraint(
            "status IN ('pending', 'accepted', 'revoked', 'expired')",
            name="ck_invitation_status",
        ),
    )


class InvitationGrant(Base):
    """A role at a place that an invitation gives once accepted."""

    __tablename__ = "invitation_grant"

    invitation_id: Mapped[str] = mapped_column(
        ForeignKey("invitation.id", ondelete="CASCADE"), primary_key=True
    )
    geography_id: Mapped[str] = mapped_column(
        String(128), ForeignKey("geographies.id", ondelete="CASCADE"), primary_key=True
    )
    role_id: Mapped[int] = mapped_column(
        ForeignKey("access_role.id", ondelete="CASCADE"), nullable=False
    )


class InvitationDepartment(Base):
    """A department an invitation places the person in once accepted."""

    __tablename__ = "invitation_department"

    invitation_id: Mapped[str] = mapped_column(
        ForeignKey("invitation.id", ondelete="CASCADE"), primary_key=True
    )
    department_id: Mapped[int] = mapped_column(
        ForeignKey("department.id", ondelete="CASCADE"), primary_key=True
    )


class TelemetryInstallation(Base):
    """The latest report of one installation that opted in to telemetry.

    Filled only on the server that counts installations (docs/telemetry.md).
    """

    __tablename__ = "telemetry_installation"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    version: Mapped[str] = mapped_column(String(32), nullable=False)
    schema_revision: Mapped[str] = mapped_column(String(64), nullable=False)
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
