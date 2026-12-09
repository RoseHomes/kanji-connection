"""Use the existing VOICEVOX pipeline for the reviewed N4 placements."""

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path

from generate_voicevox_audio import VOICE, audio_id
from prepare_japanese_audio_release import ATTRIBUTION
from prepare_jlpt_n4 import (
    DICTIONARIES,
    EDITORIAL,
    OUTPUT,
    ROOT,
    read_kanjidic,
    write_json,
)
from publish_japanese_audio import checksum, lookup_key, prepare

# isort: split
from jlpt_n5_reference import dictionary_evidence, kana

AUDIO = OUTPUT / "audio"
INDEX = ROOT / "frontend/public/assets/japanese-audio-n4-index.json"
# Orthographic は in this conjunction is spoken /wa/. Modern standard
# Japanese merges づ and ず in pronunciation but keeps づ in 片付ける.
SPOKEN_WORD = {
    "または": "またわ",
    "片付ける": "かたずける",
    "続く": "つずく",
    "続ける": "つずける",
}
# The engine's surface query returned a different attested reading here.
KANA_QUERY_WORDS = {"米", "毛", "大分", "空く", "表", "汚れる", "町角"}
CONTEXT_KANA_QUERIES = {("空く", "すく")}
EXTRA_CONTEXTS = {
    "京": ("東京", "とうきょう", "1447690", "โตเกียว"),
    "町": ("町角", "まちかど", "1204580", "หัวมุมถนน"),
}
NOTE_AUDIO = {
    "空く": ("空く", "あく"),
    "開く（あく）": ("開く", "あく"),
    "あす": ("明日", "あす"),
    "明日（あした）": ("明日", "あした"),
    "十歳以下": ("十歳以下", "じゅっさいいか"),
    "一杯": ("一杯", "いっぱい"),
    "ガス": ("ガス", "がす"),
    "ガソリン": ("ガソリン", "がそりん"),
    "十分（じゅうぶん）": ("十分", "じゅうぶん"),
    "十分（じゅっぷん）": ("十分", "じゅっぷん"),
    "尋ねる": ("尋ねる", "たずねる"),
    "訪ねる": ("訪ねる", "たずねる"),
    "治る": ("治る", "なおる"),
    "直る": ("直る", "なおる"),
    "ひらく": ("開く", "ひらく"),
    "展覧会を開く": ("展覧会を開く", "てんらんかいをひらく"),
    "皆（みな）": ("皆", "みな"),
    "みんな": ("みんな", "みんな"),
    "言う": ("言う", "いう"),
    "下りる（おりる）": ("下りる", "おりる"),
    "降りる": ("降りる", "おりる"),
}


def read(path):
    return json.loads(path.read_bytes())


def reviewed_reading_contexts(glyphs):
    """Load each reviewed morpheme example and check its dictionary identities."""
    with (EDITORIAL / "kanji-audio-contexts.tsv").open(
        encoding="utf-8", newline=""
    ) as file:
        rows = list(csv.DictReader(file, delimiter="\t"))
    entries, _ = dictionary_evidence(
        DICTIONARIES / "JMdict_e.gz", {row["jmdict_id"] for row in rows}
    )
    characters, _ = read_kanjidic(DICTIONARIES / "kanjidic2.xml.gz", set(glyphs))
    result = defaultdict(dict)
    for row in rows:
        glyph, label, text, reading, dictionary_id = (
            row[name]
            for name in ("kanji", "kanji_reading", "word", "word_reading", "jmdict_id")
        )
        phonetic = kana(label)
        if (
            glyph not in glyphs
            or label in result[glyph]
            or glyph not in text
            or phonetic
            not in {
                kana(value)
                for values in characters[glyph]["readings"].values()
                for value in values
            }
            or (text, kana(reading)) not in entries[dictionary_id]["pairs"]
        ):
            raise ValueError(
                f"Invalid N4 contextual reading: {glyph} {label} {text} {reading}"
            )
        if row.get("kana_query", "") not in {"", "1"}:
            raise ValueError(f"Invalid VOICEVOX query mode in {glyph} {label}")
        result[glyph][label] = {
            "text": text,
            "reading": kana(reading),
            "jmdict_id": dictionary_id,
            "kana_query": row.get("kana_query") == "1",
        }
    return dict(result)


