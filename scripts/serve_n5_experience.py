"""Serve the N5 experience on a dedicated, loopback-only PostgreSQL copy."""

import argparse
import json
import re
from pathlib import Path

import uvicorn
from alembic import command
from alembic.config import Config
from fastapi import HTTPException
from fastapi.responses import FileResponse
from import_learning_content import (
    ROOT,
    ImportPlan,
    bootstrap,
    catalog_snapshot,
    digest,
    local_engine,
    read_baseline,
    verify_preserved,
    write_json,
)
from sqlalchemy import inspect, text, update
from sqlalchemy.orm import Session

# isort: split
from app.config import Settings
from app.expansion_import import apply_plan
from app.learning_paths import list_paths, path_detail
from app.main import create_app
from app.models import LearningPath, LearningUnit

FOLDER = ROOT / "private/jlpt-n5-import/experience"


def migrate(connection, revision="0004"):
    config = Config(str(ROOT / "backend/alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "backend/migrations"))
    config.attributes["connection"] = connection
    command.upgrade(config, revision)


def activate_categories(connection, baseline, plan):
    before = catalog_snapshot(connection)
    if (
        digest(before) != baseline["sha256"]
        or plan.catalog_sha256 != baseline["sha256"]
    ):
        raise ValueError(
            "Existing catalog differs from the source of the category plan"
        )
    with Session(connection) as session:
        public_before = [p.model_dump() for p in list_paths(session, None, 0, 100)]
        staged = apply_plan(session, plan)
        retry = apply_plan(session, plan)
        if retry["inserted"] or retry["conflicts"]:
            raise ValueError("Category import is not idempotent")
        if public_before != [p.model_dump() for p in list_paths(session, None, 0, 100)]:
            raise ValueError("Private staging changed the public catalog")
    staged_catalog = catalog_snapshot(connection)
    verify_preserved(before, staged_catalog)
    ids = {}
    for model in (LearningPath, LearningUnit):
        name = model.__tablename__
        old = {row["id"] for row in before[name]}
        added = [row["id"] for row in staged_catalog[name] if row["id"] not in old]
        visibility = {"status": "published"}
        if model is LearningPath:
            visibility["access_tier"] = "free"
        result = connection.execute(
            update(model)
            .where(model.id.in_(added), model.status == "needs_review")
            .values(**visibility)
        )
        if result.rowcount != len(added):
            raise ValueError(f"Category activation scope differs for {name}")
        ids[name] = added
    verify_preserved(before, catalog_snapshot(connection))
    with Session(connection) as session:
        counts = {
            p.slug: len(path_detail("category", p.slug, session).units)
            for p in plan.paths
        }
    return {
        "manifest_sha256": digest(plan.model_dump(mode="json")),
        "staged": staged,
        "repeated": retry,
        "category_units": counts,
        "new_ids": ids,
    }


def attach_audio(app, folder: Path, *, prefix="/__n5_audio"):
    def index():
        try:
            return json.loads((folder / "playback-index.json").read_bytes())
        except FileNotFoundError:
            raise HTTPException(404, "Audio preview is being prepared") from None

    @app.get(f"{prefix}/index.json", include_in_schema=False)
    def audio_index():
        return {**index(), "local_preview": True}

    @app.get(
        f"{prefix}/ja/metan-normal/{{audio_id}}/{{digest}}.mp3", include_in_schema=False
    )
    def audio_file(audio_id: str, digest: str):
        if (
            not re.fullmatch(r"wav-[a-f0-9]{24}", audio_id)
            or not re.fullmatch(r"[a-f0-9]{64}", digest)
            or index()["files"].get(audio_id)
            != f"ja/metan-normal/{audio_id}/{digest}.mp3"
        ):
            raise HTTPException(404, "Audio file unavailable")
        path = folder / "mp3" / f"{audio_id}.mp3"
        if not path.is_file():
            raise HTTPException(404, "Audio file unavailable")
        return FileResponse(path, media_type="audio/mpeg")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--initialize", action="store_true")
    parser.add_argument("--initialize-only", action="store_true")
    args = parser.parse_args()
    engine = local_engine()
    if engine.url.database != "kanji_expansion_dev":
        raise ValueError("Choose a dedicated loopback kanji_expansion_dev database")
    if args.initialize or args.initialize_only:
        baseline = read_baseline(FOLDER / "catalog-snapshot.json")
        plan = ImportPlan.model_validate_json(
            (FOLDER / "category-reviewed-manifest.json").read_bytes()
        )
        with engine.begin() as connection:
            if inspect(connection).get_table_names(schema="public"):
                raise ValueError("Initialization requires an empty database")
            bootstrap(connection, baseline)
            migrate(connection)
            receipt = activate_categories(connection, baseline, plan)
        write_json(FOLDER / "local-activation.json", receipt)
    if args.initialize_only:
        return
    with engine.connect() as connection:
        if (
            connection.scalar(text("SELECT version_num FROM public.alembic_version"))
            != "0004"
        ):
            raise ValueError("The local experience requires revision 0004")
    target = Settings()
    settings = Settings(
        _env_file=None,
        content_source="database",
        enable_user_writes=True,
        supabase_url=target.supabase_url,
        supabase_publishable_key=target.supabase_publishable_key,
        cors_origins=["http://127.0.0.1:5179"],
        vercel=False,
    )
    app = create_app(settings, engine=engine)
    attach_audio(app, FOLDER / "audio")
    uvicorn.run(app, host="127.0.0.1", port=8184)


if __name__ == "__main__":
    main()
