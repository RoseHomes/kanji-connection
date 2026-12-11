"""Build N3 VOICEVOX jobs and export the verified playback index."""

import argparse
import json
from collections import defaultdict
from functools import cache
from pathlib import Path

from generate_voicevox_audio import VOICE, audio_id
from import_learning_content import ROOT, write_json
from jlpt_n5_reference import dictionary_evidence
from prepare_jlpt_n3 import DICTIONARIES, EDITORIAL, OUTPUT
from prepare_jlpt_n4 import read_kanjidic
from publish_japanese_audio import lookup_key, prepare

# isort: split
from app.expansion_import import kana

AUDIO = OUTPUT / "audio"
INDEX = ROOT / "frontend/public/assets/japanese-audio-n3-index.json"
ATTRIBUTION = "VOICEVOX:四国めたん"
SPOKEN = {
    "あるいは": "あるいわ", "気付く": "きずく", "小包": "こずつみ", "実は": "じつわ",
    "続き": "つずき", "日付": "ひずけ", "基づく": "もとずく",
}


def read(path):
    return json.loads(path.read_bytes())


def previous_audio(level=3):
    shared = {}
    for suffix in ["", *(f"-n{n}" for n in range(5, level, -1))]:
        index = read(INDEX.with_name(f"japanese-audio{suffix}-index.json"))
        for key, asset in index["shared"].items():
            if asset in index["files"]:
                shared.setdefault(key, index["files"][asset])
    return shared


def segment(form, reading, dictionary):
    """Keep only exact glyph sound assignments shared by every valid segmentation."""
    reading = kana(reading)
    if len(form) > 12:
        return set()

    @cache
    def visit(i, offset):
        if i == len(form):
            return [frozenset()] if offset == len(reading) else []
        glyph = form[i]
        match = dictionary.get(glyph)
        if not match:
            sound = kana(glyph)
            return visit(i + 1, offset + len(sound)) if reading.startswith(sound, offset) else []
        candidates = {}
        for raw in match:
            stem, _, ending = raw.strip("-").partition(".")
            if not stem or not reading.startswith(stem, offset):
                continue
            if ending and not kana(form[i + 1:]).startswith(ending):
                continue
            if raw.startswith("-") and i == 0 or raw.endswith("-") and i + 1 == len(form):
                continue
            candidates.setdefault(stem, set()).add((glyph, raw, i))
        paths = []
        for stem, matches in candidates.items():
            paths.extend(rest | matches for rest in visit(i + 1, offset + len(stem)))
        return paths

    paths = visit(0, 0)
    return {(glyph, raw) for glyph, raw, _ in frozenset.intersection(*paths)} if paths else set()


def context_index(words, glyphs, catalog, shared):
    all_characters = {c for word in words + catalog for c in word["text"]}
    facts, _ = read_kanjidic(DICTIONARIES / "kanjidic2.xml.gz", all_characters)
    dictionary = {
        glyph: {kana(r) for group in data["readings"].values() for r in group}
        for glyph, data in facts.items()
    }
    requested = {
        glyph: {kana(raw): raw for group in readings.values() for raw in group}
        for glyph, readings in glyphs.items()
    }
    contexts, exact = defaultdict(list), defaultdict(dict)
    for word in words + catalog:
        text, reading = word["text"], word["reading"]
        if not set(text) & glyphs.keys():
            continue
        for glyph, raw in segment(text, reading, dictionary):
            original = requested.get(glyph, {}).get(raw)
            if original:
                exact[glyph].setdefault(original, {"text": text, "reading": reading})
        for glyph in set(text) & glyphs.keys():
            if len(contexts[glyph]) < 4 and word not in contexts[glyph]:
                contexts[glyph].append(word)
    missing = {
        glyph: [raw for raw in requested[glyph].values()
                if raw not in exact[glyph] and lookup_key("kanji", glyph, raw) not in shared]
        for glyph in glyphs
    }
    return contexts, exact, {glyph: readings for glyph, readings in missing.items() if readings}