def build():
    plan = read(OUTPUT / "import-manifest.json")
    evidence = read(OUTPUT / "editorial-evidence.json")
    baseline = read(OUTPUT / "catalog-snapshot.json")["tables"]
    earlier = [
        read(ROOT / f"frontend/public/assets/{name}")
        for name in (
            "japanese-audio-index.json",
            "japanese-audio-n5-index.json",
        )
    ]
    shared = {
        key: index["files"][asset]
        for index in reversed(earlier)
        for key, asset in index["shared"].items()
        if asset in index["files"]
    }
    jobs, content, reused, contexts = {}, [], {}, {}
    by_glyph = defaultdict(list)
    placements = plan["paths"][0]["units"]
    words = [
        item["target"]
        for unit in placements
        for item in unit["items"]
        if item["target"]["kind"] == "vocabulary"
    ]
    for word in words:
        for glyph in set(word["text"]):
            by_glyph[glyph].append(word)
    n5 = {
        row["vocabulary_id"]
        for row in baseline["jlpt_assignments"]
        if row["level"] == 5
    }
    prerequisite = defaultdict(list)
    for word in baseline["vocabularies"]:
        text, reading = word["written_form"], word["reading"]
        if (
            word["id"] in n5
            and word["status"] == "published"
            and word["access_tier"] == "free"
            and lookup_key("word", text, reading) in shared
        ):
            for glyph in set(text):
                prerequisite[glyph].append(
                    {"text": text, "reading": reading, "level": 5}
                )

    for unit in placements:
        for item in unit["items"]:
            target = item["target"]
            kind, text, reading = target["kind"], target["text"], target["reading"]
            if kind == "kanji":
                contexts[text] = [
                    {k: word[k] for k in ("text", "reading")}
                    for word in by_glyph[text][:4]
                ] or prerequisite[text][:4]
                continue

            key = lookup_key(
                "word" if kind == "vocabulary" else "sentence", text, reading
            )
            if key in shared:
                reused[key] = shared[key]
                continue
            expected = (
                evidence["sentence_spoken_readings"][text]
                if kind == "sentence"
                else SPOKEN_WORD.get(text, reading)
            )
            # Different senses of homophones may have different accents, so the
            # written form and reading together identify the synthesis job.
            identity_text = f"N4:{text}:{reading}"
            asset = audio_id(identity_text)
            job = jobs.setdefault(
                asset,
                {
                    "id": asset,
                    "input": identity_text,
                    "query_text": expected if text in KANA_QUERY_WORDS else text,
                    "expected_reading": expected,
                    "path": f"wav/{asset}.wav",
                    "status": "ready_for_preview",
                    "content_ids": [],
                },
            )
            job["content_ids"].append(key)
            content.append(
                {
                    "id": key,
                    "audio_id": asset,
                    "text": text,
                    "type": kind,
                    "verified_reading": reading,
                    "status": "ready_for_preview",
                    "references": [
                        {
                            "table": "learning_path_items",
                            "chapter": "",
                            "lesson_slug": "jlpt:n4",
                            "unit": unit["key"],
                        }
                    ],
                    "catalog": {"jlpt_levels": [4]},
                }
            )
    dictionary, _ = dictionary_evidence(
        DICTIONARIES / "JMdict_e.gz", {entry[2] for entry in EXTRA_CONTEXTS.values()}
    )
    for glyph, (text, reading, entry, thai) in EXTRA_CONTEXTS.items():
        if (text, reading) not in dictionary[entry]["pairs"]:
            raise ValueError(f"Context pronunciation differs from JMdict: {text}")
        if contexts[glyph]:
            continue
        contexts[glyph] = [
            {"text": text, "reading": reading, "meaning_th": thai, "jmdict_id": entry}
        ]
        key = lookup_key("word", text, reading)
        asset = audio_id(f"N4:{text}:{reading}")
        jobs[asset] = {
            "id": asset,
            "input": f"N4:{text}:{reading}",
            "query_text": reading if text in KANA_QUERY_WORDS else text,
            "expected_reading": reading,
            "path": f"wav/{asset}.wav",
            "status": "ready_for_preview",
            "content_ids": [key],
        }
        content.append(
            {
                "id": key,
                "audio_id": asset,
                "text": text,
                "type": "vocabulary",
                "verified_reading": reading,
                "status": "ready_for_preview",
                "references": [
                    {
                        "table": "learning_path_items",
                        "chapter": "",
                        "lesson_slug": "jlpt:n4",
                        "jmdict_id": entry,
                    }
                ],
                "catalog": {"jlpt_levels": [4]},
            }
        )
    reading_contexts = reviewed_reading_contexts(contexts)
    context_audio = {}
    known_keys = {row["id"] for row in content}

    def add_example(text, reading, *, kana_query=False, **reference):
        key = lookup_key("word", text, reading)
        if key in shared:
            context_audio[key] = shared[key]
            return
        if key in known_keys:
            return
        known_keys.add(key)
        identifier = f"N4:{text}:{reading}"
        asset = audio_id(identifier)
        expected = SPOKEN_WORD.get(text, reading)
        jobs[asset] = {
            "id": asset,
            "input": identifier,
            "query_text": expected
            if kana_query or (text, reading) in CONTEXT_KANA_QUERIES
            else text,
            "expected_reading": expected,
            "path": f"wav/{asset}.wav",
            "status": "ready_for_preview",
            "content_ids": [key],
        }
        content.append(
            {
                "id": key,
                "audio_id": asset,
                "text": text,
                "type": "vocabulary",
                "verified_reading": reading,
                "status": "ready_for_preview",
                "references": [
                    {
                        "table": "learning_path_items",
                        "chapter": "",
                        "lesson_slug": "jlpt:n4",
                        **reference,
                    }
                ],
                "catalog": {"jlpt_levels": [4]},
            }
        )

    for glyph, readings in reading_contexts.items():
        for example in readings.values():
            add_example(
                example["text"],
                example["reading"],
                kana_query=example["kana_query"],
                kanji_context=glyph,
                jmdict_id=example["jmdict_id"],
            )
    for mention, (text, reading) in NOTE_AUDIO.items():
        add_example(text, reading, editorial_note_term=mention)
    AUDIO.mkdir(exist_ok=True)
    manifest = {
        "schema_version": 1,
        "voice": VOICE,
        "attribution": ATTRIBUTION,
        "edition": {"id": "openjlpt-n4-0d1d341"},
        "sample": [],
        "assets": list(jobs.values()),
        "content": content,
        "counts": {
            "ready_for_preview": len(content),
            "ready_audio_assets": len(jobs),
            "contextual_kanji": sum(bool(group) for group in contexts.values()),
        },
    }
    write_json(AUDIO / "manifest.json", manifest)
    prerequisite_audio = {
        key: shared[key]
        for group in contexts.values()
        for word in group
        if word.get("level") == 5
        and (key := lookup_key("word", word["text"], word["reading"])) in shared
    }
    write_json(
        AUDIO / "reuse-and-contexts.json",
        {
            "reused": reused,
            "reused_prerequisites": prerequisite_audio,
            "reused_reading_contexts": context_audio,
            "contexts": contexts,
            "reading_contexts": reading_contexts,
            "note_audio": {
                term: {"text": text, "reading": reading}
                for term, (text, reading) in NOTE_AUDIO.items()
            },
        },
    )
    print(
        json.dumps(
            {
                "synthesis_jobs": len(jobs),
                "existing_clips": len(set(reused.values())),
                "additional_existing_context_clips": len(
                    set(prerequisite_audio.values()) - set(reused.values())
                ),
                "contextual_kanji": sum(bool(words) for words in contexts.values()),
                "kanji_without_audio_context": sum(
                    not words for words in contexts.values()
                ),
            }
        )
    )


