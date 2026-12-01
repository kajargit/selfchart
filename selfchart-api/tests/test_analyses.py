from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app import analyses
from tests.support import add_user, app_with, logged_in_client

PDF = b"%PDF-1.7\n%test\n"
TEXT = "Hemoglobiin 140".encode("utf-8")


@pytest.fixture
async def client(engine) -> AsyncIterator[AsyncClient]:
    async with logged_in_client(app_with(engine, analyses.router)) as client:
        yield client


@pytest.fixture
async def other_client(engine) -> AsyncIterator[AsyncClient]:
    await add_user(engine, "bob")
    async with logged_in_client(app_with(engine, analyses.router), "bob") as client:
        yield client


async def upload(
    client: AsyncClient,
    filename: str = "veri.pdf",
    content: bytes = PDF,
    study_date: str = "2026-09-10",
    kind: str = "Vereanalüüs",
):
    return await client.post(
        "/api/analyses",
        files={"file": (filename, content, "application/octet-stream")},
        data={"study_date": study_date, "kind": kind},
    )


async def uploaded(client: AsyncClient, **kwargs) -> dict:
    response = await upload(client, **kwargs)
    assert response.status_code == 201, response.text
    return response.json()


def stored_files(files_dir: Path) -> list[Path]:
    return [path for path in files_dir.rglob("*") if path.is_file()]


def error_code(response) -> str:
    return response.json()["detail"]["code"]


async def test_uploaded_pdf_is_listed_and_served(client, files_dir):
    analysis = await uploaded(client)
    assert analysis == {
        "id": analysis["id"],
        "filename": "veri.pdf",
        "study_date": "2026-09-10",
        "kind": "Vereanalüüs",
        "media_type": "application/pdf",
    }
    assert (await client.get("/api/analyses")).json() == [analysis]
    response = await client.get(f"/api/analyses/{analysis['id']}")
    assert response.status_code == 200
    assert response.content == PDF
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"].startswith("inline")
    [stored] = stored_files(files_dir)
    assert stored.parent.name == "1"
    assert stored.name != "veri.pdf"


async def test_download_is_served_as_attachment(client):
    analysis = await uploaded(client)
    response = await client.get(f"/api/analyses/{analysis['id']}", params={"download": "true"})
    assert response.headers["content-disposition"].startswith("attachment")
    assert "veri.pdf" in response.headers["content-disposition"]


async def test_utf8_text_is_accepted(client):
    analysis = await uploaded(client, filename="notes.TXT", content=TEXT)
    assert analysis["media_type"] == "text/plain; charset=utf-8"
    assert (await client.get(f"/api/analyses/{analysis['id']}")).content == TEXT


async def test_analyses_are_listed_newest_study_first(client):
    older = await uploaded(client, filename="a.pdf", study_date="2025-01-01")
    newer = await uploaded(client, filename="b.pdf", study_date="2026-01-01")
    assert [a["id"] for a in (await client.get("/api/analyses")).json()] == [newer["id"], older["id"]]


async def test_duplicate_upload_name_gets_number(client):
    names = [(await uploaded(client))["filename"] for _ in range(3)]
    assert names == ["veri.pdf", "veri_2.pdf", "veri_3.pdf"]


@pytest.mark.parametrize(
    "filename, content, status, code",
    [
        ("veri.docx", PDF, 422, "analysis_file_type_unsupported"),
        ("veri", PDF, 422, "analysis_file_type_unsupported"),
        ("../veri.pdf", PDF, 422, "analysis_filename_invalid"),
        (".pdf", PDF, 422, "analysis_file_type_unsupported"),
        (" veri.pdf", PDF, 422, "analysis_filename_invalid"),
        ("x" * 200 + ".pdf", PDF, 422, "analysis_filename_invalid"),
        ("veri.pdf", b"not a pdf", 422, "analysis_file_not_pdf"),
        ("veri.txt", "Hemoglobiin".encode("utf-16"), 422, "analysis_file_not_utf8"),
    ],
)
async def test_invalid_upload_is_rejected(client, files_dir, filename, content, status, code):
    response = await upload(client, filename=filename, content=content)
    assert response.status_code == status
    assert error_code(response) == code
    assert (await client.get("/api/analyses")).json() == []
    assert stored_files(files_dir) == []


async def test_too_large_file_is_rejected(client, files_dir, monkeypatch):
    monkeypatch.setattr(analyses, "MAX_FILE_BYTES", len(PDF) - 1)
    response = await upload(client)
    assert response.status_code == 413
    assert response.json()["detail"] == {"code": "analysis_file_too_large", "params": {"max_mb": 20}}
    assert stored_files(files_dir) == []


async def test_file_of_exactly_max_size_is_accepted(client, monkeypatch):
    monkeypatch.setattr(analyses, "MAX_FILE_BYTES", len(PDF))
    assert (await upload(client)).status_code == 201


