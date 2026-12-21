"""End-to-end tests for the vulnerability and resilience assessment (VRA).

Everything goes through the FastAPI app and a real database: CSV uploads,
scoring runs with CEEW's method (``ceew-v1``), and the assessment, map,
matrix, drill-down and coverage reads. The database is a SQLite file per test
(with the two PostGIS display functions registered as pass-throughs, as in
``test_risk_map``), or a migrated PostgreSQL/PostGIS database when
``CHART_E2E_DATABASE_URL`` is set.

The scoring fixture is small enough to check by hand. Five Madhya Pradesh
divisions; every indicator is min-max scaled across the divisions that have
it, a constant one scores 1, a component is the sum of its scores scaled
again, V = (S + 0.001) / (AC + 0.01) and risk = (H + 0.001)(E + 0.001)V,
scaled again. Ujjain has the least adaptive capacity (AC = 0), so its V is
about 57 and it ranks first. The regression at the end uploads CEEW's own
Madhya Pradesh file and requires CHART's run to equal CEEW's workbook.
"""

from __future__ import annotations

import csv
import io
import json
import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, func, select

from chart.api.app import app
from chart.auth.schemas import CurrentUserContext
from chart.auth.service import require_current_user, require_reader

from access_support import member
from chart.setup.service import restore_deployed_models
from chart.shared.db import session as db_session
from chart.shared.db.base import Base
from chart.shared.db.models import (
    Department,
    DepartmentOwnership,
    AdminUnit,
    AppGeography,
    CountryGeoConfig,
    Geography,
    VraIndicator,
    VraIndicatorValue,
    VraIngestion,
    VraResultIndicator,
    VraRun,
)

MP = "geo-in-madhya-pradesh"
KE = "geo-ke"
DIVISIONS = ("bhopal", "indore", "rewa", "sagar", "ujjain")
COUNTIES = ("kajiado", "narok", "turkana")
DATA = Path(__file__).resolve().parents[2] / "pipelines" / "vra" / "data" / "mp-ceew"
# CEEW's workbook and the files built from it are partner data and are not in
# the repository. Point CHART_PARTNER_DATA at a private copy (see
# pipelines/vra/data/mp-ceew/README.md) to run the tests that need them.
PARTNER = Path(os.environ.get("CHART_PARTNER_DATA", "/nonexistent")) / "mp-ceew"
needs_ceew = pytest.mark.skipif(
    not (PARTNER / "mp_ceew_vra.csv").exists(),
    reason="CEEW partner data not available; set CHART_PARTNER_DATA",
)


def division(code: str) -> str:
    return f"{MP}-division-{code}"


ADMIN = member("admin", "workspace_admin", ["/india", "/kenya"])
PLANNER = member("planner", "planning_lead", ["/india/madhya-pradesh"])
KENYA_ADMIN = member("kenya-admin", "workspace_admin", ["/kenya"])


def _square(index: int, postgres: bool) -> str:
    west, south = 74.0 + index, 21.0
    ring = [
        (west, south),
        (west + 1, south),
        (west + 1, south + 1),
        (west, south + 1),
        (west, south),
    ]
    if postgres:
        points = ", ".join(f"{x} {y}" for x, y in ring)
        return f"SRID=4326;MULTIPOLYGON((({points})))"
    return json.dumps({"type": "Polygon", "coordinates": [[list(p) for p in ring]]})


def _seed_places(session, postgres: bool) -> None:
    session.add_all(
        CountryGeoConfig(country_code=country, level_key=level, level_label=label)
        for country, level, label in (
            ("IN", "state", "State"),
            ("IN", "geo_level_1", "Division"),
            ("IN", "district", "District"),
            ("KE", "country", "Country"),
            ("KE", "geo_level_1", "County"),
        )
    )
    session.flush()
    for slug, country, name, root, root_path, children, label in (
        (
            "in-mp",
            "India",
            "Madhya Pradesh",
            MP,
            "/india/madhya-pradesh",
            DIVISIONS,
            "Division",
        ),
        ("ke", "Kenya", "Kenya", KE, "/kenya", COUNTIES, "County"),
    ):
        geography = Geography(slug=slug, country=country, name=name)
        session.add(geography)
        session.flush()
        country_code = "IN" if slug == "in-mp" else "KE"
        session.add(
            AppGeography(
                id=root,
                country_code=country_code,
                level="country" if country_code == "KE" else "state",
                level_label="Country" if country_code == "KE" else "State",
                name=name,
                path=root_path,
            )
        )
        session.flush()
        for index, code in enumerate(children):
            child_id = division(code) if country_code == "IN" else f"{KE}-{code}"
            session.add(
                AppGeography(
                    id=child_id,
                    country_code=country_code,
                    level="geo_level_1",
                    level_label=label,
                    name=code.title(),
                    parent_id=root,
                    path=f"{root_path}/{code}",
                    sort_order=index,
                )
            )
            session.flush()
            session.add(
                AdminUnit(
                    geography_id=geography.id,
                    app_geography_id=child_id,
                    level=label.lower(),
                    code=code,
                    name=code.title(),
                    bbox_west=74.0 + index,
                    bbox_south=21.0,
                    bbox_east=75.0 + index,
                    bbox_north=22.0,
                    boundary=_square(index, postgres),
                )
            )
    session.commit()


@pytest.fixture
def factory(tmp_path, monkeypatch):
    url = os.getenv("CHART_E2E_DATABASE_URL") or f"sqlite:///{tmp_path / 'vra.db'}"
    postgres = url.startswith("postgresql")
    monkeypatch.setenv("DATABASE_URL", url)
    engine = db_session.get_engine(url)
    if postgres:
        # A migrated, disposable database: start every test from empty tables.
        with engine.begin() as connection:
            for table in reversed(Base.metadata.sorted_tables):
                connection.execute(table.delete())
    else:

        @event.listens_for(engine, "connect")
        def _register_geometry_stubs(dbapi_connection, _record):
            for name in ("ST_SimplifyPreserveTopology", "SimplifyPreserveTopology"):
                dbapi_connection.create_function(name, 2, lambda geometry, _t: geometry)
            for name in ("ST_AsGeoJSON", "AsGeoJSON"):
                dbapi_connection.create_function(name, 1, lambda geometry: geometry)

        Base.metadata.create_all(engine)
    session_factory = db_session.get_session_factory(url)
    with session_factory() as session:
        _seed_places(session, postgres)
    yield session_factory
    db_session.dispose_engines()