def retry(log_path):
    manifest_path = AUDIO / "manifest.json"
    manifest = read(manifest_path)
    failure = {
        row["audio_id"]
        for line in log_path.read_text(encoding="utf-8").splitlines()
        if (row := json.loads(line)).get("status") == "failed"
        and "Engine reading" in row.get("error", "")
    }
    sentence_assets = {
        row["audio_id"] for row in manifest["content"] if row["type"] == "sentence"
    }
    words_by_asset = {
        row["audio_id"]: row["text"]
        for row in manifest["content"]
        if row["type"] == "vocabulary"
    }
    kana_fallbacks = set()
    for job in manifest["assets"]:
        if job["id"] in failure - sentence_assets:
            if spoken := SPOKEN_WORD.get(words_by_asset[job["id"]]):
                job["expected_reading"] = spoken
                continue
            job["query_text"] = job["expected_reading"]
            kana_fallbacks.add(job["id"])
    write_json(manifest_path, manifest)
    print(
        f"Prepared {len(kana_fallbacks)} verified kana inputs. Review {len(failure & sentence_assets)} sentence readings."
    )


def playback(mapping_path, *, publish_index=False):
    manifest_path = AUDIO / "manifest.json"
    manifest = read(manifest_path)
    mapping = read(mapping_path)
    if any(not row["web"] for row in mapping["assets"]):
        raise ValueError("Resolve synthesis failures before exporting")
    _, index = prepare(manifest_path, mapping_path)
    keys = {row["id"] for row in manifest["content"]}
    index["shared"] = {
        key: value for key, value in index["shared"].items() if key in keys
    }
    index["lessons"] = {
        slug: {key: value for key, value in lookup.items() if key in keys}
        for slug, lookup in index["lessons"].items()
    }
    references = read(AUDIO / "reuse-and-contexts.json")
    index["contexts"] = references["contexts"]
    index["reading_contexts"] = {
        glyph: {
            reading: {"text": word["text"], "reading": word["reading"]}
            for reading, word in readings.items()
        }
        for glyph, readings in references["reading_contexts"].items()
    }
    index["note_audio"] = references["note_audio"]
    write_json(AUDIO / "playback-index.json", index)
    if publish_index:
        write_json(INDEX, index)
    print(
        json.dumps(
            {
                "new_files": len(index["files"]),
                "lookup_keys": len(index["shared"]),
                "index_sha256": checksum((AUDIO / "playback-index.json").read_bytes()),
            }
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_mutually_exclusive_group()
    commands.add_argument("--retry", type=Path)
    commands.add_argument("--mapping", type=Path)
    parser.add_argument("--export-index", action="store_true")
    args = parser.parse_args()
    if args.retry:
        retry(args.retry)
    elif args.mapping:
        playback(args.mapping, publish_index=args.export_index)
    else:
        build()
