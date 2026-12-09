"""Rehearse and serve N4 on the dedicated loopback PostgreSQL catalog."""

import argparse
import json
from collections import Counter, defaultdict

import uvicorn
from import_learning_content import (
    ImportPlan,
    bootstrap,
    catalog_snapshot,
    digest,
    local_engine,
    read_baseline,
    verify_preserved,
    write_json,
)
from prepare_jlpt_n4 import OUTPUT, load_inputs
from serve_n5_experience import FOLDER as N5
from serve_n5_experience import attach_audio
from sqlalchemy import inspect, text, update
from sqlalchemy.orm import Session

# isort: split
from app.config import Settings
from app.expansion_import import TABLE, apply_plan
from app.learning_paths import (
    _find_path,
    _items,
    _unit_questions,
    _visible_items,
    list_paths,
    path_detail,
)
from app.main import create_app
from app.models import Base

PUBLISHABLE = (
    "kanjis",
    "vocabularies",
    "example_sentences",
    "learning_paths",
    "learning_units",
)
ACCOUNT_TABLES = ("unit_positions", "path_learned_items", "unit_quiz_attempts")


def check_rls(connection):
    rows = connection.execute(
        text("""
        SELECT relname, relrowsecurity FROM pg_class
        WHERE relnamespace='public'::regnamespace
          AND relname IN ('unit_positions', 'path_learned_items', 'unit_quiz_attempts')
    """)
    ).all()
    if dict(rows) != dict.fromkeys(ACCOUNT_TABLES, True):
        raise ValueError("Account state tables must use RLS")


def publish(connection, before, staged, plan):
    expected = Counter(TABLE[entry.target.kind] for entry in plan.new_content)
    existing_paths = {(row["kind"], row["slug"]) for row in before["learning_paths"]}
    expected["learning_paths"] = sum(
        (p.kind, p.slug) not in existing_paths for p in plan.paths
    )
    expected["learning_units"] = sum(len(p.units) for p in plan.paths)
    added = {}
    for name in PUBLISHABLE:
        table = Base.metadata.tables[name]
        existing = {row["id"] for row in before[name]}
        ids = sorted(row["id"] for row in staged[name] if row["id"] not in existing)
        if len(ids) != expected[name]:
            raise ValueError(f"Unexpected publication scope: {name}")
        status = table.c.review_status if name == "kanjis" else table.c.status
        conditions = [table.c.id.in_(ids), status == "needs_review"]
        values = {status.name: "published"}
        if name != "learning_units":
            conditions.append(table.c.access_tier == "private")
            values["access_tier"] = "free"
        if ids and connection.execute(
            update(table).where(*conditions).values(**values)
        ).rowcount != len(ids):
            raise ValueError(f"Unexpected visibility during activation: {name}")
        added[name] = ids
    return added


def check_publication(session, plan):
    result = {}
    for path in plan.paths:
        detail = path_detail(path.kind, path.slug, session)
        loaded = {u.unit_key: u for u in detail.units}
        path_id = _find_path(session, path.kind, path.slug).id
        rows = session.execute(
            _visible_items([path_id]).order_by("unit_order", "sort_order", "membership_id")
        ).all()
        items_by_unit = defaultdict(list)
        for item in _items(session, rows):
            items_by_unit[item.unit_key].append(item)
        counts, question_count = Counter(), 0
        for unit in path.units:
            items = items_by_unit[unit.key]
            if loaded[unit.key].available_count != len(unit.items) or len(items) != len(unit.items):
                raise ValueError(
                    f"Incomplete public membership: {path.slug}/{unit.key}"
                )
            questions = _unit_questions(path.kind, path.slug, unit.key, items)
            if not questions:
                raise ValueError(f"Missing unit practice: {path.slug}/{unit.key}")
            for question in questions:
                labels = {option["text"] for option in question["options"]}
                keys = {option["id"] for option in question["options"]}
                if (
                    len(labels) != len(keys)
                    or question["correct_option_id"] not in keys
                    or not question["explanation"]
                ):
                    raise ValueError(f"Invalid objective question: {question['id']}")
            question_count += len(questions)
            counts.update(item.type for item in items)
        result[path.slug] = {
            "units": len(path.units),
            "questions": question_count,
            **counts,
        }
    return result