@pytest.fixture
def as_user(factory) -> Iterator:
    """Sign in as a given user for the following requests."""

    current = {"user": ADMIN}
    app.dependency_overrides[require_current_user] = lambda: current["user"]
    app.dependency_overrides[require_reader] = app.dependency_overrides[
        require_current_user
    ]

    def switch(user: CurrentUserContext) -> TestClient:
        current["user"] = user
        return TestClient(app)

    try:
        yield switch
    finally:
        app.dependency_overrides.pop(require_current_user, None)
        app.dependency_overrides.pop(require_reader, None)


def _csv(rows: list[tuple]) -> str:
    lines = [
        "area_code,area_name,indicator_code,value,vintage,source_name,source_url,notes"
    ]
    for row in rows:
        lines.append(",".join(str(v) for v in row))
    return "\n".join(lines) + "\n"


def _row(area, indicator, value, vintage="2011", source="Census of India 2011"):
    return (
        area,
        area.title(),
        indicator,
        value,
        vintage,
        source,
        "https://example.org/census",
        "",
    )


def _fixture_rows() -> list[tuple]:
    """Hand-checkable values; see the module docstring for the method."""
    rows = []
    for step, area in enumerate(DIVISIONS):
        rows += [
            _row(area, "haz.flood_events", (0, 1, 2, 4, 3)[step], "1970-2024", "EM-DAT"),
            # The same everywhere: a constant indicator scores 1.
            _row(area, "haz.heat_index_days", 40, "2015-2024", "IMDAA"),
            _row(area, "exp.population_density", 100 * (step + 1)),
            _row(area, "sens.disability_share", step + 1),
            # More schooling is more capacity: scored as it is.
            _row(area, "ac.women_10yr_schooling", 50 - 10 * step, "2019-21", "NFHS-5"),
            # A higher delivery cost is less capacity: flipped.
            _row(area, "ac.oop_delivery_public", (1000, 2000, 3000, 5000, 5000)[step],
                 "2019-21", "NFHS-5"),
        ]  # fmt: skip
    # Only two areas have it; the others add nothing to their sensitivity sum.
    rows += [
        _row("rewa", "sens.slum_population_share", 10),
        _row("sagar", "sens.slum_population_share", 20),
    ]
    return rows


def _upload(client: TestClient, body: str, geography: str = MP, name="values.csv"):
    return client.post(
        f"/vra/{geography}/values?file_name={name}",
        content=body.encode("utf-8"),
        headers={"content-type": "text/csv"},
    )


def _prepared(as_user, factory) -> TestClient:
    client = as_user(ADMIN)
    response = _upload(client, _csv(_fixture_rows()))
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "completed"
    return client


def _retired_indicator(factory, code: str = "sens.hiv_prevalence") -> None:
    """An indicator an earlier catalogue listed and this one does not."""

    with factory() as session:
        session.add(
            VraIndicator(
                code=code,
                component="sensitivity",
                category="Population health",
                name="HIV prevalence",
                unit="%",
                direction_to_risk=1,
                route="upload",
                status="included",
                rationale="Listed by an earlier catalogue.",
                catalogue_version="vra-catalogue-old",
            )
        )
        session.commit()


# --- catalogue -------------------------------------------------------------


def _catalogue_file() -> list[dict]:
    path = Path(__file__).resolve().parents[1] / "chart" / "vra" / "catalogue.json"
    return json.loads(path.read_text())["indicators"]


def test_catalogue_lists_ceews_indicators(as_user) -> None:
    response = as_user(PLANNER).get("/vra/indicators")

    assert response.status_code == 200
    items = {item["code"]: item for item in response.json()["items"]}
    listed = _catalogue_file()
    assert set(items) == {i["code"] for i in listed}
    assert len(items) == 55
    # One CHART code per CEEW code, every one of CEEW's four tabs.
    assert len({i["ceew_ref"] for i in listed}) == 55
    counts = {
        c: sum(i["component"] == c for i in items.values())
        for c in ("hazard", "exposure", "sensitivity", "adaptive_capacity")
    }
    assert counts == {
        "hazard": 11,
        "exposure": 5,
        "sensitivity": 18,
        "adaptive_capacity": 21,
    }
    # Directions follow CEEW's Direct/Inverse: +1 means more of it is more risk.
    assert items["ac.women_10yr_schooling"]["direction_to_risk"] == -1
    assert items["ac.oop_delivery_public"]["direction_to_risk"] == 1
    assert items["sens.green_space_per_person"]["direction_to_risk"] == -1
    assert items["haz.extreme_hot_days_change"]["direction_to_risk"] == 1
    assert {i["status"] for i in items.values()} == {"included"}
    assert {i["route"] for i in items.values()} == {"upload"}
    assert all(item["rationale"] and item["uploadable"] for item in items.values())


