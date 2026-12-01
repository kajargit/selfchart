import argparse
import asyncio
import getpass
import sys
from datetime import date, datetime
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app import garmin
from app.analyses_import import import_analyses
from app.api_keys import stored_api_key
from app.blood_pressure_import import import_readings
from app.config import Settings
from app.db import make_engine
from app.models import User
from app.passwords import MIN_PASSWORD_LENGTH, hash_password, password_problem
from app.trainings import sync_trainings

PASSWORD_MESSAGES = {
    "password_too_short": f"The password must be at least {MIN_PASSWORD_LENGTH} characters.",
    "password_needs_special": "The password must contain at least one special character (e.g. ! ? # % - _).",
}


def prompt_password() -> str:
    password = getpass.getpass("Password: ")
    problem = password_problem(password)
    if problem:
        sys.exit(PASSWORD_MESSAGES[problem])
    if getpass.getpass("Password again: ") != password:
        sys.exit("The passwords do not match.")
    return password


async def create_user(username: str) -> None:
    engine = make_engine(Settings().database_url)
    try:
        async with AsyncSession(engine) as session:
            if await session.scalar(select(func.count()).select_from(User)):
                sys.exit("A user already exists. Selfchart supports one user per installation.")
        password = prompt_password()
        async with AsyncSession(engine) as session:
            session.add(User(username=username, password_hash=hash_password(password)))
            try:
                await session.commit()
            except IntegrityError:
                sys.exit(f"User '{username}' already exists.")
    finally:
        await engine.dispose()
    print(f"User '{username}' created.")


async def only_user_id(session: AsyncSession) -> int:
    user_ids = list(await session.scalars(select(User.id)))
    if len(user_ids) != 1:
        sys.exit("Expected exactly one user. Create the user first.")
    return user_ids[0]


async def import_blood_pressure(path: Path) -> None:
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    engine = make_engine(Settings().database_url)
    try:
        async with AsyncSession(engine) as session:
            result = await import_readings(session, await only_user_id(session), lines, datetime.now())
    finally:
        await engine.dispose()
    print(f"Imported {result.imported} readings, skipped {result.duplicates} already stored.")
    if result.invalid_lines:
        print(f"Invalid lines (not imported): {', '.join(map(str, result.invalid_lines))}")


async def import_analysis_files(directory: Path) -> None:
    if not directory.is_dir():
        sys.exit(f"{directory} is not a directory.")
    engine = make_engine(Settings().database_url)
    try:
        async with AsyncSession(engine) as session:
            result = await import_analyses(session, await only_user_id(session), directory)
    finally:
        await engine.dispose()
    print(f"Imported {result.imported} files, skipped {result.existing} already stored.")
    for filename, reason in result.skipped.items():
        print(f"Not imported: {filename} ({reason})")


GARMIN_ERRORS = {
    garmin.GarminKeyRejected: "Garmin rejected the API key. Check it in Settings.",
    garmin.GarminUnreachable: "Garmin did not respond. Try again later.",
    garmin.GarminUnexpectedResponse: "Garmin returned an unexpected response.",
}


async def garmin_fields() -> None:
    engine = make_engine(Settings().database_url)
    try:
        async with AsyncSession(engine) as session:
            entry = await stored_api_key(session, await only_user_id(session), "garmin")
    finally:
        await engine.dispose()
    if entry is None:
        sys.exit("No Garmin API key. Add it in Settings.")
    async with garmin.http_client() as http:
        try:
            found = await garmin.activities(http, entry.api_key, limit=1)
        except tuple(GARMIN_ERRORS) as error:
            sys.exit(GARMIN_ERRORS[type(error)])
    if not found:
        sys.exit("Garmin returned no activities.")
    for name, type_name in garmin.field_types(found[0]):
        print(f"{name}: {type_name}")


async def sync_garmin_trainings() -> None:
    engine = make_engine(Settings().database_url)
    try:
        async with AsyncSession(engine) as session, garmin.http_client() as http:
            user_id = await only_user_id(session)
            entry = await stored_api_key(session, user_id, "garmin")
            if entry is None:
                sys.exit("No Garmin API key. Add it in Settings.")
            try:
                result = await sync_trainings(session, http, user_id, entry.api_key, date.today())
            except tuple(GARMIN_ERRORS) as error:
                sys.exit(GARMIN_ERRORS[type(error)])
    finally:
        await engine.dispose()
    print(f"Imported {result.imported} trainings, skipped {result.existing} already stored.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Selfchart management commands")
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create-user", help="create the only user of this installation")
    create.add_argument("username")
    blood_pressure = commands.add_parser(
        "import-blood-pressure", help="import blood pressure readings from a text file: dd.mm.yyyy hh:mm 120/80 60 [note]"
    )
    blood_pressure.add_argument("path", type=Path)
    analyses = commands.add_parser(
        "import-analyses", help="import study files from a directory: kind_ddmmyyyy[_n].pdf|txt"
    )
    analyses.add_argument("directory", type=Path)
    commands.add_parser("sync-trainings", help="import new trainings from Garmin Connect")
    commands.add_parser(
        "garmin-fields", help="show field names and types of the latest Garmin activity (no values)"
    )
    args = parser.parse_args()
    if args.command == "create-user":
        asyncio.run(create_user(args.username))
    elif args.command == "import-blood-pressure":
        asyncio.run(import_blood_pressure(args.path))
    elif args.command == "import-analyses":
        asyncio.run(import_analysis_files(args.directory))
    elif args.command == "sync-trainings":
        asyncio.run(sync_garmin_trainings())
    elif args.command == "garmin-fields":
        asyncio.run(garmin_fields())


if __name__ == "__main__":
    main()
