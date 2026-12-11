"""Prepare VOICEVOX jobs and assemble the verified N1 playback index."""

import argparse
from pathlib import Path

from generate_voicevox_audio import audio_id
from import_learning_content import write_json
from prepare_jlpt_n1 import EDITORIAL, OUTPUT, ROOT
from prepare_n3_audio import build, playback, read
from publish_japanese_audio import lookup_key

AUDIO = OUTPUT / "audio"
INDEX = ROOT / "frontend/public/assets/japanese-audio-n1-index.json"
SPOKEN = {"延いては": "ひいてわ", "若しくは": "もしくわ"}


def add_supplemental_contexts():
    source = EDITORIAL / "supplemental-audio-contexts.tsv"
    if not source.exists():
        return
    manifest_path = AUDIO / "manifest.json"
    context_path = AUDIO / "contexts.json"
    manifest, context = read(manifest_path), read(context_path)
    asset_ids = {a["id"] for a in manifest["assets"]}
    for line in source.read_text(encoding="utf-8").splitlines():
        glyph, label, form, sound, thai, evidence = line.split("\t")
        if glyph not in form or not evidence.startswith("https://"):
            raise ValueError(f"Invalid supplementary audio evidence: {form}")
        word = {"text": form, "reading": sound}
        context["contexts"].setdefault(glyph, []).append({**word, "meaning_th": thai})
        context["reading_contexts"].setdefault(glyph, {})[label] = word
        missing = context["readings_without_exact_clip"].get(glyph, [])
        if label in missing:
            missing.remove(label)
        if glyph in context["glyphs_without_context"]:
            context["glyphs_without_context"].remove(glyph)
        identity = f"N1:{form}:{sound}"
        asset = audio_id(identity)
        if asset in asset_ids:
            raise ValueError(f"Conflicting supplementary audio: {form}/{sound}")
        asset_ids.add(asset)
        key = lookup_key("word", form, sound)
        manifest["assets"].append({
            "id": asset, "input": identity, "query_text": sound,
            "expected_reading": sound, "path": f"wav/{asset}.wav",
            "status": "ready_for_preview", "content_ids": [key],
        })
        manifest["content"].append({
            "id": key, "audio_id": asset, "text": form, "type": "vocabulary",
            "verified_reading": sound, "status": "ready_for_preview",
            "references": [{"table": "learning_path_items", "chapter": "", "lesson_slug": "jlpt:n1",
                            "source_url": evidence}],
            "catalog": {"jlpt_levels": [1]},
        })
    manifest["counts"].update(ready_audio_assets=len(manifest["assets"]), ready_for_preview=len(manifest["content"]),
                              contextual_kanji=len(context["contexts"]))
    write_json(manifest_path, manifest)
    write_json(context_path, context)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mapping", type=Path)
    parser.add_argument("--export-index", action="store_true")
    args = parser.parse_args()
    if args.mapping:
        playback(args.mapping, args.export_index, AUDIO, INDEX)
    else:
        build(OUTPUT, EDITORIAL, 1, SPOKEN)
        add_supplemental_contexts()


if __name__ == "__main__":
    main()
