"""Audit the current published catalog and every question in the isolated N5 copy."""

import json
from collections import Counter

from import_learning_content import ROOT, local_engine, read_baseline, write_json
from sqlalchemy.orm import Session

# isort: split
from jlpt_n5_reference import load_reference, verify_file

from app.expansion_import import TABLE, kana, pair, row_target
from app.learning_paths import _unit_questions, list_paths, path_detail, unit_detail
from app.learning_presentation import (
    evaluate_choice,
    overlaps,
    public_question,
    reading_variants,
)

BASE = ROOT / "private/jlpt-n5-import"
FOLDER = BASE / "experience"


def read(path):
    return json.loads(path.read_bytes())


def audit():
    baseline = read_baseline(FOLDER / "catalog-snapshot.json")
    inventory, pinned, _ = load_reference(
        BASE / "source", ROOT / "private/dictionaries/JMdict_e.gz"
    )
    review = read(BASE / "current/review-decisions.json")
    kanjidic = ROOT / "private/dictionaries/kanjidic2.xml.gz"
    verify_file(kanjidic, review["dictionary_sources"]["kanjidic2"]["sha256"])
    parent = read(BASE / "current/reviewed-manifest.json")
    catalog = parent["reference"]
    if pinned.model_dump(mode="json") != catalog or len(inventory) != 758:
        raise ValueError("OpenJLPT release or inventory differs")
    source_rows = {r["key"]: r for r in inventory}
    reviewed = {r["reference_key"]: r for r in review["items"]}
    assigned = {a["reference_key"]: a for a in parent["assignments"]}
    production = baseline["tables"]
    release = next(
        r
        for r in production["jlpt_reference_releases"]
        if (r["source_key"], r["version"]) == (pinned.source_key, pinned.version)
    )
    if (
        release["manifest_sha256"] != pinned.manifest_sha256
        or release["license"] != pinned.license
    ):
        raise ValueError("Production provenance differs from pinned content")
    production_assignments = {
        r["reference_key"]: r
        for r in production["jlpt_assignments"]
        if r["release_id"] == release["id"] and r["level"] == 5
    }
    if set(production_assignments) != set(assigned):
        raise ValueError("Production assignments differ from approved N5 release")
    by_row_id = {
        kind: {row["id"]: row for row in production[table]}
        for kind, table in TABLE.items()
    }
    verified = {}
    for key, assignment in assigned.items():
        target = assignment["target"]
        kind = target["kind"]
        record_id = production_assignments[key][f"{kind}_id"]
        record = by_row_id[kind][record_id]
        if row_target(kind, record) != pair(kind, target["text"], target["reading"]):
            raise ValueError(f"Published canonical identity differs for {key}")
        decision = reviewed[key]
        reference = source_rows[key]
        if kind == "vocabulary" and not decision.get("selected_jmdict_senses"):
            raise ValueError(f"Absent dictionary sense evidence for {key}")
        if kind == "kanji" and (
            not decision["dictionary_facts"]["stroke_count_matches"]
            or any(decision["dictionary_facts"]["unconfirmed_readings"].values())
        ):
            raise ValueError(f"Absent KANJIDIC2 evidence for {key}")
        if (
            record.get("review_status", record.get("status")) != "published"
            or record["access_tier"] != "free"
        ):
            raise ValueError(f"Approved target is not public/free: {key}")
        verified[kind, record_id] = {
            "reference_key": key,
            "reference_version": pinned.version,
            "reference_spelling": reference["text"],
            "reference_reading": reference.get("reading"),
            "source": "KANJIDIC2" if kind == "kanji" else "JMdict",
            "dictionary_id": reference.get("dictionary_id"),
            "verified_th_ai": decision["thai_ai_authored"],
            "published_th": record["meaning_th"],
            "mapping_method": assignment["method"],
            "thai_source": "AI-authored N5 review"
            if decision["status"] == "new"
            else "reused canonical",
            "confidence": decision["confidence"],
            "dictionary_senses": decision.get("selected_jmdict_senses", []),
            "evidence_type": (
                "derived form with attested stem"
                if decision.get("secondary_reference")
                else "attested dictionary entry"
            ),
        }

    production_path = next(
        p
        for p in production["learning_paths"]
        if p["kind"] == "jlpt" and p["jlpt_level"] == 5
    )
    example_count = 0
    for row in production["learning_path_items"]:
        if row["path_id"] != production_path["id"] or row["sentence_id"] is None:
            continue
        sentence = by_row_id["sentence"][row["sentence_id"]]
        credit = sentence["provenance"]
        if not (
            sentence["meaning_th"]
            and sentence["reading"]
            and credit.get("attribution")
            and credit.get("license") in {"CC BY 2.0 FR", "CC0 1.0"}
        ):
            raise ValueError("Published sentence lacks source or checked reading")
        example_count += 1

    engine = local_engine()
    if engine.url.database != "kanji_expansion_dev":
        raise ValueError("Question audit requires the isolated experience database")
    scope, ledger = Counter(), []
    with Session(engine) as db:
        for path in list_paths(db, None, 0, 100):
            detail = path_detail(path.kind, path.slug, db)
            for unit_summary in detail.units:
                key = unit_summary.unit_key
                unit = unit_detail(path.kind, path.slug, key, db)
                questions = _unit_questions(path.kind, path.slug, key, unit.items)
                if not questions:
                    raise ValueError(f"No validated questions for {path.slug}/{key}")
                scope[path.kind + "_units"] += 1
                scope[path.kind + "_questions"] += len(questions)
                if len({q["prompt"] for q in questions}) != len(questions):
                    raise ValueError(f"Repeated question prompt in {path.slug}/{key}")
                for question in questions:
                    learner = public_question(question)
                    if set(learner) != {"id", "prompt", "kind", "options"}:
                        raise ValueError("Question exposes feedback")
                    kind = "vocabulary" if question["kind"] == "word" else "kanji"
                    target = next(
                        i
                        for i in unit.items
                        if i.type == kind
                        and str(i.id) == question["source_question_key"]
                    )
                    evidence = verified[kind, target.id]
                    pool = {i.text: i for i in unit.items if i.type == kind}
                    results = {}
                    for option in question["options"]:
                        _, _, graded = evaluate_choice(
                            questions, question["id"], option["id"]
                        )
                        candidate = pool[option["text"]]
                        candidate_evidence = verified[kind, candidate.id]
                        if graded["correct"]:
                            if (
                                option["text"] != target.text
                                or target.meaning_th not in graded["explanation"]
                            ):
                                raise ValueError(
                                    "Question explanation or correct answer differs"
                                )
                        elif (
                            kind == "kanji"
                            and overlaps(candidate.meaning_th, target.meaning_th)
                        ) or (
                            kind == "vocabulary"
                            and kana(target.reading)
                            in {
                                kana(r)
                                for r in [
                                    candidate.reading,
                                    *reading_variants().get(candidate.text, ()),
                                ]
                            }
                        ):
                            raise ValueError(
                                "Question distractor can satisfy the prompt"
                            )
                        results[option["text"]] = {
                            "correct": graded["correct"],
                            "dictionary_source": candidate_evidence["source"],
                            "reference_key": candidate_evidence["reference_key"],
                        }
                    if (
                        len(results) not in (3, 4)
                        or sum(r["correct"] for r in results.values()) != 1
                    ):
                        raise ValueError(
                            "Question does not contain a single distinct answer"
                        )
                    ledger.append(
                        {
                            "path": path.slug,
                            "unit": key,
                            "id": question["id"],
                            "prompt": question["prompt"],
                            "evidence": evidence,
                            "explanation": question["explanation"],
                            "answer_audio": question.get("answer_audio"),
                            "options": results,
                        }
                    )
    result = {
        "published_targets": len(verified),
        "published_examples": example_count,
        "counts": dict(scope),
        "excluded": [r for r in reviewed.values() if r["status"] == "excluded"],
        "canonical": list(verified.values()),
        "question_audit": ledger,
    }
    write_json(FOLDER / "educational-qa.json", result)
    print(
        json.dumps(
            {
                "published_targets": len(verified),
                "published_examples": example_count,
                **scope,
            }
        )
    )


if __name__ == "__main__":
    audit()