def test_startup_sync_is_idempotent_restores_edits_and_retires_old_codes(
    as_user, factory
) -> None:
    restore_deployed_models(session_factory=factory)
    _retired_indicator(factory)
    with factory() as session:
        row = session.scalar(
            select(VraIndicator).where(VraIndicator.code == "exp.population_density")
        )
        row.name = "edited"
        session.commit()
    restore_deployed_models(session_factory=factory)

    with factory() as session:
        assert session.scalar(select(func.count()).select_from(VraIndicator)) == 56
        row = session.scalar(
            select(VraIndicator).where(VraIndicator.code == "exp.population_density")
        )
        assert row.name.startswith("Population density")
        retired = session.scalar(
            select(VraIndicator).where(VraIndicator.code == "sens.hiv_prevalence")
        )
        assert retired.status == "dropped"
        unit_id = session.scalar(select(AdminUnit.id).where(AdminUnit.code == "bhopal"))
        # A value stored before it was retired is kept but never scored.
        session.add(
            VraIndicatorValue(
                indicator_id=retired.id,
                admin_unit_id=unit_id,
                vintage="2011",
                value=1.0,
                method="observed",
                quality_flags={},
            )
        )
        session.commit()

    client = _prepared(as_user, factory)
    client.post(f"/vra/{MP}/runs")
    with factory() as session:
        run = session.scalar(select(VraRun))
    assert "sens.hiv_prevalence" not in run.params["scored_indicators"]
    assert "sens.hiv_prevalence" not in run.params["bounds"]
    # Retired codes stay in the database for old values, but are no longer
    # listed, offered for upload or counted in coverage.
    items = {i["code"] for i in client.get("/vra/indicators").json()["items"]}
    assert "sens.hiv_prevalence" not in items and len(items) == 55
    coverage = client.get(f"/vra/{MP}/coverage").json()["indicators"]
    assert "sens.hiv_prevalence" not in {i["code"] for i in coverage}


# --- uploads ---------------------------------------------------------------


def test_upload_accepts_valid_rows_and_rejects_each_bad_row(as_user, factory) -> None:
    restore_deployed_models(session_factory=factory)
    _retired_indicator(factory)
    restore_deployed_models(session_factory=factory)
    client = as_user(ADMIN)
    body = _csv(
        [
            _row("bhopal", "exp.population_density", 250),  # row 2
            _row("atlantis", "exp.population_density", 1),  # 3
            _row("kajiado", "exp.population_density", 1),  # 4: a Kenyan county
            _row("bhopal", "exp.nope", 1),  # 5
            _row("bhopal", "sens.hiv_prevalence", 1),  # 6: retired, so dropped
            _row("bhopal", "sens.disability_share", "abc"),  # 7
            _row("bhopal", "sens.disability_share", 150),  # 8: not a percentage
            _row("bhopal", "sens.disability_share", 12, vintage=""),  # 9
            _row("bhopal", "exp.population_density", 260),  # 10: duplicate
            _row("indore", "sens.disability_share", ""),  # 11: blank, skipped
            _row("INDORE", "sens.disability_share", 14.5),  # 12
        ]
    )

    response = _upload(client, body, name="census.csv")

    assert response.status_code == 200, response.text
    result = response.json()
    assert (result["status"], result["rows_accepted"], result["rows_rejected"]) == (
        "completed",
        2,
        8,
    )
    reasons = {item["row"]: item["reason"] for item in result["rejections"]}
    assert sorted(reasons) == [3, 4, 5, 6, 7, 8, 9, 10]
    assert "not an area of this frame" in reasons[4]
    assert "not in the catalogue" in reasons[5]
    assert "dropped" in reasons[6]
    assert "not a number" in reasons[7]
    assert "0-100" in reasons[8]
    assert reasons[9] == "vintage is required"
    assert "duplicate" in reasons[10]

    with factory() as session:
        stored = {
            (row.vintage, row.value, row.source_name, row.ingestion_id)
            for row in session.scalars(select(VraIndicatorValue))
        }
        ingestion = session.scalar(select(VraIngestion))
    assert stored == {
        ("2011", 250.0, "Census of India 2011", result["ingestion_id"]),
        ("2011", 14.5, "Census of India 2011", result["ingestion_id"]),
    }
    assert (ingestion.file_name, ingestion.requested_by) == ("census.csv", "admin")
    assert len(ingestion.file_sha256) == 64


def test_upload_with_no_valid_row_fails_and_writes_nothing(as_user, factory) -> None:
    client = as_user(ADMIN)

    response = _upload(
        client,
        _csv([_row("atlantis", "exp.population_density", 1), _row("bhopal", "x", 2)]),
    )

    assert response.status_code == 200
    assert response.json()["status"] == "failed"
    assert response.json()["rows_accepted"] == 0
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(VraIndicatorValue)) == 0
    coverage = client.get(f"/vra/{MP}/coverage").json()
    assert coverage["ingestions"][0]["status"] == "failed"
    assert coverage["ingestions"][0]["rows_rejected"] == 2

    bad_header = _upload(client, "region,value\nbhopal,1\n")
    assert (bad_header.status_code, bad_header.json()["error"]) == (
        422,
        "VRA_CSV_HEADER_INVALID",
    )


def test_reupload_updates_in_place_and_new_vintage_is_used(as_user, factory) -> None:
    client = as_user(ADMIN)
    _upload(client, _csv([_row("bhopal", "exp.population_density", 250)]))
    _upload(client, _csv([_row("bhopal", "exp.population_density", 275)]))

    with factory() as session:
        rows = list(session.scalars(select(VraIndicatorValue)))
    assert [(row.vintage, row.value) for row in rows] == [("2011", 275.0)]

    _upload(
        client,
        _csv([_row("bhopal", "exp.population_density", 300, vintage="2025")]),
    )
    detail = client.get(f"/vra/{MP}/areas/{division('bhopal')}").json()
    density = next(
        i for i in detail["indicators"] if i["code"] == "exp.population_density"
    )
    assert (density["raw"], density["vintage"]) == (300.0, "2025")
    assert detail["area"]["missing_reason"] == "not_assessed"


def test_template_lists_every_area_and_hand_entered_indicator(as_user) -> None:
    client = as_user(ADMIN)
    indicators = client.get("/vra/indicators").json()["items"]
    expected = [i["code"] for i in indicators if i["uploadable"]]

    response = client.get(f"/vra/{MP}/template.csv")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    rows = list(csv.DictReader(io.StringIO(response.text)))
    assert list(rows[0]) == [
        "area_code",
        "area_name",
        "indicator_code",
        "value",
        "vintage",
        "source_name",
        "source_url",
        "notes",
        "indicator_name",
        "unit",
        "expected_values",
        "example_value",
    ]
    assert len(expected) == 55
    assert len(rows) == len(DIVISIONS) * len(expected)
    assert rows[0]["area_code"] == "bhopal"
    assert rows[0]["indicator_code"] == expected[0]
    assert all(row["value"] == row["vintage"] == "" for row in rows)
    assert all(
        row["unit"] and row["expected_values"] and row["example_value"] for row in rows
    )


