"""Restore, rehearse or serve the N2 release on isolated loopback PostgreSQL."""

import argparse
import json

import uvicorn
from import_learning_content import (
    ImportPlan,
    bootstrap,
    catalog_snapshot,
    local_engine,
    read_baseline,
    write_json,
)
from prepare_jlpt_n2 import OUTPUT, load_inputs
from serve_n4_experience import activate, check_rls
from serve_n5_experience import attach_audio

# isort: split
from app.config import Settings
from app.content_revision import digest
from app.main import create_app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    for mode in ("rehearse", "initialize", "restore-check"):
        modes.add_argument(f"--{mode}", action="store_true")
    args = parser.parse_args()
    engine = local_engine()
    baseline = read_baseline(OUTPUT / "catalog-snapshot.json")
    if args.restore_check:
        with engine.connect() as conn, conn.begin() as tx:
            bootstrap(conn, baseline)
            check_rls(conn)
            restored = digest(catalog_snapshot(conn))
            if restored != baseline["sha256"]:
                raise ValueError("Isolated restore differs from the production catalog")
            tx.rollback()
        write_json(OUTPUT / "restore-rehearsal.json", {"catalog_sha256": restored, "revision": baseline["revision"]})
        return
    if args.rehearse or args.initialize:
        inventory, release, _ = load_inputs()
        plan = ImportPlan.model_validate_json((OUTPUT / "import-manifest.json").read_bytes())
        receipt = activate(
            engine, baseline, plan, inventory, release, rehearsal=args.rehearse,
            bootstrap_empty=True, batch_catalog=True,
        )
        write_json(OUTPUT / ("rehearsal.json" if args.rehearse else "local-activation.json"), receipt)
        print(json.dumps(receipt["published"]), flush=True)
        return
    auth = Settings()
    settings = Settings(
        _env_file=None, content_source="database", enable_user_writes=True, vercel=False,
        supabase_url=auth.supabase_url, supabase_publishable_key=auth.supabase_publishable_key,
        cors_origins=["http://127.0.0.1:5189"],
    )
    with engine.connect() as conn:
        check_rls(conn)
    app = create_app(settings, engine)
    attach_audio(app, OUTPUT / "audio", prefix="/__n2_audio")
    uvicorn.run(app, host="127.0.0.1", port=8189)


if __name__ == "__main__":
    main()
