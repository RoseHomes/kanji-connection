"""Build local synthesis, contextual readings and playback assets for the N5 catalog."""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

from generate_voicevox_audio import ROOT, VOICE, audio_id, hiragana, read_json
from prepare_japanese_audio_release import ATTRIBUTION, sha256
from publish_japanese_audio import lookup_key, prepare

BASE = ROOT / "private/jlpt-n5-import"
OUTPUT = BASE / "experience" / "audio"
EDITION = {"id": "openjlpt-n5-0d1d341"}
SPOKEN_PARTICLES = {
    "こんにちは": "こんにちわ",
    "こんばんは": "こんばんわ",
    "それでは": "それでわ",
    "では": "でわ",
}
AMBIGUOUS_SURFACES = {
    "開く": "あく",
    "一昨年": "おととし",
    "方": "かた",
    "角": "かど",
    "黄色": "きいろ",
    "四": "し",
    "七": "しち",
    "丈夫": "じょうぶ",
    "温い": "ぬるい",
    "二十歳": "はたち",
    "一月": "ひとつき",
    "暇": "ひま",
    "辺": "へん",
    "毎月": "まいげつ",
    "毎年": "まいねん",
    "昨夜": "ゆうべ",
    "私": "わたくし",
}


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def matches_context(word, form, reading):
    text, sound = word["text"], hiragana(word["verified_reading"])
    if text.count(form) != 1:
        return False
    stem, _, suffix = reading.partition(".")
    if suffix:
        return text == form + suffix and sound == stem + suffix
    if reading.startswith("-"):
        bound_reading = reading[1:]
        return (
            text.endswith(form)
            and len(sound) > len(bound_reading)
            and sound.endswith(bound_reading)
        )
    if reading.endswith("-"):
        bound_reading = reading[:-1]
        return (
            text.startswith(form)
            and len(sound) > len(bound_reading)
            and sound.startswith(bound_reading)
        )
    return False


def build():
    reviewed = read_json(BASE / "current/voicevox-reviewed-n5.json")
    previous = read_json(ROOT / "frontend/public/assets/japanese-audio-index.json")
    used = set()
    entries, jobs, contexts, rejected, context_evidence = (
        [],
        {},
        defaultdict(list),
        [],
        [],
    )
    words = [row for row in reviewed["content"] if row["type"] == "word"]
    readings_by_surface = defaultdict(set)
    for row in words:
        readings_by_surface[row["text"]].add(hiragana(row["verified_reading"]))
    for row in reviewed["content"]:
        kind, form = row["type"], row["text"]
        reading = hiragana(row["verified_reading"])
        if row["status"] == "requires_attested_word_context":
            present = next(
                (word for word in words if matches_context(word, form, reading)), None
            )
            if present:
                word = {"text": present["text"], "reading": present["verified_reading"]}
                if word not in contexts[form]:
                    contexts[form].append(word)
                context_evidence.append(
                    {
                        "glyph": form,
                        "kanjidic_reading": row["verified_reading"],
                        "word": word,
                        "word_reference_key": present["reference_key"],
                        "evidence_type": "inferred at an attested vocabulary morpheme boundary",
                    }
                )
            else:
                rejected.append(row)
            continue
        key = lookup_key(kind, form, row["verified_reading"])
        if key in used or key in previous["shared"]:
            continue
        used.add(key)
        pronunciation = reading
        if kind == "sentence" or (
            kind == "word" and len(readings_by_surface[form]) == 1
        ):
            pronunciation = form
        # A surface with conflicting readings is synthesized in kana to keep
        # each attested reading separate. Its accent remains machine-generated.
        if (
            audio_id(pronunciation) in jobs
            and jobs[audio_id(pronunciation)]["expected_reading"] != reading
        ):
            pronunciation = reading
        identifier = audio_id(pronunciation)
        expected = reading
        if kind == "sentence":
            # The editorial kana preserves particle spelling. The engine
            # comparison uses spoken は/へ/を at the attested particle boundaries.
            expected = {
                "226648": "おかあさんおよぎにいってもいい",
                "223306": "このはんかちわいくらですか",
                "2312116": "とむわめありーにばいくおうった",
                "227740": "おじいさんわとてもゆっくりとはなす",
                "175588": "げつようびいがいならいつでもいいですよ",
                "171315": "ことしわはるのおとずれがはやかった",
            }[row["reference_key"].rsplit("/", 1)[-1]]
        job = jobs.setdefault(
            identifier,
            {
                "id": identifier,
                "input": pronunciation,
                "expected_reading": expected,
                "path": f"wav/{identifier}.wav",
                "status": "ready_for_preview",
                "content_ids": [],
            },
        )
        if job["expected_reading"] != expected:
            raise ValueError(f"Conflicting pronunciations for {form}")
        job["content_ids"].append(key)
        entries.append(
            {
                "id": key,
                "audio_id": identifier,
                "text": form,
                "type": {
                    "word": "vocabulary",
                    "kanji": "kanji_on",
                    "sentence": "sentence",
                }[kind],
                "verified_reading": row["verified_reading"],
                "status": "ready_for_preview",
                "references": [
                    {
                        "table": "learning_path_items",
                        "lesson_slug": "jlpt:n5",
                        "chapter": "",
                        "reference_key": row["reference_key"],
                    }
                ],
                "catalog": {"jlpt_levels": [5]},
                "evidence": [row["reference_key"]],
            }
        )
    save(
        OUTPUT / "manifest.json",
        {
            "schema_version": 1,
            "voice": VOICE,
            "edition": EDITION,
            "attribution": ATTRIBUTION,
            "sample": [],
            "assets": list(jobs.values()),
            "content": entries,
            "counts": {
                "ready_for_preview": len(entries),
                "contextual_audio": 0,
                "manual_review": 0,
                "reference_only": 0,
                "ready_audio_assets": len(jobs),
            },
        },
    )
    save(
        OUTPUT / "contexts.json",
        {"contexts": contexts, "evidence": context_evidence, "unresolved": rejected},
    )
    print(
        json.dumps(
            {
                "jobs": len(jobs),
                "lookups": len(entries),
                "contextual_glyphs": len(contexts),
                "contextual_words": sum(map(len, contexts.values())),
                "held_contexts": len(rejected),
            }
        )
    )


