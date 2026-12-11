"""Reconcile the published JLPT reading rows with verified Japanese audio."""

import argparse
import gzip
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from xml.etree.ElementTree import iterparse

from generate_voicevox_audio import VOICE, audio_id
from import_learning_content import ROOT, write_json
from jlpt_n5_reference import verify_file
from prepare_jlpt_n4 import read_kanjidic
from prepare_n3_audio import ATTRIBUTION, read, segment
from publish_japanese_audio import lookup_key, prepare

# isort: split
from app.expansion_import import kana

OUTPUT = ROOT / "private/jlpt-reading-audio"
DICTIONARIES = ROOT / "private/dictionaries"
PUBLIC = ROOT / "frontend/public/assets"
LEVELS = ("n5", "n4", "n3", "n2")
# This written は is a particle, as in 又は and 或いは.
SPOKEN_READINGS = {"もしくは": "もしくわ"}


def index_path(level):
    return PUBLIC / f"japanese-audio{'-' + level if level else ''}-index.json"


def current_indexes():
    return {level: read(index_path(level)) for level in ("", *LEVELS)
            if index_path(level).is_file()}


def reading_rows(output):
    for row in read(output / "readings.json"):
        for kind in ("on", "kun"):
            for value in row["readings"].get(kind, ()):
                yield row["slug"], row["character"], value, kind


def selected_context(indexes, covered, glyph, label, level):
    for source in (level, *(other for other in LEVELS if other != level)):
        for reading, word in indexes.get(source, {}).get("reading_contexts", {}).get(glyph, {}).items():
            if kana(reading) == kana(label) and lookup_key("word", word["text"], word["reading"]) in covered:
                return word
    return None


def dictionary_candidates(wanted, covered, known):
    """Match only dictionary-attested pairs with an unambiguous exact segment."""
    jmdict = DICTIONARIES / "JMdict_e.gz"
    source = read(jmdict.with_name(jmdict.name + ".source.json"))
    verify_file(jmdict, source["sha256"])
    candidates = {}
    with gzip.open(jmdict) as stream:
        parser = iter(iterparse(stream, events=("start", "end")))
        _, root = next(parser)
        for event, node in parser:
            if event != "end" or node.tag != "entry":
                continue
            number = node.findtext("ent_seq")
            for written in node.findall("k_ele"):
                form = written.findtext("keb", "")
                if not (set(form) & wanted.keys()) or written.findall("ke_inf") or len(form) > 8:
                    continue
                for pronunciation in node.findall("r_ele"):
                    reading = kana(pronunciation.findtext("reb", ""))
                    restrictions = {x.text for x in pronunciation.findall("re_restr")}
                    if pronunciation.find("re_nokanji") is not None or pronunciation.findall("re_inf"):
                        continue
                    if restrictions and form not in restrictions:
                        continue
                    tags = {x.text for x in written.findall("ke_pri") + pronunciation.findall("re_pri")}
                    existing = lookup_key("word", form, reading) in covered
                    if not (tags or existing):
                        continue
                    for glyph, raw in segment(form, reading, known):
                        if raw not in wanted.get(glyph, ()):
                            continue
                        senses = [
                            sense for sense in node.findall("sense")
                            if (not sense.findall("stagk") or form in {v.text for v in sense.findall("stagk")})
                            and (not sense.findall("stagr") or reading in {kana(v.text) for v in sense.findall("stagr")})
                            and not sense.findall("misc") and sense.findall("gloss")
                        ]
                        if not senses:
                            continue
                        key = (glyph, raw)
                        score = (not existing, not bool(tags & {"ichi1", "news1", "spec1", "gai1"}),
                                 len(form), len(reading), form, number)
                        if key not in candidates or score < candidates[key][0]:
                            candidates[key] = (score, {"text": form, "reading": reading, "jmdict_id": number})
            root.remove(node)
    return {key: data for key, (_, data) in candidates.items()}


