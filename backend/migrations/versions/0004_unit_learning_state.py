"""Owner-scoped state for category and JLPT learning units."""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

TABLES = ("unit_positions", "path_learned_items", "unit_quiz_attempts")


def upgrade():
    op.create_table(
        "unit_positions",
        sa.Column("owner_id", sa.Uuid(), primary_key=True),
        sa.Column("unit_id", sa.Integer(), sa.ForeignKey("learning_units.id"), primary_key=True),
        sa.Column("position", sa.JSON(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "path_learned_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("kanji_id", sa.Integer(), sa.ForeignKey("kanjis.id")),
        sa.Column("vocabulary_id", sa.Integer(), sa.ForeignKey("vocabularies.id")),
        sa.CheckConstraint("(kanji_id IS NOT NULL) <> (vocabulary_id IS NOT NULL)", name="path_learned_one_target"),
        sa.UniqueConstraint("owner_id", "kanji_id"),
        sa.UniqueConstraint("owner_id", "vocabulary_id"),
    )
    op.create_index("ix_path_learned_items_owner_id", "path_learned_items", ["owner_id"])
    op.create_table(
        "unit_quiz_attempts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("unit_id", sa.Integer(), sa.ForeignKey("learning_units.id"), nullable=False),
        sa.Column("submission_id", sa.Uuid(), nullable=False),
        sa.Column("question_id", sa.String(80), nullable=False),
        sa.Column("option_id", sa.String(80), nullable=False),
        sa.Column("prompt", sa.Text(), nullable=False),
        sa.Column("selected", sa.Text(), nullable=False),
        sa.Column("result", sa.JSON(), nullable=False),
        sa.Column("correct", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("owner_id", "submission_id"),
    )
    op.create_index("ix_unit_attempt_owner_unit", "unit_quiz_attempts", ["owner_id", "unit_id"])
    if op.get_context().dialect.name != "postgresql":
        return
    for table in TABLES:
        op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"REVOKE ALL PRIVILEGES ON TABLE public.{table} FROM PUBLIC")
        if table != "unit_positions":
            op.execute(f"REVOKE ALL PRIVILEGES ON SEQUENCE public.{table}_id_seq FROM PUBLIC")
        op.execute(f"""
        DO $permissions$
        DECLARE client_role text;
        BEGIN
          FOREACH client_role IN ARRAY ARRAY['anon', 'authenticated'] LOOP
            IF EXISTS (SELECT FROM pg_roles WHERE rolname = client_role) THEN
              EXECUTE format('REVOKE ALL PRIVILEGES ON TABLE public.{table} FROM %I', client_role);
              IF '{table}' <> 'unit_positions' THEN
                EXECUTE format('REVOKE ALL PRIVILEGES ON SEQUENCE public.{table}_id_seq FROM %I', client_role);
              END IF;
            END IF;
          END LOOP;
          IF to_regclass('auth.users') IS NOT NULL
             AND to_regprocedure('auth.uid()') IS NOT NULL
             AND EXISTS (SELECT FROM pg_roles WHERE rolname = 'authenticated') THEN
            ALTER TABLE public.{table} ADD CONSTRAINT fk_{table}_auth_owner
              FOREIGN KEY (owner_id) REFERENCES auth.users(id) ON DELETE CASCADE;
            CREATE POLICY owner_scope ON public.{table} TO authenticated
              USING ((SELECT auth.uid()) = owner_id) WITH CHECK ((SELECT auth.uid()) = owner_id);
          END IF;
        END $permissions$;
        """)


def downgrade():
    for table in reversed(TABLES):
        op.drop_table(table)
