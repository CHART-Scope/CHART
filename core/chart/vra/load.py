"""Load CEEW's VRA workbook and run the assessment in one command.

    chart-load-vra "$CHART_PARTNER_DATA/mp-ceew/ceew_vra_workbook_2026-11-24.xlsx"

Reads every "In composite" indicator from the workbook, syncs the catalogue,
upserts the values for the frame's districts (a new vintage adds a value, a
repeated one updates in place) and stores a ``ceew-v1`` run. Prints what was
accepted, every rejected row, and the ranking; exits non-zero when any row is
rejected so a changed workbook is noticed.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from sqlalchemy.orm import Session

from chart.shared.db.session import get_session_factory

from . import service, workbook
from .schemas import AssessmentResponse, IngestionResult

MP = "geo-in-madhya-pradesh"
DISTRICTS = (
    Path(__file__).resolve().parents[3]
    / "pipelines" / "vra" / "data" / "mp-ceew" / "chart_districts.csv"
)  # fmt: skip


def load_workbook(
    session: Session,
    workbook_path: Path,
    geography_id: str = MP,
    districts_path: Path = DISTRICTS,
    level: str | None = "district",
    user_id: str | None = None,
    run: bool = True,
) -> tuple[IngestionResult, AssessmentResponse | None]:
    """Ingest the workbook's values and, when any were accepted, run the assessment."""

    service.sync_catalogue(session)
    rows = workbook.read_rows(
        workbook_path,
        workbook.load_districts(districts_path),
        workbook.catalogue_codes(),
    )
    result = service.ingest_csv(
        session,
        geography_id,
        workbook.rows_to_csv(rows),
        Path(workbook_path).name,
        user_id,
        level=level,
    )
    assessment = None
    if run and result.rows_accepted:
        assessment = service.run_assessment(session, geography_id, user_id, level=level)
    return result, assessment


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("workbook", type=Path, help="CEEW's VRA workbook (.xlsx)")
    parser.add_argument("--geography", default=MP, help="frame geography id")
    parser.add_argument("--level", default="district", help="area level to score")
    parser.add_argument(
        "--districts", type=Path, default=DISTRICTS, help="CHART district list"
    )
    parser.add_argument("--no-run", action="store_true", help="load values only")
    parser.add_argument(
        "--user", default=None, help="user id recorded on the ingestion and run"
    )
    args = parser.parse_args(argv)

    # The services commit as the API does, so no outer transaction here.
    with get_session_factory()() as session:
        result, assessment = load_workbook(
            session,
            args.workbook,
            args.geography,
            args.districts,
            args.level,
            args.user,
            run=not args.no_run,
        )
        session.commit()
    print(
        f"{args.workbook.name}: {result.status}, {result.rows_accepted} values accepted, "
        f"{result.rows_rejected} rejected (ingestion {result.ingestion_id})"
    )
    for rejection in result.rejections[:20]:
        print(f"  row {rejection.row}: {rejection.reason}")
    if assessment and assessment.run:
        run = assessment.run
        print(
            f"run {run.id}: {run.method_version}, {run.area_count} areas, "
            f"{run.indicator_count} indicators scored"
        )
        ranked = sorted(
            (a for a in assessment.areas if a.rank is not None),
            key=lambda a: a.rank or 0,
        )
        for area in ranked[:10]:
            print(
                f"  {area.rank:>2}  {area.name:<22} {area.risk:.3f}  {area.risk_class}"
            )
    return 1 if result.rows_rejected or result.status != "completed" else 0


if __name__ == "__main__":
    sys.exit(main())
