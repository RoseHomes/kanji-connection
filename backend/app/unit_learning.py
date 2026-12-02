"""Account state for published learning units, scoped by validated JWT identity."""

from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Path, Query
from pydantic import Field
from sqlalchemy import delete, func, or_, select

from .auth import CurrentUser
from .learning import now
from .learning_paths import PathKind, Slug, _find_path, _unit_questions, _visible_items, unit_detail
from .learning_presentation import evaluate_choice
from .learning_routes import AccountSession
from .learning_schema import ChoiceAttemptInput, Input
from .models import LearningUnit, PathLearnedItem, UnitPosition, UnitQuizAttempt

router = APIRouter(prefix="/api/v1/me/paths", tags=["unit learning accounts"])


class Position(Input):
    mode: Literal["guided", "full"]
    stage: Annotated[str, Field(pattern=r"^[a-z][a-z0-9-]{0,79}$")]
    visited: Annotated[
        list[Annotated[str, Field(pattern=r"^[a-z][a-z0-9-]{0,79}$")]], Field(max_length=100)
    ]
    card: int | None = Field(default=None, ge=0, le=100)
    item: int | None = Field(default=None, gt=0)


class PositionInput(Input):
    position: Position
    expected_version: int = Field(ge=0)


class LearnedInput(Input):
    learned: bool


def _unit_scope(db, kind, slug, unit_key):
    detail = unit_detail(kind, slug, unit_key, db)
    path = _find_path(db, kind, slug)
    unit_id = db.scalar(select(LearningUnit.id).filter_by(path_id=path.id, unit_key=unit_key))
    return detail, unit_id


def _position(row):
    return {"position": row.position if row else None, "version": row.version if row else 0}


@router.get("/{kind}/{slug}")
def path_progress(kind: PathKind, slug: Slug, user: CurrentUser, db: AccountSession):
    path = _find_path(db, kind, slug)
    items = _visible_items([path.id]).subquery()
    target_matches = or_(
        (items.c.item_type == "kanji") & (items.c.target_id == PathLearnedItem.kanji_id),
        (items.c.item_type == "vocabulary") & (items.c.target_id == PathLearnedItem.vocabulary_id),
    )
    rows = db.execute(
        select(LearningUnit.unit_key, func.count(items.c.target_id), func.count(PathLearnedItem.id))
        .join(items, items.c.unit_id == LearningUnit.id)
        .outerjoin(PathLearnedItem, target_matches & (PathLearnedItem.owner_id == user.id))
        .where(LearningUnit.path_id == path.id, items.c.item_type.in_(("kanji", "vocabulary")))
        .group_by(LearningUnit.id, LearningUnit.unit_key)
    )
    units = {key: {"total": total, "learned": learned} for key, total, learned in rows}
    latest = db.scalar(
        select(LearningUnit.unit_key)
        .join(UnitPosition, UnitPosition.unit_id == LearningUnit.id)
        .where(
            UnitPosition.owner_id == user.id,
            LearningUnit.path_id == path.id,
            LearningUnit.unit_key.in_(units),
        )
        .order_by(UnitPosition.updated_at.desc(), LearningUnit.id.desc())
        .limit(1)
    )
    return {"units": units, "resume_unit_key": latest}