# --- scoring ---------------------------------------------------------------

#: Hand-worked from the fixture (module docstring): component scores per area.
H = {"bhopal": 0.0, "indore": 0.25, "rewa": 0.5, "sagar": 1.0, "ujjain": 0.75}
E = {"bhopal": 0.0, "indore": 0.25, "rewa": 0.5, "sagar": 0.75, "ujjain": 1.0}
# Sensitivity sums 0, .25, .5 + 0, .75 + 1, 1 (slum only in rewa and sagar),
# scaled by the largest, 1.75.
S = {"bhopal": 0.0, "indore": 1 / 7, "rewa": 2 / 7, "sagar": 1.0, "ujjain": 4 / 7}
# Capacity sums: schooling 1, .75, .5, .25, 0 plus delivery cost flipped
# 1, .75, .5, 0, 0; scaled by the largest, 2.
AC = {"bhopal": 1.0, "indore": 0.75, "rewa": 0.5, "sagar": 0.125, "ujjain": 0.0}


def _hand_risk() -> dict[str, float]:
    ratio = {k: (S[k] + 0.001) / (AC[k] + 0.01) for k in H}
    raw = {k: (H[k] + 0.001) * (E[k] + 0.001) * ratio[k] for k in H}
    lo, hi = min(raw.values()), max(raw.values())
    return {k: (v - lo) / (hi - lo) for k, v in raw.items()}


def test_run_scores_the_hand_checked_fixture(as_user, factory) -> None:
    client = _prepared(as_user, factory)

    response = client.post(f"/vra/{MP}/runs")

    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["geography_id"], body["name"], body["area_level_label"]) == (
        MP,
        "Madhya Pradesh",
        "Division",
    )
    run = body["run"]
    assert (run["method_version"], run["weights"], run["area_count"]) == (
        "ceew-v1",
        "equal",
        5,
    )
    # flood, heat index, density, disability, slum, schooling, delivery cost.
    assert run["indicator_count"] == 7

    areas = {area["code"]: area for area in body["areas"]}
    order = ["ujjain", "sagar", "rewa", "indore", "bhopal"]
    assert [a["code"] for a in body["areas"]] == order
    risk = _hand_risk()
    for code in H:
        components = areas[code]["components"]
        assert components["hazard"] == pytest.approx(H[code])
        assert components["exposure"] == pytest.approx(E[code])
        assert components["sensitivity"] == pytest.approx(S[code])
        assert components["adaptive_capacity"] == pytest.approx(AC[code])
        assert areas[code]["risk"] == pytest.approx(risk[code])
    # Ujjain has the least capacity: its ratio is (4/7 + .001) / .01, about 57.
    assert areas["ujjain"]["components"]["vulnerability"] == pytest.approx(1.0)
    assert areas["bhopal"]["components"]["vulnerability"] == pytest.approx(0.0)
    assert (areas["ujjain"]["risk"], areas["bhopal"]["risk"]) == pytest.approx((1, 0))
    assert [areas[c]["rank"] for c in order] == [1, 2, 3, 4, 5]
    # Five quantile classes: one division each.
    assert [areas[c]["risk_class"] for c in order] == [
        "very_high",
        "high",
        "moderate",
        "low",
        "very_low",
    ]
    # The lowest risk in each class above the bottom one, lowest first.
    assert run["class_breaks"] == pytest.approx(
        [risk["indore"], risk["rewa"], risk["sagar"], risk["ujjain"]]
    )
    # Missing adds nothing: bhopal has one of the two sensitivity indicators.
    assert areas["bhopal"]["coverage"] == {
        "hazard": 1.0,
        "exposure": 1.0,
        "sensitivity": 0.5,
        "adaptive_capacity": 1.0,
    }
    # Drivers point towards risk: low capacity scores count, highest first.
    assert [d["code"] for d in areas["sagar"]["drivers"]] == [
        "ac.oop_delivery_public",
        "haz.flood_events",
        "haz.heat_index_days",
    ]
    assert areas["sagar"]["drivers"][0]["normalised"] == pytest.approx(0.0)

    with factory() as session:
        stored = session.scalar(select(VraRun))
    bounds = stored.params["bounds"]
    assert (
        bounds["exp.population_density"]["lo"],
        bounds["exp.population_density"]["hi"],
    ) == pytest.approx((100.0, 500.0))
    assert bounds["haz.drought_events"]["excluded_reason"] == "no_data"
    # The workbook's unscaled columns are kept with the run.
    raw = stored.params["raw"]["ujjain"]
    assert raw["vulnerability"] == pytest.approx((4 / 7 + 0.001) / 0.01)
    assert raw["risk"] == pytest.approx(0.751 * 1.001 * (4 / 7 + 0.001) / 0.01)


def test_area_drill_down_explains_every_indicator(as_user, factory) -> None:
    client = _prepared(as_user, factory)
    client.post(f"/vra/{MP}/runs")

    response = as_user(PLANNER).get(f"/vra/{MP}/areas/{division('sagar')}")

    assert response.status_code == 200
    body = response.json()
    assert body["area"]["rank"] == 2
    indicators = {item["code"]: item for item in body["indicators"]}
    assert len(indicators) == 55

    density = indicators["exp.population_density"]
    assert density["raw"] == 400.0 and density["vintage"] == "2011"
    assert density["normalised"] == pytest.approx(0.75)
    assert (density["weight"], density["contribution"]) == pytest.approx((1.0, 0.75))
    assert density["source_name"] == "Census of India 2011"
    assert density["method"] == "observed"
    # Capacity indicators score towards capacity: 20% schooling is 0.25.
    schooling = indicators["ac.women_10yr_schooling"]
    assert (schooling["raw"], schooling["normalised"]) == pytest.approx((20.0, 0.25))
    cost = indicators["ac.oop_delivery_public"]
    assert (cost["raw"], cost["normalised"]) == pytest.approx((5000.0, 0.0))
    heat = indicators["haz.heat_index_days"]
    assert (heat["raw"], heat["normalised"]) == pytest.approx((40.0, 1.0))
    drought = indicators["haz.drought_events"]
    assert (drought["raw"], drought["excluded_reason"]) == (None, "no_data")
    bhopal = as_user(PLANNER).get(f"/vra/{MP}/areas/{division('bhopal')}").json()
    slum = next(
        i for i in bhopal["indicators"] if i["code"] == "sens.slum_population_share"
    )
    assert (slum["raw"], slum["normalised"], slum["excluded_reason"]) == (
        None,
        None,
        "missing",
    )

    other = client.get(f"/vra/{MP}/areas/{KE}-kajiado")
    assert (other.status_code, other.json()["error"]) == (404, "VRA_AREA_NOT_FOUND")


