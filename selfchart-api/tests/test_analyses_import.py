from datetime import date

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.analyses import stored_path
from app.analyses_import import import_analyses, study_date_and_kind
from app.models import Analysis
from tests.support import add_user

PDF = b"%PDF-1.7\n%test\n"


@pytest.mark.parametrize(
    "filename, expected",
    [
        ("ekg_10092026.pdf", (date(2026, 9, 10), "Ekg")),
        ("vereanalyysid_2_10092026.pdf", (date(2026, 9, 10), "Vereanalyysid")),
        ("vereanalyysid_10092026_2.pdf", (date(2026, 9, 10), "Vereanalyysid")),
        ("mrt_vasak_polv_01022025.pdf", (date(2025, 2, 1), "Mrt vasak polv")),
        ("vererohk_24h_30062025.pdf", (date(2025, 6, 30), "Vererohk 24h")),
    ],
)
def test_date_and_kind_come_from_filename(filename, expected):
    assert study_date_and_kind(filename) == expected


@pytest.mark.parametrize("filename", ["ekg.pdf", "ekg_31022026.pdf", "10092026.pdf"])
def test_filename_without_usable_date_or_kind_is_rejected(filename):
    with pytest.raises(ValueError):
        study_date_and_kind(filename)


async def test_import_copies_files_and_skips_existing_and_invalid(engine, files_dir, tmp_path):
    user_id = await add_user(engine, "bob")
    source = tmp_path / "source"
    source.mkdir()
    (source / "ekg_10092026.pdf").write_bytes(PDF)
    (source / "kodus_vererohk_11112026.txt").write_text("rida", encoding="utf-8")
    (source / "pilt_10092026.png").write_bytes(b"x")
    (source / "nimetu.pdf").write_bytes(PDF)
    (source / "vale_10092026.pdf").write_bytes(b"not a pdf")

    async with AsyncSession(engine) as db:
        first = await import_analyses(db, user_id, source)
    async with AsyncSession(engine) as db:
        again = await import_analyses(db, user_id, source)
        stored = list(await db.scalars(select(Analysis).order_by(Analysis.original_filename)))

    assert first.imported == 2
    assert first.skipped == {
        "nimetu.pdf": "no date ddmmyyyy in the filename",
        "pilt_10092026.png": "analysis_file_type_unsupported",
        "vale_10092026.pdf": "analysis_file_not_pdf",
    }
    assert (again.imported, again.existing) == (0, 2)
    assert [(a.original_filename, a.study_date, a.kind, a.media_type) for a in stored] == [
        ("ekg_10092026.pdf", date(2026, 9, 10), "Ekg", "application/pdf"),
        ("kodus_vererohk_11112026.txt", date(2026, 11, 11), "Kodus vererohk", "text/plain; charset=utf-8"),
    ]
    assert stored_path(stored[0]).read_bytes() == PDF
