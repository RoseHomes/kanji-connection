"""Rehearse, initialize, or serve N3 on dedicated loopback PostgreSQL."""

import argparse
import json

import uvicorn
from import_learning_content import ImportPlan, local_engine, read_baseline, write_json
from prepare_jlpt_n3 import OUTPUT, load_inputs
from serve_n4_experience import activate, check_rls
from serve_n5_experience import attach_audio

# isort: split
from app.config import Settings
from app.main import create_app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--rehearse", action="store_true")
    modes.add_argument("--initialize", action="store_true")
    args = parser.parse_args()
    engine = local_engine()
    if args.rehearse or args.initialize:
        baseline = read_baseline(OUTPUT / "catalog-snapshot.json")
        plan = ImportPlan.model_validate_json((OUTPUT / "import-manifest.json").read_bytes())
        inventory, release, _ = load_inputs()
        receipt = activate(
            engine, baseline, plan, inventory, release, rehearsal=args.rehearse,
            bootstrap_empty=True, batch_catalog=True,
        )
        write_json(OUTPUT / ("rehearsal.json" if args.rehearse else "local-activation.json"), receipt)
        print(json.dumps(receipt["published"]), flush=True)
        return
    with engine.connect() as connection:
        check_rls(connection)
    auth = Settings()
    settings = Settings(
        _env_file=None, content_source="database", enable_user_writes=True, vercel=False,
        supabase_url=auth.supabase_url, supabase_publishable_key=auth.supabase_publishable_key,
        cors_origins=["http://127.0.0.1:5187"],
    )
    app = create_app(settings, engine)
    attach_audio(app, OUTPUT / "audio", prefix="/__n3_audio")
    uvicorn.run(app, host="127.0.0.1", port=8187)


if __name__ == "__main__":
    main()