def test_matrix_lists_every_area_against_every_indicator(as_user, factory) -> None:
    client = _prepared(as_user, factory)
    # Before a run: uploaded values, unscored.
    before = as_user(PLANNER).get(f"/vra/{MP}/matrix")
    assert before.status_code == 200, before.text
    assert before.json()["run"] is None
    sagar = next(
        a for a in before.json()["areas"] if a["geography_id"] == division("sagar")
    )
    assert sagar["values"]["exp.population_density"] == {
        "raw": 400.0,
        "normalised": None,
        "vintage": "2011",
    }

    # as_user switches the caller for every client, so run as the admin again.
    assert as_user(ADMIN).post(f"/vra/{MP}/runs").status_code == 200
    body = as_user(PLANNER).get(f"/vra/{MP}/matrix").json()

    included = [
        i
        for i in client.get("/vra/indicators").json()["items"]
        if i["status"] == "included"
    ]
    columns = {i["code"]: i for i in body["indicators"]}
    assert list(columns) == [i["code"] for i in included]
    assert columns["exp.population_density"]["category"] == "Demography"
    assert columns["haz.drought_events"]["excluded_reason"] == "no_data"
    assert columns["exp.population_density"]["excluded_reason"] is None

    assessment = as_user(PLANNER).get(f"/vra/{MP}/assessment").json()
    assert [a["geography_id"] for a in body["areas"]] == [
        a["geography_id"] for a in assessment["areas"]
    ]
    top = body["areas"][0]
    assert top["geography_id"] == division("ujjain") and top["rank"] == 1
    assert top["components"] == assessment["areas"][0]["components"]
    density = top["values"]["exp.population_density"]
    assert (density["raw"], density["vintage"]) == (500.0, "2011")
    assert density["normalised"] == pytest.approx(1.0)
    # Missing stays missing: no cell, never a zero.
    assert "sens.slum_population_share" not in top["values"]

    # A division reader sees only their own row.
    reader = as_user(member("rewa", "planning_lead", ["/india/madhya-pradesh/rewa"]))
    rows = reader.get(f"/vra/{MP}/matrix").json()["areas"]
    assert [a["geography_id"] for a in rows] == [division("rewa")]
    assert as_user(PLANNER).get("/vra/geo-unknown/matrix").status_code == 404


def test_map_shades_areas_by_risk_with_reasons(as_user, factory) -> None:
    _prepared(as_user, factory)

    before = as_user(PLANNER).get(f"/vra/{MP}/map").json()
    assert {a["missing_reason"] for a in before["areas"]} == {"not_assessed"}
    assert as_user(PLANNER).get(f"/vra/{MP}/assessment").json()["run"] is None

    assessment = as_user(ADMIN).post(f"/vra/{MP}/runs").json()
    body = as_user(PLANNER).get(f"/vra/{MP}/map").json()

    assert (body["outcome"], body["metric"], body["unit"]) == (
        "vra",
        "vra_risk",
        "score",
    )
    areas = {area["code"]: area for area in body["areas"]}
    assert set(areas) == set(DIVISIONS)
    risks = {area["code"]: area["risk"] for area in assessment["areas"]}
    for code in DIVISIONS:
        assert areas[code]["value_percent"] == pytest.approx(risks[code] * 100)
    assert (areas["ujjain"]["value_percent"], areas["bhopal"]["value_percent"]) == (
        pytest.approx(100.0),
        pytest.approx(0.0),
    )
    assert areas["sagar"]["geometry"]["type"] in ("Polygon", "MultiPolygon")
    # A division is framed on its siblings, as on the dashboard map.
    leaf = as_user(PLANNER).get(f"/vra/{division('rewa')}/map").json()
    assert {a["code"] for a in leaf["areas"]} == set(DIVISIONS)
    leaf_assessment = as_user(PLANNER).get(f"/vra/{division('rewa')}/assessment")
    assert leaf_assessment.json()["geography_id"] == MP


def test_identical_runs_reproduce_identical_output(as_user, factory) -> None:
    client = _prepared(as_user, factory)

    first = client.post(f"/vra/{MP}/runs").json()
    second = client.post(f"/vra/{MP}/runs").json()

    assert first["run"]["id"] != second["run"]["id"]
    assert first["run"]["input_hash"] == second["run"]["input_hash"]
    assert first["run"]["output_hash"] == second["run"]["output_hash"]
    assert first["areas"] == second["areas"]
    with factory() as session:
        counts = session.execute(
            select(VraResultIndicator.run_id, func.count()).group_by(
                VraResultIndicator.run_id
            )
        ).all()
    assert len(counts) == 2 and counts[0][1] == counts[1][1]

    # A changed input changes both hashes.
    _upload(client, _csv([_row("bhopal", "exp.population_density", 150)]))
    third = client.post(f"/vra/{MP}/runs").json()
    assert third["run"]["input_hash"] != first["run"]["input_hash"]
    assert third["run"]["output_hash"] != first["run"]["output_hash"]


# --- access ----------------------------------------------------------------


