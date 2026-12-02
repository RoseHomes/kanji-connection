from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import jwt
from alembic import command
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session
from test_learning_paths import material  # noqa: F401 - pytest's published path fixture
from test_migrations import config

from app.config import Settings
from app.main import create_app
from app.models import LearningPathItem, LessonRecord, UserProgress, Vocabulary


def test_published_unit_account_and_retry(db_engine, material):  # noqa: F811 - pytest fixture
    path_id, unit_id, _, _, kanji_id, hidden_id, _, _, _ = material
    a, b = uuid4(), uuid4()
    key = ec.generate_private_key(ec.SECP256R1())
    origin = "https://auth.example.test"

    def headers(owner, signing_key=key):
        issued = datetime.now(timezone.utc)
        token = jwt.encode(
            {
                "sub": str(owner),
                "iss": f"{origin}/auth/v1",
                "aud": "authenticated",
                "role": "authenticated",
                "iat": issued,
                "exp": issued + timedelta(minutes=5),
            },
            signing_key,
            algorithm="ES256",
            headers={"kid": "local"},
        )
        return {"Authorization": f"Bearer {token}"}

    with Session(db_engine) as db, db.begin():
        if db_engine.dialect.name == "postgresql":
            for owner in (a, b):
                db.execute(text("INSERT INTO auth.users(id) VALUES (:id)"), {"id": owner})
        for form, reading, meaning in (("魚", "さかな", "ปลา"), ("犬", "いぬ", "สุนัข")):
            item = Vocabulary(
                written_form=form,
                reading=reading,
                meaning_th=meaning,
                status="published",
                access_tier="free",
                provenance={},
            )
            db.add(item)
            db.flush()
            db.add(LearningPathItem(path_id=path_id, unit_id=unit_id, vocabulary_id=item.id))
    settings = Settings(
        _env_file=None, content_source="database", enable_user_writes=True, supabase_url=origin
    )
    app = create_app(settings, db_engine)
    app.state.jwks_client = SimpleNamespace(
        get_signing_key_from_jwt=lambda _: SimpleNamespace(key=key.public_key())
    )
    public = "/api/v1/learning/paths/category/public/units/unit"
    account = "/api/v1/me/paths/category/public/units/unit"
    with TestClient(app) as client:
        assert client.get(account).status_code == 401
        forged = ec.generate_private_key(ec.SECP256R1())
        assert client.get(account, headers=headers(a, forged)).status_code == 401
        assert client.get(account, headers=headers(a)).json()["score"] == {
            "correct": 0,
            "attempts": 0,
        }
        assert (
            client.put(
                f"{account}/learned/kanji/{hidden_id}", headers=headers(a), json={"learned": True}
            ).status_code
            == 404
        )
        for _ in range(2):
            request = client.put(
                f"{account}/learned/kanji/{kanji_id}", headers=headers(a), json={"learned": True}
            )
            assert request.status_code == 200
        position = {
            "position": {"mode": "guided", "stage": "check", "visited": ["discover", "check"]},
            "expected_version": 0,
        }
        for _ in range(2):
            saved = client.put(f"{account}/position", headers=headers(a), json=position)
            assert saved.json()["version"] == 1
        position["position"]["stage"] = "review"
        assert (
            client.put(f"{account}/position", headers=headers(a), json=position).status_code == 409
        )
        questions = client.get(f"{public}/practice").json()
        question = next(q for q in questions if "ひとり" in q["prompt"])
        assert "answer_audio" not in question
        assert "feedback" not in question
        ids = {o["text"]: o["id"] for o in question["options"]}
        attempt = f"{account}/practice/{question['id']}/attempt"
        submission = {"option_id": ids["一人"], "submission_id": str(uuid4())}
        for _ in range(2):
            result = client.post(attempt, headers=headers(a), json=submission).json()
            assert result["persisted"] and result["correct"]
            assert result["answer_audio"] == {"kind": "word", "reading": "ひとり", "text": "一人"}
        wrong = {**submission, "option_id": ids["犬"]}
        assert client.post(attempt, headers=headers(a), json=wrong).status_code == 409
        guest = client.get(account)
        assert guest.status_code == 401
        own = client.get(account, headers=headers(a)).json()
        assert own["learned"] == [f"kanji:{kanji_id}"]
        assert own["position"]["stage"] == "check"
        assert own["score"] == {"correct": 1, "attempts": 1}
        assert len(own["history"]) == 1
        other = client.get(account, headers=headers(b)).json()
        assert other["learned"] == [] and other["position"] is None and not other["history"]
        assert (
            client.get("/api/v1/me/paths/category/public", headers=headers(a)).json()[
                "resume_unit_key"
            ]
            == "unit"
        )
        shared = client.get("/api/v1/me/paths/jlpt/n5/units/unit", headers=headers(a)).json()
        assert shared["learned"] == [f"kanji:{kanji_id}"]
        assert shared["history"] == []
    if db_engine.dialect.name == "postgresql":
        with db_engine.connect() as conn:
            rows = conn.execute(
                text("""
                SELECT c.relrowsecurity, has_table_privilege('authenticated', c.oid, 'SELECT'),
                    p.polname
                FROM pg_class c JOIN pg_policy p ON p.polrelid=c.oid
                WHERE c.relname IN ('unit_positions','path_learned_items','unit_quiz_attempts')
            """)
            ).all()
            assert rows == [(True, False, "owner_scope")] * 3


def test_position_migration_preserves_legacy_progress(db_engine):
    if db_engine.dialect.name != "postgresql":
        return
    owner = uuid4()
    with db_engine.begin() as conn:
        cfg = config()
        cfg.attributes["connection"] = conn
        command.downgrade(cfg, "0003")
        conn.execute(text("INSERT INTO auth.users(id) VALUES (:id)"), {"id": owner})
        with Session(conn) as db:
            lesson = LessonRecord(chapter=1, slug="chapter-01", title_th="บทที่หนึ่ง")
            db.add(lesson)
            db.flush()
            lesson_id = lesson.id
            db.add(UserProgress(owner_id=owner, lesson_id=lesson_id, progress=37, version=2))
            db.commit()
        original = conn.execute(text("SELECT * FROM user_progress")).all()
        command.upgrade(cfg, "0004")
        assert conn.execute(text("SELECT * FROM user_progress")).all() == original
        command.downgrade(cfg, "0003")
        assert conn.execute(text("SELECT * FROM user_progress")).all() == original