@router.get("/{kind}/{slug}/units/{unit_key}")
def unit_progress(
    kind: PathKind,
    slug: Slug,
    unit_key: Slug,
    user: CurrentUser,
    db: AccountSession,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    detail, unit_id = _unit_scope(db, kind, slug, unit_key)
    ids = {
        target: [i.id for i in detail.items if i.type == target]
        for target in ("kanji", "vocabulary")
    }
    learned = db.scalars(
        select(PathLearnedItem).where(
            PathLearnedItem.owner_id == user.id,
            or_(
                PathLearnedItem.kanji_id.in_(ids["kanji"]),
                PathLearnedItem.vocabulary_id.in_(ids["vocabulary"]),
            ),
        )
    )
    known = [
        f"kanji:{r.kanji_id}" if r.kanji_id else f"vocabulary:{r.vocabulary_id}" for r in learned
    ]
    attempts = select(UnitQuizAttempt).where(
        UnitQuizAttempt.owner_id == user.id, UnitQuizAttempt.unit_id == unit_id
    )
    total, correct = db.execute(
        select(
            func.count(UnitQuizAttempt.id),
            func.count(UnitQuizAttempt.id).filter(UnitQuizAttempt.correct),
        ).where(UnitQuizAttempt.owner_id == user.id, UnitQuizAttempt.unit_id == unit_id)
    ).one()
    history = db.scalars(attempts.order_by(UnitQuizAttempt.id.desc()).offset(offset).limit(20))
    return {
        **_position(db.get(UnitPosition, (user.id, unit_id))),
        "learned": known,
        "total": sum(map(len, ids.values())),
        "score": {"correct": correct, "attempts": total},
        "history": [
            {
                "submission_id": str(r.submission_id),
                "prompt": r.prompt,
                "selected": r.selected,
                "created_at": r.created_at,
                **r.result,
            }
            for r in history
        ],
        "next_offset": offset + 20 if offset + 20 < total else None,
    }


@router.put("/{kind}/{slug}/units/{unit_key}/position")
def save_unit_position(
    kind: PathKind,
    slug: Slug,
    unit_key: Slug,
    body: PositionInput,
    user: CurrentUser,
    db: AccountSession,
):
    detail, unit_id = _unit_scope(db, kind, slug, unit_key)
    if body.position.item is not None and not any(
        i.type == "kanji" and i.id == body.position.item for i in detail.items
    ):
        raise HTTPException(422, "Position item is outside the unit")
    position = body.position.model_dump()
    row = db.get(UnitPosition, (user.id, unit_id))
    if row and row.position == position:
        return _position(row)
    if body.expected_version != (row.version if row else 0):
        raise HTTPException(409, "Position changed")
    if row is None:
        row = UnitPosition(owner_id=user.id, unit_id=unit_id, version=0)
        db.add(row)
    row.position, row.version, row.updated_at = position, row.version + 1, now()
    return _position(row)


@router.put("/{kind}/{slug}/units/{unit_key}/learned/{target}/{item_id}")
def set_learned(
    kind: PathKind,
    slug: Slug,
    unit_key: Slug,
    target: Literal["kanji", "vocabulary"],
    item_id: Annotated[int, Path(gt=0)],
    body: LearnedInput,
    user: CurrentUser,
    db: AccountSession,
):
    detail, _ = _unit_scope(db, kind, slug, unit_key)
    if not any(i.type == target and i.id == item_id for i in detail.items):
        raise HTTPException(404, "Learning item unavailable")
    field = f"{target}_id"
    condition = (PathLearnedItem.owner_id == user.id, getattr(PathLearnedItem, field) == item_id)
    if not body.learned:
        db.execute(delete(PathLearnedItem).where(*condition))
    elif db.scalar(select(PathLearnedItem.id).where(*condition)) is None:
        db.add(PathLearnedItem(owner_id=user.id, **{field: item_id}))
    return {"learned": body.learned}


@router.post("/{kind}/{slug}/units/{unit_key}/practice/{question_id}/attempt")
def save_unit_attempt(
    kind: PathKind,
    slug: Slug,
    unit_key: Slug,
    question_id: Annotated[str, Path(max_length=80)],
    body: ChoiceAttemptInput,
    user: CurrentUser,
    db: AccountSession,
):
    detail, unit_id = _unit_scope(db, kind, slug, unit_key)
    previous = db.scalar(
        select(UnitQuizAttempt).filter_by(owner_id=user.id, submission_id=body.submission_id)
    )
    if previous:
        if (previous.unit_id, previous.question_id, previous.option_id) != (
            unit_id,
            question_id,
            body.option_id,
        ):
            raise HTTPException(409, "Submission ID already used for another answer")
        return previous.result
    question, selected, result = evaluate_choice(
        _unit_questions(kind, slug, unit_key, detail.items), question_id, body.option_id
    )
    result["persisted"] = True
    db.add(
        UnitQuizAttempt(
            owner_id=user.id,
            unit_id=unit_id,
            submission_id=body.submission_id,
            question_id=question_id,
            option_id=body.option_id,
            prompt=question["prompt"],
            selected=selected["text"],
            correct=result["correct"],
            result=result,
            created_at=now(),
        )
    )
    return result
