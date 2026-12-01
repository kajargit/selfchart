import asyncio
from datetime import date
from pathlib import Path, PurePath
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, StringConstraints
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import CurrentUserDep
from app.config import get_settings
from app.db import Db
from app.errors import http_error
from app.models import Analysis

MEDIA_TYPES = {".pdf": "application/pdf", ".txt": "text/plain; charset=utf-8"}
MAX_FILE_MB = 20
MAX_FILE_BYTES = MAX_FILE_MB * 1024 * 1024
PDF_MAGIC = b"%PDF-"
FILENAME_MAX_LENGTH = 200
KIND_MAX_LENGTH = 100
TRIMMED = r"^\S(.*\S)?$"

Kind = Annotated[str, StringConstraints(min_length=1, max_length=KIND_MAX_LENGTH, pattern=TRIMMED)]

router = APIRouter(prefix="/api/analyses", tags=["analyses"])


class AnalysisView(BaseModel):
    id: int
    filename: str
    study_date: date
    kind: str
    media_type: str


class AnalysisUpdate(BaseModel):
    filename: str | None = None
    study_date: date | None = None
    kind: Kind | None = None


def analysis_view(analysis: Analysis) -> AnalysisView:
    return AnalysisView(
        id=analysis.id,
        filename=analysis.original_filename,
        study_date=analysis.study_date,
        kind=analysis.kind,
        media_type=analysis.media_type,
    )


def suffix(filename: str) -> str:
    return PurePath(filename).suffix.lower()


def check_filename(filename: str | None) -> str:
    if (
        filename is None
        or not 0 < len(filename) <= FILENAME_MAX_LENGTH
        or filename != filename.strip()
        or any(char in filename for char in "/\\")
        or any(ord(char) < 32 for char in filename)
        or not PurePath(filename).stem
    ):
        raise http_error(422, "analysis_filename_invalid")
    if suffix(filename) not in MEDIA_TYPES:
        raise http_error(422, "analysis_file_type_unsupported", allowed=sorted(MEDIA_TYPES))
    return filename


def check_content(extension: str, content: bytes) -> None:
    if len(content) > MAX_FILE_BYTES:
        raise http_error(413, "analysis_file_too_large", max_mb=MAX_FILE_MB)
    if extension == ".pdf" and not content.startswith(PDF_MAGIC):
        raise http_error(422, "analysis_file_not_pdf")
    if extension == ".txt":
        try:
            content.decode("utf-8")
        except UnicodeDecodeError:
            raise http_error(422, "analysis_file_not_utf8")


async def user_filenames(db: AsyncSession, user_id: int) -> set[str]:
    return set(await db.scalars(select(Analysis.original_filename).where(Analysis.user_id == user_id)))


def free_filename(filename: str, taken: set[str]) -> str:
    path = PurePath(filename)
    candidate, number = filename, 1
    while candidate in taken:
        number += 1
        candidate = f"{path.stem}_{number}{path.suffix}"
    return candidate


def user_dir(user_id: int) -> Path:
    return get_settings().files_dir / str(user_id)


def stored_path(analysis: Analysis) -> Path:
    return user_dir(analysis.user_id) / analysis.stored_filename


def write_file(path: Path, content: bytes) -> None:
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(content)


async def owned_analysis(analysis_id: int, user: CurrentUserDep, db: Db) -> Analysis:
    analysis = await db.scalar(select(Analysis).where(Analysis.id == analysis_id, Analysis.user_id == user.id))
    if analysis is None:
        raise http_error(404, "analysis_not_found")
    return analysis


OwnedAnalysis = Annotated[Analysis, Depends(owned_analysis)]


async def user_analyses(db: AsyncSession, user_id: int) -> list[Analysis]:
    analyses = await db.scalars(
        select(Analysis).where(Analysis.user_id == user_id).order_by(Analysis.study_date.desc(), Analysis.id.desc())
    )
    return list(analyses)


@router.get("")
async def list_analyses(user: CurrentUserDep, db: Db) -> list[AnalysisView]:
    return [analysis_view(a) for a in await user_analyses(db, user.id)]


@router.get("/kinds")
async def list_kinds(user: CurrentUserDep, db: Db) -> list[str]:
    return list(
        await db.scalars(select(Analysis.kind).where(Analysis.user_id == user.id).distinct().order_by(Analysis.kind))
    )


@router.post("", status_code=201)
async def upload_analysis(
    file: Annotated[UploadFile, File()],
    study_date: Annotated[date, Form()],
    kind: Annotated[Kind, Form()],
    user: CurrentUserDep,
    db: Db,
) -> AnalysisView:
    filename = check_filename(file.filename)
    extension = suffix(filename)
    content = await file.read(MAX_FILE_BYTES + 1)
    check_content(extension, content)
    stored_filename = f"{uuid4().hex}{extension}"
    analysis = Analysis(
        user_id=user.id,
        original_filename=free_filename(filename, await user_filenames(db, user.id)),
        stored_filename=stored_filename,
        media_type=MEDIA_TYPES[extension],
        study_date=study_date,
        kind=kind,
    )
    path = user_dir(user.id) / stored_filename
    await asyncio.to_thread(write_file, path, content)
    try:
        db.add(analysis)
        await db.commit()
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    await db.refresh(analysis)
    return analysis_view(analysis)


@router.get("/{analysis_id}")
async def get_analysis_file(analysis: OwnedAnalysis, download: bool = False) -> FileResponse:
    path = stored_path(analysis)
    if not path.is_file():
        raise http_error(404, "analysis_file_missing")
    return FileResponse(
        path,
        media_type=analysis.media_type,
        filename=analysis.original_filename,
        content_disposition_type="attachment" if download else "inline",
    )


@router.patch("/{analysis_id}")
async def update_analysis(body: AnalysisUpdate, analysis: OwnedAnalysis, user: CurrentUserDep, db: Db) -> AnalysisView:
    if body.filename is not None and body.filename != analysis.original_filename:
        filename = check_filename(body.filename)
        if suffix(filename) != suffix(analysis.stored_filename):
            raise http_error(422, "analysis_extension_changed")
        if filename in await user_filenames(db, user.id):
            raise http_error(409, "analysis_filename_taken", filename=filename)
        analysis.original_filename = filename
    if body.study_date is not None:
        analysis.study_date = body.study_date
    if body.kind is not None:
        analysis.kind = body.kind
    try:
        await db.commit()
    except IntegrityError:
        raise http_error(409, "analysis_filename_taken", filename=analysis.original_filename)
    await db.refresh(analysis)
    return analysis_view(analysis)


@router.delete("/{analysis_id}", status_code=204)
async def delete_analysis(analysis: OwnedAnalysis, db: Db) -> Response:
    path = stored_path(analysis)
    await db.delete(analysis)
    await db.commit()
    path.unlink(missing_ok=True)
    return Response(status_code=204)