def activate(engine, baseline, plan, inventory, release, *, rehearsal, bootstrap_empty, batch_catalog=False):
    with engine.connect() as connection:
        transaction = connection.begin()
        try:
            connection.execute(text("SET TRANSACTION ISOLATION LEVEL SERIALIZABLE"))
            connection.execute(text("SET LOCAL lock_timeout = '5s'"))
            connection.execute(text("SET LOCAL statement_timeout = '120s'"))
            if batch_catalog:
                connection.execute(text("SET LOCAL jit = off"))
            connection.execute(text("SELECT pg_advisory_xact_lock(73911, 3005)"))
            if bootstrap_empty:
                bootstrap(connection, baseline)
            if (
                connection.scalar(
                    text("SELECT version_num FROM public.alembic_version")
                )
                != "0004"
            ):
                raise ValueError("Expected revision 0004")
            check_rls(connection)
            before = catalog_snapshot(connection)
            if (
                digest(before) != baseline["sha256"]
                or plan.catalog_sha256 != baseline["sha256"]
            ):
                raise ValueError("Canonical catalog drifted since review")
            with Session(
                connection, join_transaction_mode="create_savepoint"
            ) as session:
                public_before = [
                    p.model_dump() for p in list_paths(session, None, 0, 100)
                ]
                first = apply_plan(
                    session, plan, inventory, trusted_release=release, batch_catalog=batch_catalog
                )
                repeated = apply_plan(
                    session, plan, inventory, trusted_release=release, batch_catalog=batch_catalog
                )
                if repeated["inserted"] or repeated["conflicts"]:
                    raise ValueError("Staging is not idempotent")
                if public_before != [
                    p.model_dump() for p in list_paths(session, None, 0, 100)
                ]:
                    raise ValueError("Staging changed the public catalog")
                session.commit()
            staged = catalog_snapshot(connection)
            verify_preserved(before, staged)
            ids = publish(connection, before, staged, plan)
            verify_preserved(before, catalog_snapshot(connection))
            with Session(
                connection, join_transaction_mode="create_savepoint"
            ) as session:
                public = check_publication(session, plan)
            if rehearsal:
                transaction.rollback()
                if bootstrap_empty and inspect(connection).get_table_names(
                    schema="public"
                ):
                    raise ValueError("Rehearsal left application tables after rollback")
            else:
                transaction.commit()
        except BaseException:
            if transaction.is_active:
                transaction.rollback()
            raise
    return {
        "revision": "0004",
        "snapshot_sha256": baseline["sha256"],
        "manifest_sha256": digest(plan.model_dump(mode="json")),
        "original_lessons": 30,
        "first": first,
        "repeated": repeated,
        "published": public,
        "publication_ids": ids,
        "rolled_back": rehearsal,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--rehearse", action="store_true")
    mode.add_argument("--initialize", action="store_true")
    args = parser.parse_args()
    engine = local_engine()
    if args.rehearse or args.initialize:
        baseline = read_baseline(OUTPUT / "catalog-snapshot.json")
        plan = ImportPlan.model_validate_json(
            (OUTPUT / "import-manifest.json").read_bytes()
        )
        inventory, release, _ = load_inputs()
        result = activate(
            engine,
            baseline,
            plan,
            inventory,
            release,
            rehearsal=args.rehearse,
            bootstrap_empty=True,
        )
        write_json(
            OUTPUT / ("rehearsal.json" if args.rehearse else "local-activation.json"),
            result,
        )
        print(
            json.dumps(
                {
                    key: value
                    for key, value in result.items()
                    if key not in {"publication_ids", "first", "repeated"}
                }
            ),
            flush=True,
        )
        return
    with engine.connect() as connection:
        check_rls(connection)
    auth = Settings()
    settings = Settings(
        _env_file=None,
        content_source="database",
        enable_user_writes=True,
        supabase_url=auth.supabase_url,
        supabase_publishable_key=auth.supabase_publishable_key,
        cors_origins=["http://127.0.0.1:5184"],
        vercel=False,
    )
    app = create_app(settings, engine=engine)
    attach_audio(app, N5 / "audio")
    attach_audio(app, OUTPUT / "audio", prefix="/__n4_audio")
    uvicorn.run(app, host="127.0.0.1", port=8185)


if __name__ == "__main__":
    main()