def build(output):
    indexes = current_indexes()
    covered = {key for index in indexes.values() for key, asset in index["shared"].items() if asset in index["files"]}
    glyphs, _ = read_kanjidic(DICTIONARIES / "kanjidic2.xml.gz", {
        r["character"] for r in read(output / "readings.json")
    })
    # Neighbouring characters are needed to establish the exact segmentation.
    import xml.etree.ElementTree as etree
    dictionary = DICTIONARIES / "kanjidic2.xml.gz"
    version = read(dictionary.with_name(dictionary.name + ".source.json"))
    lexical = etree.fromstring(gzip.decompress(verify_file(dictionary, version["sha256"])))
    known = {
        node.findtext("literal"): {
            kana(r.text) for r in node.findall("reading_meaning/rmgroup/reading")
            if r.get("r_type") in ("ja_on", "ja_kun")
        }
        for node in lexical.findall("character")
    }
    decisions, wanted = [], defaultdict(set)
    for level, glyph, label, kind in reading_rows(output):
        if level not in LEVELS or level not in indexes:
            raise ValueError(f"No published audio index for {level}")
        direct = lookup_key("kanji", glyph, label)
        word = selected_context(indexes, covered, glyph, label, level)
        if direct in covered:
            status = "existing_direct"
        elif word:
            status = "existing_context"
        else:
            status = "pending"
            wanted[glyph].add(kana(label))
        decisions.append({"level": level, "glyph": glyph, "label": label, "kind": kind,
                          "status": status, "word": word, "key": direct})
    candidates = dictionary_candidates(wanted, covered, known)
    assets, content = {}, {}

    def add(kind, form, label, utterance, key, level, mode):
        identity = f"JLPT readings:{mode}:{utterance}"
        asset = audio_id(identity)
        row = assets.setdefault(asset, {
            "id": asset, "input": identity,
            "query_text": form if mode.startswith("word:") else utterance,
            "expected_reading": SPOKEN_READINGS.get(utterance, utterance),
            "path": f"wav/{asset}.wav",
            "status": "ready_for_preview", "content_ids": [],
        })
        if key not in content:
            row["content_ids"].append(key)
            content[key] = {
                "id": key, "audio_id": asset, "text": form, "type": kind,
                "verified_reading": label, "status": "ready_for_preview",
                "references": [], "catalog": {"jlpt_levels": []},
            }
        target = content[key]
        if int(level[1:]) not in target["catalog"]["jlpt_levels"]:
            target["catalog"]["jlpt_levels"].append(int(level[1:]))
            target["references"].append(
                {"table": "learning_path_items", "chapter": "", "lesson_slug": f"jlpt:{level}"}
            )
        return target["audio_id"]

    for row in decisions:
        if row["status"] != "pending":
            continue
        glyph, label, kind, level = (row[key] for key in ("glyph", "label", "kind", "level"))
        normalized = kana(label)
        if word := candidates.get((glyph, normalized)):
            form, reading = word["text"], word["reading"]
            key = lookup_key("word", form, reading)
            row.update(word=word, key=key, status="existing_context" if key in covered else "new_context")
            if key not in covered:
                row["asset"] = add("vocabulary", form, reading, reading, key, level, "word:" + form)
            continue
        verified = {kana(value).strip("-") for value in glyphs[glyph]["readings"][kind]}
        spoken = normalized.strip("-").replace(".", "")
        if normalized.strip("-") not in verified or not re.fullmatch(r"[ぁ-ゖー]+", spoken):
            row.update(status="unresolved", reason="Published reading is not confirmed as kana in the pinned KANJIDIC2")
            continue
        row.update(status="new_dictionary_reading", spoken=SPOKEN_READINGS.get(spoken, spoken))
        row["asset"] = add("kanji_" + kind, glyph, label, spoken, row["key"], level, "dictionary")
    write_json(output / "decisions.json", decisions)
    levels = {row["level"] for row in decisions}
    write_json(output / "manifest.json", {
        "schema_version": 1, "voice": VOICE, "attribution": ATTRIBUTION,
        "edition": {"id": f"jlpt-{'-'.join(level for level in LEVELS if level in levels)}-kanji-readings"}, "sample": [],
        "assets": list(assets.values()), "content": list(content.values()),
        "counts": {"ready_audio_assets": len(assets), "ready_for_preview": len(content)},
    })
    print(json.dumps({
        level: Counter(row["status"] for row in decisions if row["level"] == level)
        for level in LEVELS if level in levels
    }))
    print(f"New synthesis jobs: {len(assets)}")