def build(output=OUTPUT, editorial=EDITORIAL, level=3, spoken=SPOKEN, extra_contexts=None):
    audio = output / "audio"
    plan = read(output / "import-manifest.json")
    baseline = read(output / "catalog-snapshot.json")["tables"]
    evidence = read(output / "editorial-evidence.json")
    shared = previous_audio(level)
    attempts = audio / "candidate-generation.jsonl"
    mismatches = {
        row["audio_id"] for line in attempts.read_text(encoding="utf-8").splitlines()
        if (row := json.loads(line)).get("status") == "failed" and "Engine reading" in row["error"]
    } if attempts.exists() else set()
    records = {(d["target"]["kind"], d["target"]["text"], d["target"]["reading"]): d for d in plan["new_content"]}
    baseline_kanji = {row["character"]: row["readings"] for row in baseline["kanjis"]}
    word_levels = {
        row["vocabulary_id"]: row["level"] for row in baseline["jlpt_assignments"]
        if row["level"] > level and row["vocabulary_id"] is not None
    }
    glyphs, words, assets, content, reuse = {}, [], {}, [], {}
    for unit in plan["paths"][0]["units"]:
        for item in unit["items"]:
            kind, text, reading = (item["target"][name] for name in ("kind", "text", "reading"))
            if kind == "kanji":
                entry = records.get((kind, text, reading))
                glyphs[text] = entry["readings"] if entry else baseline_kanji[text]
                continue
            if kind == "vocabulary":
                words.append({"text": text, "reading": reading, "level": level})
            key = lookup_key("sentence" if kind == "sentence" else "word", text, reading)
            if key in shared:
                reuse[key] = shared[key]
                continue
            identity = f"N{level}:{text}:{reading}"
            asset = audio_id(identity)
            expected = (evidence["sentence_spoken_readings"][text] if kind == "sentence"
                        else spoken.get(text, reading))
            query = expected if asset in mismatches and (level == 2 or text not in spoken) else text
            assets[asset] = {
                "id": asset, "input": identity, "query_text": query, "expected_reading": expected,
                "path": f"wav/{asset}.wav", "status": "ready_for_preview", "content_ids": [key],
            }
            content.append({
                "id": key, "audio_id": asset, "text": text, "type": kind,
                "verified_reading": reading, "status": "ready_for_preview",
                "references": [{"table": "learning_path_items", "chapter": "", "lesson_slug": f"jlpt:n{level}",
                                "unit": unit["key"]}],
                "catalog": {"jlpt_levels": [level]},
            })
    context_path = editorial / "kanji-audio-contexts.tsv"
    context_rows = [
        line.split("\t") for line in context_path.read_text(encoding="utf-8").splitlines()
    ] if context_path.exists() else []
    catalog = [
        {"text": row["written_form"], "reading": row["reading"], "level": word_levels[row["id"]]}
        for row in baseline["vocabularies"]
        if row["id"] in word_levels and row["status"] == "published" and row["access_tier"] == "free"
        and lookup_key("word", row["written_form"], row["reading"]) in shared
    ]
    if extra_contexts:
        context_rows.extend(extra_contexts(words, glyphs, catalog))
    dictionary, _ = dictionary_evidence(DICTIONARIES / "JMdict_e.gz", {row[3] for row in context_rows})
    for glyph, text, reading, dictionary_id, thai in context_rows:
        if glyph not in glyphs or glyph not in text or (text, reading) not in dictionary[dictionary_id]["pairs"]:
            raise ValueError(f"Unsupported reading context: {glyph} / {text}")
        words.append({"text": text, "reading": reading, "meaning_th": thai})
        key = lookup_key("word", text, reading)
        if key in shared:
            continue
        identity = f"N{level}:{text}:{reading}"
        asset = audio_id(identity)
        if asset in assets:
            continue
        assets[asset] = {
            "id": asset, "input": identity,
                "query_text": reading if level in (1, 2) and asset in mismatches else text,
            "expected_reading": reading,
            "path": f"wav/{asset}.wav", "status": "ready_for_preview", "content_ids": [key],
        }
        content.append({
            "id": key, "audio_id": asset, "text": text, "type": "vocabulary", "verified_reading": reading,
            "status": "ready_for_preview", "references": [
                {"table": "learning_path_items", "chapter": "", "lesson_slug": f"jlpt:n{level}", "jmdict_id": dictionary_id}
            ], "catalog": {"jlpt_levels": [level]},
        })
    contexts, reading_contexts, missing = context_index(words, glyphs, catalog, shared)
    for group in contexts.values():
        for word in group:
            key = lookup_key("word", word["text"], word["reading"])
            if key in shared:
                reuse[key] = shared[key]
    for group in reading_contexts.values():
        for word in group.values():
            key = lookup_key("word", word["text"], word["reading"])
            if key in shared:
                reuse[key] = shared[key]
    audio.mkdir(exist_ok=True)
    write_json(audio / "manifest.json", {
        "schema_version": 1, "voice": VOICE, "attribution": ATTRIBUTION,
        "edition": {"id": f"openjlpt-n{level}-0d1d341"}, "sample": [],
        "assets": list(assets.values()), "content": content,
        "counts": {"ready_audio_assets": len(assets), "ready_for_preview": len(content),
                   "contextual_kanji": len(contexts)},
    })
    write_json(audio / "contexts.json", {
        "reused": reuse, "contexts": contexts, "reading_contexts": reading_contexts,
        "readings_without_exact_clip": missing, "glyphs_without_context": sorted(glyphs.keys() - contexts.keys()),
    })
    print(json.dumps({
        "synthesis_jobs": len(assets), "reuse_keys": len(reuse), "contextual_kanji": len(contexts),
        "contextual_readings": sum(map(len, reading_contexts.values())),
        "readings_without_exact_clip": sum(map(len, missing.values())),
    }))


def playback(mapping, export, audio=AUDIO, index_path=INDEX):
    manifest = audio / "manifest.json"
    files, index = prepare(manifest, mapping)
    if len(files) != len(read(manifest)["assets"]):
        raise ValueError("All planned clips must pass synthesis and asset verification")
    context = read(audio / "contexts.json")
    index.update({name: context[name] for name in ("contexts", "reading_contexts")})
    write_json(audio / "playback-index.json", index)
    if export:
        write_json(index_path, index)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mapping", type=Path)
    parser.add_argument("--export-index", action="store_true")
    args = parser.parse_args()
    if args.mapping:
        playback(args.mapping, args.export_index)
    else:
        build()