def test_non_admins_cannot_write_or_read_coverage(as_user) -> None:
    planner = as_user(PLANNER)

    assert planner.get(f"/vra/{MP}/assessment").status_code == 200
    for method, path in (
        ("post", f"/vra/{MP}/runs"),
        ("get", f"/vra/{MP}/coverage"),
        ("get", f"/vra/{MP}/template.csv"),
    ):
        response = getattr(planner, method)(path)
        assert (response.status_code, response.json()["error"]) == (
            403,
            "CAPABILITY_NOT_ALLOWED",
        )
    denied = _upload(planner, _csv([_row("bhopal", "exp.population_density", 1)]))
    assert denied.status_code == 403


def test_out_of_scope_and_unknown_geographies_are_refused(as_user, factory) -> None:
    kenya_admin = as_user(KENYA_ADMIN)

    for response in (
        kenya_admin.get(f"/vra/{MP}/assessment"),
        kenya_admin.get(f"/vra/{MP}/map"),
        kenya_admin.get(f"/vra/{MP}/areas/{division('bhopal')}"),
        kenya_admin.post(f"/vra/{MP}/runs"),
        _upload(kenya_admin, _csv([_row("bhopal", "exp.population_density", 1)])),
    ):
        assert (response.status_code, response.json()["error"]) == (
            403,
            "GEOGRAPHY_OUT_OF_SCOPE",
        )
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(VraIngestion)) == 0

    missing = as_user(ADMIN).get("/vra/geo-nowhere/assessment")
    assert (missing.status_code, missing.json()["error"]) == (
        404,
        "GEOGRAPHY_NOT_FOUND",
    )
    app.dependency_overrides.pop(require_current_user, None)
    app.dependency_overrides.pop(require_reader, None)
    assert TestClient(app).get(f"/vra/{MP}/assessment").status_code == 401


def test_kenya_frame_is_isolated_from_madhya_pradesh_values(as_user, factory) -> None:
    _prepared(as_user, factory)
    kenya_admin = as_user(KENYA_ADMIN)

    coverage = kenya_admin.get(f"/vra/{KE}/coverage").json()
    assert coverage["area_count"] == len(COUNTIES)
    assert all(item["present"] == 0 for item in coverage["indicators"])
    assert coverage["ingestions"] == []

    upload = _upload(
        kenya_admin,
        _csv(
            [
                _row("kajiado", "exp.population_density", 90, vintage="2019"),
                _row("bhopal", "exp.population_density", 90, vintage="2019"),
            ]
        ),
        geography=KE,
    )
    assert upload.json()["rows_accepted"] == 1
    assert "not an area of this frame" in upload.json()["rejections"][0]["reason"]

    body = kenya_admin.post(f"/vra/{KE}/runs").json()
    assert body["area_level_label"] == "County"
    assert {area["code"] for area in body["areas"]} == set(COUNTIES)
    assert {area["missing_reason"] for area in body["areas"]} == {"insufficient_data"}
    assert body["run"]["indicator_count"] == 1
    # An area with no indicator of a component has no score for it, and no
    # risk; a single value is a constant series and scores 1.
    kajiado = next(a for a in body["areas"] if a["code"] == "kajiado")
    assert kajiado["components"]["exposure"] == pytest.approx(1.0)
    assert kajiado["components"]["hazard"] is None
    assert (kajiado["risk"], kajiado["rank"], kajiado["risk_class"]) == (
        None,
        None,
        None,
    )

    # The Madhya Pradesh assessment is untouched by the Kenyan run.
    mp = as_user(ADMIN).get(f"/vra/{MP}/coverage").json()
    density = next(i for i in mp["indicators"] if i["code"] == "exp.population_density")
    assert (density["present"], density["vintages"]) == (5, ["2011"])


# --- districts compared across the state -----------------------------------

DISTRICTS = {"bhopal": ("raisen", "sehore", "vidisha"), "indore": ("dhar", "khargone", "ratlam")}  # fmt: skip


def _seed_district(
    session, geography_id: int, parent: str, slug: str, name: str, code: str, step: int
) -> int:
    place = f"{MP}-district-{slug}"
    session.add(
        AppGeography(
            id=place,
            country_code="IN",
            level="district",
            level_label="District",
            name=name,
            parent_id=division(parent),
            path=f"/india/madhya-pradesh/{parent}/{slug}",
            sort_order=step,
        )
    )
    session.flush()
    unit = AdminUnit(
        geography_id=geography_id,
        app_geography_id=place,
        level="district",
        # CHART's district codes are opaque; uploads use them.
        code=code,
        name=name,
        bbox_west=74.0 + step % 10,
        bbox_south=23.0,
        bbox_east=75.0 + step % 10,
        bbox_north=24.0,
        boundary=_square(step % 10, session.bind.dialect.name == "postgresql"),
    )
    session.add(unit)
    session.flush()
    return unit.id


def _seed_districts(factory) -> dict[str, int]:
    """Three districts under each of two divisions."""

    with factory() as session:
        geography_id = session.scalar(select(AdminUnit.geography_id).limit(1))
        ids: dict[str, int] = {}
        step = 0
        for parent, codes in DISTRICTS.items():
            for code in codes:
                ids[code] = _seed_district(
                    session,
                    geography_id,
                    parent,
                    code,
                    code.title(),
                    f"d{step}{code[:3]}",
                    step,
                )
                step += 1
        session.commit()
        return ids


