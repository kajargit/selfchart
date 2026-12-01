from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, StringConstraints
from sqlalchemy import select

from app.auth import CurrentUserDep
from app.db import Db
from app.errors import http_error
from app.models import Report

TITLE_MAX_LENGTH = 200

router = APIRouter(prefix="/api/reports", tags=["reports"])


class ReportSummary(BaseModel):
    id: int
    title: str
    created_at: datetime


class ReportDetail(ReportSummary):
    content: str


class NewReport(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=TITLE_MAX_LENGTH)]
    content: Annotated[str, StringConstraints(min_length=1)]


def summary(report: Report) -> ReportSummary:
    return ReportSummary(id=report.id, title=report.title, created_at=report.created_at)


async def owned_report(report_id: int, user: CurrentUserDep, db: Db) -> Report:
    report = await db.scalar(select(Report).where(Report.id == report_id, Report.user_id == user.id))
    if report is None:
        raise http_error(404, "report_not_found")
    return report


OwnedReport = Annotated[Report, Depends(owned_report)]


@router.get("")
async def list_reports(user: CurrentUserDep, db: Db) -> list[ReportSummary]:
    reports = await db.scalars(
        select(Report).where(Report.user_id == user.id).order_by(Report.created_at.desc(), Report.id.desc())
    )
    return [summary(report) for report in reports]


@router.post("", status_code=201)
async def create_report(body: NewReport, user: CurrentUserDep, db: Db) -> ReportSummary:
    report = Report(user_id=user.id, title=body.title, content=body.content)
    db.add(report)
    await db.commit()
    await db.refresh(report)
    return summary(report)


@router.get("/{report_id}")
async def get_report(report: OwnedReport) -> ReportDetail:
    return ReportDetail(id=report.id, title=report.title, created_at=report.created_at, content=report.content)


@router.delete("/{report_id}", status_code=204)
async def delete_report(report: OwnedReport, db: Db) -> Response:
    await db.delete(report)
    await db.commit()
    return Response(status_code=204)
