import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.analyses import (
    MAX_FILE_BYTES,
    MEDIA_TYPES,
    check_content,
    check_filename,
    suffix,
    user_dir,
    user_filenames,
    write_file,
)
from app.models import Analysis

DATE_TOKEN = re.compile(r"^(\d{2})(\d{2})(\d{4})$")
NUMBER_TOKEN = re.compile(r"^\d+$")


@dataclass
class AnalysesImportResult:
    imported: int = 0
    existing: int = 0
    skipped: dict[str, str] = field(default_factory=dict)


def study_date_and_kind(filename: str) -> tuple[date, str]:
    tokens = Path(filename).stem.split("_")
    for index in range(len(tokens) - 1, -1, -1):
        match = DATE_TOKEN.match(tokens[index])
        if match is None:
            continue
        day, month, year = map(int, match.groups())
        study_date = date(year, month, day)
        words = [token for token in tokens[:index] if token and not NUMBER_TOKEN.match(token)]
        if not words:
            raise ValueError("no kind before the date")
        kind = " ".join(words)
        return study_date, kind[0].upper() + kind[1:]
    raise ValueError("no date ddmmyyyy in the filename")


async def import_analyses(db: AsyncSession, user_id: int, directory: Path) -> AnalysesImportResult:
    result = AnalysesImportResult()
    taken = await user_filenames(db, user_id)
    for path in sorted(item for item in directory.iterdir() if item.is_file()):
        filename = path.name
        if filename in taken:
            result.existing += 1
            continue
        try:
            check_filename(filename)
            study_date, kind = study_date_and_kind(filename)
            if path.stat().st_size > MAX_FILE_BYTES:
                raise ValueError("file too large")
            content = path.read_bytes()
            check_content(suffix(filename), content)
        except HTTPException as error:
            result.skipped[filename] = error.detail["code"]
            continue
        except ValueError as error:
            result.skipped[filename] = str(error)
            continue
        extension = suffix(filename)
        stored = user_dir(user_id) / f"{uuid4().hex}{extension}"
        write_file(stored, content)
        db.add(
            Analysis(
                user_id=user_id,
                original_filename=filename,
                stored_filename=stored.name,
                media_type=MEDIA_TYPES[extension],
                study_date=study_date,
                kind=kind,
            )
        )
        try:
            await db.commit()
        except BaseException:
            stored.unlink(missing_ok=True)
            raise
        taken.add(filename)
        result.imported += 1
    return result