def test_districts_are_compared_across_the_state_and_read_per_division(
    as_user, factory
) -> None:
    """One upload and one run for the whole state rank every district
    against every other, not three within a division."""

    _seed_districts(factory)
    client = as_user(ADMIN)
    with factory() as session:
        codes = {
            unit.name.lower(): unit.code
            for unit in session.scalars(
                select(AdminUnit).where(AdminUnit.level == "district")
            )
        }
    rows = []
    for step, name in enumerate(sorted(codes)):
        rows += [
            (codes[name], name.title(), "haz.flood_events", step % 4,
             "1970-2024", "EM-DAT", "https://example.org/emdat", ""),
            (codes[name], name.title(), "exp.population_density", 100 + 40 * step,
             "2011", "Census of India 2011", "https://example.org/census", ""),
            (codes[name], name.title(), "sens.child_stunting", 20 + 3 * step,
             "2019-21", "NFHS-5", "https://example.org/nfhs", ""),
            (codes[name], name.title(), "ac.women_10yr_schooling", 60 - 5 * step,
             "2019-21", "NFHS-5", "https://example.org/nfhs", ""),
        ]  # fmt: skip

    # The state's own frame is its divisions: district codes are not its areas.
    plain = _upload(client, _csv(rows))
    assert plain.json()["rows_accepted"] == 0
    # A level beneath it that does not exist is refused before any write.
    wrong = client.post(f"/vra/{MP}/runs?level=ward")
    assert wrong.status_code == 422
    assert wrong.json()["error"] == "VRA_LEVEL_INVALID"

    upload = client.post(
        f"/vra/{MP}/values?file_name=districts.csv&level=district",
        content=_csv(rows).encode(),
        headers={"content-type": "text/csv"},
    )
    assert upload.status_code == 200, upload.text
    assert upload.json()["rows_accepted"] == 24
    template = client.get(f"/vra/{MP}/template.csv?level=district").text
    assert all(code in template for code in codes.values())

    run = client.post(f"/vra/{MP}/runs?level=district")
    assert run.status_code == 200, run.text
    assessed = run.json()["areas"]
    assert {area["code"] for area in assessed} == set(codes.values())
    # One ranking across both divisions.
    assert sorted(area["rank"] for area in assessed) == list(range(1, 7))

    # A division's map reads its districts from that state-wide run.
    by_code = {area["code"]: area for area in assessed}
    for parent, names in DISTRICTS.items():
        body = as_user(PLANNER).get(f"/vra/{division(parent)}/map").json()
        areas = {area["code"]: area for area in body["areas"]}
        assert set(areas) == {codes[name] for name in names}
        for code, area in areas.items():
            assert area["value_percent"] == pytest.approx(by_code[code]["risk"] * 100)
    # The state's own page follows its newest run: it shows the districts the
    # run scored, on the map and in the assessment, without naming the level.
    state = as_user(PLANNER).get(f"/vra/{MP}/map").json()
    assert {a["code"] for a in state["areas"]} == set(codes.values())
    assert all(a["value_percent"] is not None for a in state["areas"])
    page = as_user(PLANNER).get(f"/vra/{MP}/assessment").json()
    assert page["run"]["id"] == run.json()["run"]["id"]
    assert {a["code"] for a in page["areas"]} == set(codes.values())
    assert page["area_level_label"] == "District"
    one = next(a for a in page["areas"] if a["rank"] == 1)
    opened = as_user(PLANNER).get(f"/vra/{MP}/areas/{one['geography_id']}")
    assert opened.status_code == 200, opened.text


# --- CEEW's own workbook ---------------------------------------------------


@needs_ceew
def test_ceew_upload_file_is_a_clean_district_upload() -> None:
    """The committed CEEW file: CHART's 52 district codes, catalogue codes
    only, values within each indicator's rules, CEEW credited on every row,
    and the three districts with no CHART boundary left out."""

    from chart.vra.service import _value_schemas

    districts = {
        row["area_code"]: row["name"]
        for row in csv.DictReader((DATA / "chart_districts.csv").open())
    }
    rows = list(csv.DictReader((PARTNER / "mp_ceew_vra.csv").open()))
    rules = _value_schemas()
    assert len(districts) == 52
    assert {row["area_code"] for row in rows} == set(districts)
    assert not {"Maihar", "Mauganj", "Pandhurna"} & {row["area_name"] for row in rows}
    for row in rows:
        value = float(row["value"])
        rule = rules[row["indicator_code"]]
        assert rule.minimum is None or value >= rule.minimum, row
        assert rule.maximum is None or value <= rule.maximum, row
        assert row["source_name"].startswith("CEEW"), row
        assert row["notes"].startswith("CEEW "), row


WORKBOOK = "ceew_vra_workbook_2026-11-24.xlsx"


def _seed_ceew_districts(factory) -> None:
    """CHART's 52 Madhya Pradesh districts under their divisions."""

    districts = list(csv.DictReader((DATA / "chart_districts.csv").open()))
    with factory() as session:
        geography_id = session.scalar(select(AdminUnit.geography_id).limit(1))
        for step, row in enumerate(districts):
            slug = row["geography_id"].removeprefix(f"{MP}-district-")
            parent = row["division_geography_id"].removeprefix(f"{MP}-division-")
            if session.get(AppGeography, division(parent)) is None:
                session.add(
                    AppGeography(
                        id=division(parent),
                        country_code="IN",
                        level="geo_level_1",
                        level_label="Division",
                        name=parent.title(),
                        parent_id=MP,
                        path=f"/india/madhya-pradesh/{parent}",
                        sort_order=99,
                    )
                )
                session.flush()
            _seed_district(
                session,
                geography_id,
                parent,
                slug,
                row["name"],
                row["area_code"],
                step,
            )
        session.commit()


def _assert_equals_ceews_composite(areas: list[dict], factory) -> None:
    """Components, risk and rank equal expected.csv (CEEW's own formulas,
    recalculated for the same 52 districts), and the stored run keeps the
    unscaled vulnerability ratio and risk index."""

    got = {area["code"]: area for area in areas}
    expected = list(csv.DictReader((PARTNER / "expected.csv").open()))
    assert len(expected) == 52 and set(got) == {row["area_code"] for row in expected}
    for row in expected:
        area = got[row["area_code"]]
        for component in ("hazard", "exposure", "sensitivity", "adaptive_capacity"):
            assert area["components"][component] == pytest.approx(
                float(row[component]), abs=1e-9
            ), (row["area_name"], component)
        assert area["risk"] == pytest.approx(float(row["risk"]), abs=1e-9), row
        assert area["rank"] == int(float(row["rank"])), row["area_name"]
    with factory() as session:
        stored = session.scalar(select(VraRun).order_by(VraRun.id.desc()))
    for row in expected:
        raw = stored.params["raw"][row["area_code"]]
        assert raw["vulnerability"] == pytest.approx(
            float(row["vulnerability_ratio"]), rel=1e-9
        )
        assert raw["risk"] == pytest.approx(float(row["risk_index"]), rel=1e-9)