@pytest.mark.parametrize(
    "data",
    [
        {"kind": "Vereanalüüs"},
        {"study_date": "2026-09-10"},
        {"study_date": "10.09.2026", "kind": "Vereanalüüs"},
        {"study_date": "2026-09-10", "kind": ""},
        {"study_date": "2026-09-10", "kind": " Veri"},
        {"study_date": "2026-09-10", "kind": "x" * 101},
    ],
)
async def test_date_and_kind_are_required_and_valid(client, files_dir, data):
    response = await client.post("/api/analyses", files={"file": ("veri.pdf", PDF)}, data=data)
    assert response.status_code == 422
    assert stored_files(files_dir) == []


async def test_failed_insert_removes_written_file(client, files_dir, monkeypatch):
    async def fail(self) -> None:
        raise RuntimeError("db down")

    monkeypatch.setattr(AsyncSession, "commit", fail)
    with pytest.raises(RuntimeError):
        await upload(client)
    assert stored_files(files_dir) == []


async def test_kinds_are_distinct_and_sorted(client):
    await uploaded(client, filename="a.pdf", kind="Vereanalüüs")
    await uploaded(client, filename="b.pdf", kind="EKG")
    await uploaded(client, filename="c.pdf", kind="Vereanalüüs")
    assert (await client.get("/api/analyses/kinds")).json() == ["EKG", "Vereanalüüs"]


async def test_metadata_can_be_changed(client):
    analysis = await uploaded(client)
    response = await client.patch(
        f"/api/analyses/{analysis['id']}",
        json={"filename": "veri_uus.pdf", "study_date": "2026-10-01", "kind": "EKG"},
    )
    assert response.status_code == 200
    assert response.json() == {**analysis, "filename": "veri_uus.pdf", "study_date": "2026-10-01", "kind": "EKG"}
    download = await client.get(f"/api/analyses/{analysis['id']}", params={"download": "true"})
    assert download.content == PDF
    assert "veri_uus.pdf" in download.headers["content-disposition"]


async def test_partial_update_keeps_other_fields(client):
    analysis = await uploaded(client)
    response = await client.patch(f"/api/analyses/{analysis['id']}", json={"kind": "EKG"})
    assert response.json() == {**analysis, "kind": "EKG"}


async def test_renaming_to_own_name_is_allowed(client):
    analysis = await uploaded(client)
    response = await client.patch(f"/api/analyses/{analysis['id']}", json={"filename": "veri.pdf"})
    assert response.status_code == 200


async def test_renaming_to_taken_name_is_conflict(client):
    await uploaded(client, filename="a.pdf")
    second = await uploaded(client, filename="b.pdf")
    response = await client.patch(f"/api/analyses/{second['id']}", json={"filename": "a.pdf"})
    assert response.status_code == 409
    assert response.json()["detail"] == {"code": "analysis_filename_taken", "params": {"filename": "a.pdf"}}


@pytest.mark.parametrize(
    "body, code",
    [
        ({"filename": "veri.txt"}, "analysis_extension_changed"),
        ({"filename": "veri.docx"}, "analysis_file_type_unsupported"),
        ({"filename": "a/veri.pdf"}, "analysis_filename_invalid"),
    ],
)
async def test_invalid_rename_is_rejected(client, body, code):
    analysis = await uploaded(client)
    response = await client.patch(f"/api/analyses/{analysis['id']}", json=body)
    assert response.status_code == 422
    assert error_code(response) == code
    assert (await client.get("/api/analyses")).json() == [analysis]


@pytest.mark.parametrize("body", [{"kind": ""}, {"kind": "x" * 101}, {"study_date": "eile"}])
async def test_invalid_metadata_is_rejected(client, body):
    analysis = await uploaded(client)
    assert (await client.patch(f"/api/analyses/{analysis['id']}", json=body)).status_code == 422


async def test_deleting_removes_row_and_file(client, files_dir):
    analysis = await uploaded(client)
    assert (await client.delete(f"/api/analyses/{analysis['id']}")).status_code == 204
    assert (await client.get("/api/analyses")).json() == []
    assert stored_files(files_dir) == []
    response = await client.get(f"/api/analyses/{analysis['id']}")
    assert response.status_code == 404
    assert error_code(response) == "analysis_not_found"


async def test_missing_stored_file_is_reported(client, files_dir):
    analysis = await uploaded(client)
    for path in stored_files(files_dir):
        path.unlink()
    response = await client.get(f"/api/analyses/{analysis['id']}")
    assert response.status_code == 404
    assert error_code(response) == "analysis_file_missing"


async def test_other_users_analyses_are_invisible(client, other_client):
    analysis = await uploaded(client)
    path = f"/api/analyses/{analysis['id']}"
    assert (await other_client.get("/api/analyses")).json() == []
    assert (await other_client.get("/api/analyses/kinds")).json() == []
    assert (await other_client.get(path)).status_code == 404
    assert (await other_client.patch(path, json={"kind": "EKG"})).status_code == 404
    assert (await other_client.delete(path)).status_code == 404
    assert (await client.get("/api/analyses")).json() == [analysis]


async def test_same_filename_is_allowed_for_different_users(client, other_client):
    await uploaded(client)
    assert (await uploaded(other_client))["filename"] == "veri.pdf"