def playback(output, mapping, export):
    manifest = output / "manifest.json"
    files, supplement = prepare(manifest, mapping)
    indexes = current_indexes()
    lookup = {key: (aid, index["files"][aid]) for index in indexes.values()
              for key, aid in index["shared"].items() if aid in index["files"]}
    decisions = read(output / "decisions.json")
    levels = [level for level in LEVELS if any(row["level"] == level for row in decisions)]
    for row in decisions:
        status, level, glyph, label, key = (
            row[x] for x in ("status", "level", "glyph", "label", "key")
        )
        if status in ("unresolved", "existing_direct"):
            continue
        index = indexes[level]
        if "asset" in row:
            aid = supplement["shared"][key]
            path = files[aid][0]
        else:
            aid, path = lookup[lookup_key("word", row["word"]["text"], row["word"]["reading"])]
            key = lookup_key("word", row["word"]["text"], row["word"]["reading"])
        index["files"].setdefault(aid, path)
        index["shared"].setdefault(key, aid)
        if status.endswith("_context"):
            word = {name: row["word"][name] for name in ("text", "reading")}
            index.setdefault("reading_contexts", {}).setdefault(glyph, {}).setdefault(label, word)
    coverage = {}
    available = {key for index in indexes.values()
                 for key, aid in index["shared"].items() if aid in index["files"]}
    for level in levels:
        rows = [row for row in decisions if row["level"] == level]
        missing = [
            row for row in rows
            if lookup_key("kanji", row["glyph"], row["label"]) not in available
            and not selected_context(indexes, available, row["glyph"], row["label"], level)
        ]
        if any(row["status"] != "unresolved" for row in missing):
            raise ValueError(f"A planned reading did not resolve in {level}")
        coverage[level] = {"total": len(rows), "resolved": len(rows) - len(missing),
                           "unresolved": missing}
    write_json(output / "playback-coverage.json", coverage)
    for level in levels:
        write_json(output / index_path(level).name, indexes[level], sort_keys=level != "n5")
        if export:
            write_json(index_path(level), indexes[level], sort_keys=level != "n5")


def retry(output, log_path):
    manifest_path = output / "manifest.json"
    manifest = read(manifest_path)
    failures = {}
    for line in log_path.read_text(encoding="utf-8").splitlines():
        result = json.loads(line)
        if result.get("status") == "failed" and "Engine reading" in result["error"]:
            failures[result["audio_id"]] = result
    for asset in manifest["assets"]:
        if asset["id"] in failures:
            # Modern Japanese merges the sounds of ぢ/じ and づ/ず.
            spoken = asset["expected_reading"].translate(str.maketrans("ぢづ", "じず"))
            # If hiragana was misread as a particle, submit the same kana in katakana.
            asset["query_text"] = (
                "".join(chr(ord(c) + 96) if "ぁ" <= c <= "ゖ" else c for c in spoken)
                if asset["query_text"] == spoken else spoken
            )
            asset["expected_reading"] = spoken
    write_json(manifest_path, manifest)
    print(f"Prepared verified kana inputs for {len(failures)} engine mismatches")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--mapping", type=Path)
    mode.add_argument("--retry-log", type=Path)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--export-index", action="store_true")
    options = parser.parse_args()
    if options.mapping:
        playback(options.output, options.mapping, options.export_index)
    elif options.retry_log:
        retry(options.output, options.retry_log)
    else:
        build(options.output)