@needs_ceew
def test_a_state_run_on_ceews_file_equals_ceews_workbook(as_user, factory) -> None:
    """Regression: CEEW's Madhya Pradesh file, uploaded and run at district
    level, gives the components, risk and rank CEEW's workbook formulas give."""

    _seed_ceew_districts(factory)
    client = as_user(ADMIN)

    upload = client.post(
        f"/vra/{MP}/values?file_name=mp_ceew_vra.csv&level=district",
        content=(PARTNER / "mp_ceew_vra.csv").read_bytes(),
        headers={"content-type": "text/csv"},
    )
    assert upload.status_code == 200, upload.text
    assert upload.json()["rows_rejected"] == 0
    run = client.post(f"/vra/{MP}/runs?level=district")
    assert run.status_code == 200, run.text
    body = run.json()
    assert body["run"]["method_version"] == "ceew-v1"
    assert body["run"]["area_count"] == 52
    _assert_equals_ceews_composite(body["areas"], factory)


@needs_ceew
def test_the_load_command_reads_ceews_workbook_and_reproduces_its_ranks(
    as_user, factory, monkeypatch, capsys
) -> None:
    """``chart-load-vra``: CEEW's workbook, read straight from the .xlsx, gives
    the committed upload row for row; loading it ingests every value, stores a
    district-level run equal to CEEW's own composite, and the page reads it.
    A workbook naming a district CHART does not know is refused whole."""

    from chart.vra import load, workbook

    districts = workbook.load_districts(DATA / "chart_districts.csv")
    rows = workbook.read_rows(PARTNER / WORKBOOK, districts, workbook.catalogue_codes())
    assert rows == list(csv.DictReader((PARTNER / "mp_ceew_vra.csv").open()))
    assert len({r["area_code"] for r in rows}) == 52

    _seed_ceew_districts(factory)
    with factory() as session:
        result, assessment = load.load_workbook(
            session,
            PARTNER / WORKBOOK,
            districts_path=DATA / "chart_districts.csv",
            user_id="loader",
        )
        session.commit()
    assert result.status == "completed", result.rejections[:3]
    assert (result.rows_accepted, result.rows_rejected) == (len(rows), 0)
    assert assessment is not None and assessment.run.area_count == 52
    _assert_equals_ceews_composite([a.model_dump() for a in assessment.areas], factory)
    with factory() as session:
        stored = session.scalar(select(VraRun).order_by(VraRun.id.desc()))
        assert (stored.id, stored.created_by) == (assessment.run.id, "loader")
    drill = as_user(ADMIN).get(f"/vra/{MP}/matrix")
    assert drill.status_code == 200, drill.text

    # The command itself: same load again (an update in place), a readable
    # report, exit code 0.
    monkeypatch.setattr(load, "get_session_factory", lambda: factory)
    code = load.main(
        [
            str(PARTNER / WORKBOOK),
            "--districts",
            str(DATA / "chart_districts.csv"),
            "--user",
            "cli",
        ]
    )
    out = capsys.readouterr().out
    assert code == 0, out
    assert f"{len(rows)} values accepted, 0 rejected" in out
    assert "52 areas" in out and " 1  Rajgarh" in out, out

    with pytest.raises(workbook.WorkbookError, match="no CHART match"):
        workbook.read_rows(PARTNER / WORKBOOK, {}, workbook.catalogue_codes())
    with pytest.raises(workbook.WorkbookError, match="missing from the catalogue"):
        workbook.read_rows(PARTNER / WORKBOOK, districts, {})


def test_a_division_reader_sees_the_state_frame_but_only_their_own_area(
    as_user, factory
) -> None:
    _prepared(as_user, factory)
    as_user(ADMIN).post(f"/vra/{MP}/runs")
    reader = as_user(member("rewa", "planning_lead", ["/india/madhya-pradesh/rewa"]))
    # The state above their division reads as context, sibling detail does not.
    assessment = reader.get(f"/vra/{MP}/assessment")
    assert assessment.status_code == 200, assessment.text
    assert [a["geography_id"] for a in assessment.json()["areas"]] == [division("rewa")]
    shaded = reader.get(f"/vra/{MP}/map").json()["areas"]
    assert [a["geography_id"] for a in shaded] == [division("rewa")]
    assert reader.get(f"/vra/{MP}/areas/{division('rewa')}").status_code == 200
    sibling = reader.get(f"/vra/{MP}/areas/{division('sagar')}")
    assert (sibling.status_code, sibling.json()["error"]) == (
        403,
        "GEOGRAPHY_OUT_OF_SCOPE",
    )
    # Reading never lifts to writing.
    assert reader.post(f"/vra/{MP}/runs").status_code == 403


def test_rows_for_another_departments_indicator_group_are_refused(
    as_user, factory
) -> None:
    with factory() as session:
        session.add(Department(id=1, country_code="IN", name="Health"))
        session.add(Department(id=2, country_code="IN", name="Labour"))
        session.flush()
        session.add(
            DepartmentOwnership(
                department_id=2,
                resource_kind="vra_indicator_group",
                resource_key="Occupational exposure",
            )
        )
        session.commit()
    health_officer = member(
        "dina", "data_officer", ["/india/madhya-pradesh"], departments={1: "Health"}
    )
    body = _csv(
        [
            _row("bhopal", "exp.population_density", 300),
            _row("bhopal", "exp.agri_workers", 40000),
        ]
    )
    result = _upload(as_user(health_officer), body).json()
    assert (result["rows_accepted"], result["rows_rejected"]) == (1, 1)
    assert "belongs to other departments" in result["rejections"][0]["reason"]
    # The owning department's member, and anyone managing VRA, may write it.
    labour_officer = member(
        "lal", "data_officer", ["/india/madhya-pradesh"], departments={2: "Labour"}
    )
    assert _upload(as_user(labour_officer), body).json()["rows_rejected"] == 0
    assert _upload(as_user(ADMIN), body).json()["rows_rejected"] == 0