def fix_mora_mismatches(run_path):
    manifest_path = OUTPUT / "manifest.json"
    manifest = read_json(manifest_path)
    jobs = {a["id"]: a for a in manifest["assets"]}
    manifest["sample"] = []
    evidence = []
    for line in run_path.read_bytes().splitlines():
        failure = json.loads(line)
        if failure.get("status") != "failed" or not failure["error"].startswith(
            "ValueError: Engine reading"
        ):
            continue
        job = jobs[failure["audio_id"]]
        form, previous = job["input"], job["expected_reading"]
        if form in SPOKEN_PARTICLES and previous == form:
            job["expected_reading"] = SPOKEN_PARTICLES[form]
            method = (
                "Particle は is pronounced わ; preserve spelling in the learner index"
            )
        elif AMBIGUOUS_SURFACES.get(form) == previous:
            job["query_text"] = previous
            method = "Synthesize the attested dictionary reading in kana to select the reviewed sense"
        else:
            continue
        manifest["sample"].append({"audio_id": job["id"]})
        evidence.append(
            {
                "audio_id": job["id"],
                "input": form,
                "prior_error": failure["error"],
                "expected": job["expected_reading"],
                "evidence_type": "dictionary or particle pronunciation",
                "method": method,
                "references": [
                    r["evidence"]
                    for r in manifest["content"]
                    if r["audio_id"] == job["id"]
                ],
            }
        )
    save(manifest_path, manifest)
    save(OUTPUT / "mora-retry-decisions.json", evidence)
    print(json.dumps({"retry": len(evidence)}))


def playback(mapping_path):
    manifest_path = OUTPUT / "manifest.json"
    manifest = read_json(manifest_path)
    mapping = read_json(mapping_path)
    if (
        mapping["manifest_sha256"] != sha256(manifest_path.read_bytes())
        or mapping["voice"] != VOICE
    ):
        raise ValueError("Audio mapping does not belong to the N5 manifest")
    statuses = Counter(row["generation_status"] for row in mapping["assets"])
    valid = {row["audio_id"] for row in mapping["assets"] if row["web"]}
    # Legacy uploader validates every member of a drop. Keep the complete
    # audit and export a separate release containing only verified files.
    manifest["assets"] = [row for row in manifest["assets"] if row["id"] in valid]
    manifest["content"] = [
        row for row in manifest["content"] if row["audio_id"] in valid
    ]
    approved_files = OUTPUT / "candidate-manifest.json"
    save(approved_files, manifest)
    mapping["assets"] = [row for row in mapping["assets"] if row["audio_id"] in valid]
    mapping["content"] = [row for row in mapping["content"] if row["audio_id"] in valid]
    mapping["manifest_sha256"] = sha256(approved_files.read_bytes())
    accepted_mapping = OUTPUT / "candidate-mapping.json"
    save(accepted_mapping, mapping)
    files, index = prepare(approved_files, accepted_mapping)
    # Keep only explicit form/reading keys. Free-text matches cannot expose
    # answers in exercises or guess the reading of an ambiguous mention.
    allowed = {row["content_id"] for row in mapping["content"]}
    index["shared"] = {
        key: value for key, value in index["shared"].items() if key in allowed
    }
    index["contexts"] = read_json(OUTPUT / "contexts.json")["contexts"]
    save(OUTPUT / "playback-index.json", index)
    print(
        json.dumps(
            {
                "files": len(files),
                "lookups": len(index["shared"]),
                "generation": statuses,
            }
        )
    )


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    mode = args.add_mutually_exclusive_group()
    mode.add_argument("--mapping", type=Path)
    mode.add_argument("--resolve-log", type=Path)
    options = args.parse_args()
    if options.mapping:
        playback(options.mapping)
    elif options.resolve_log:
        fix_mora_mismatches(options.resolve_log)
    else:
        build()
