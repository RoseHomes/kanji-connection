"""Build an N2 import using the pinned reference, dictionary and Thai editorial files."""

import argparse
import json
from collections import Counter, defaultdict

from import_learning_content import ROOT, capture
from jlpt_n5_reference import fetch_sources, load_reference, published
from prepare_jlpt_n3 import catalog_target, grammatical_group, target_for
from prepare_jlpt_n4 import (
    JMDICT,
    KANJIDIC,
    credit,
    meanings,
    read_kanjidic,
    split_words,
)
from prepare_jlpt_n5 import read_baseline, write_json

# isort: split
from app.content_revision import digest
from app.expansion_import import ImportPlan, Target, index_catalog, kana
from app.learning_paths import SCOPE_MEANING_PREFIX

OUTPUT = ROOT / "private/jlpt-n2-import"
EDITORIAL = ROOT / "content/jlpt-n2"
DICTIONARIES = ROOT / "private/dictionaries"

# One canonical assignment per lexical item at N2. Keep the other source row
# and the selected written form in the evidence, and teach variants in notes.
MERGED = {76: 78, 87: 88, 848: 847, 1123: 1122, 1216: 1215, 1267: 1268,
          1311: 1310, 1545: 1546, 1547: 1548, 1550: 1551}
REUSE_VARIANTS = {7: "空き", 1084: "漬ける", 1106: "出会い", 1418: "増える", 1571: "丸い"}

# These share a dictionary entry with another spelling or reading, but are
# taught separately because the spelling, use, meaning, or reading matters.
DISTINCT = {4, 22, 72, 108, 178, 181, 182, 183, 196, 243, 285, 357, 366, 367,
            526, 543, 587, 817, 922, 966, 1085, 1185, 1197, 1212, 1235, 1279, 1281,
            1282, 1284, 1300, 1301, 1370, 1526, 1683, 1726, 1738}


def load_inputs():
    fetch_sources(OUTPUT / "source", level=2)
    return load_reference(OUTPUT / "source", DICTIONARIES / "JMdict_e.gz", level=2)


def choose_targets(inventory, lookup):
    targets = {}
    for row in inventory:
        order = row["order"]
        if row["kind"] == "vocabulary":
            if order in MERGED:
                continue
            if not row["dictionary_pair_verified"] or not row["dictionary_senses"]:
                continue
            if order in REUSE_VARIANTS:
                alternative = (REUSE_VARIANTS[order], row["reading"])
                target = target_for(row, alternative)
                if not lookup[target.identity()] or not any(
                    (a["text"], a["reading"]) == alternative for a in row["aliases"]
                ):
                    raise ValueError(f"Canonical spelling requires review: {alternative}")
                targets[row["key"]] = target
                continue
        targets[row["key"]] = target_for(row)
    return targets


def assemble_paths(tables, glyphs, words, placements, sentences):
    themes, assigned = [], set()
    for line in (EDITORIAL / "topics.txt").read_text(encoding="utf-8").splitlines():
        key, title, category, orders = line.split("|")
        group = [words[int(order)] for order in orders.split()]
        keys = {word["key"] for word in group}
        if assigned & keys or len(keys) != len(group) or not keys <= placements.keys():
            raise ValueError(f"Invalid topical placement in {key}")
        assigned.update(keys)
        themes.append((key, title, category, group))
    groups = defaultdict(list)
    for row in words.values():
        if row["key"] in placements and row["key"] not in assigned:
            groups[grammatical_group(row)].append(row)
    themes.extend((key, title, "", group) for (key, title), group in sorted(
        groups.items(), key=lambda group: ("concepts", "actions", "expressions").index(group[0][0]),
    ))
    word_order = [row["key"] for _, _, _, group in themes for row in group]
    by_word = defaultdict(list)
    for glyph in glyphs:
        anchor = next((key for key in word_order if glyph["text"] in placements[key]["target"].text), None)
        by_word[anchor].append(placements[glyph["key"]])
    units, additions = [], defaultdict(list)
    for key, title, category, group in themes:
        for part, chunk in enumerate(split_words(group, size=24), 1):
            unit_key = f"{key}-{part:02d}"
            unit = {
                "key": unit_key, "title_th": f"{title} ({part})", "position": len(units),
                "intro_th": "ฝึกเชื่อมรูปเขียน คำอ่าน และความหมายของคำและคันจิระดับ N2",
                "items": [item for row in chunk for item in by_word[row["key"]]] + [
                    placements[row["key"]] for row in chunk
                ] + [sentence for row in chunk for sentence in sentences[row["order"]]],
            }
            units.append(unit)
            if category:
                additions[category].append({
                    **unit, "key": f"n2-{unit_key}", "title_th": f"{unit['title_th']} · N2",
                    "items": [placements[row["key"]] for row in chunk],
                })
    for part, chunk in enumerate(split_words(by_word[None], size=16), 1):
        units.append({
            "key": f"kanji-{part:02d}", "title_th": f"คันจิที่พบในคำประสม ({part})",
            "intro_th": "สังเกตความหมายและคำอ่านในคำประสมที่มีคันจิตัวนี้",
            "position": len(units), "items": chunk + sentences[f"kanji-{part:02d}"],
        })
    for unit in units:
        if not any(item["target"].kind == "sentence" for item in unit["items"]):
            raise ValueError(f"N2 unit has no contextual sentence: {unit['key']}")
    paths = [{"kind": "jlpt", "slug": "n2", "title_th": "JLPT N2", "level": 2, "position": 3, "units": units}]
    for slug, category_units in additions.items():
        path = next(p for p in tables["learning_paths"] if p["kind"] == "category" and p["slug"] == slug)
        position = max(u["sort_order"] for u in tables["learning_units"] if u["path_id"] == path["id"]) + 1
        for offset, unit in enumerate(category_units):
            unit["position"] = position + offset
        paths.append({
            "kind": "category", "slug": slug, "title_th": path["title_th"],
            "position": path["sort_order"], "units": category_units,
        })
    return paths


def build(baseline, inventory, release):
    tables = baseline["tables"]
    lookup = index_catalog(tables)
    targets = choose_targets(inventory, lookup)
    identities = {t.identity() for t in targets.values()}
    glyphs = [row for row in inventory if row["kind"] == "kanji"]
    words = {row["order"]: row for row in inventory if row["kind"] == "vocabulary"}
    kanji_th = meanings("kanji-th.txt", glyphs, editorial=EDITORIAL)
    vocab_th = meanings("vocabulary-th.txt", words.values(), editorial=EDITORIAL)
    kanjidic, provenance = read_kanjidic(DICTIONARIES / "kanjidic2.xml.gz", {r["text"] for r in glyphs})
    variants = defaultdict(list)
    for order, preferred in MERGED.items():
        variants[preferred].append(words[order])
    new, reuse, assignments, placements, decisions = [], [], [], {}, []
    for row in inventory:
        kind, order, key = row["kind"], row["order"], row["key"]
        is_kanji = kind == "kanji"
        thai = (kanji_th if is_kanji else vocab_th)[order]
        decision = {"reference": row, "thai_ai": thai}
        decisions.append(decision)
        target = targets.get(key)
        if not target:
            preferred = MERGED.get(order)
            if preferred and kind == "vocabulary":
                canonical = targets[words[preferred]["key"]]
                if not any((a["text"], a["reading"]) == (canonical.text, canonical.reading) for a in row["aliases"]):
                    raise ValueError(f"Unattested merged form: {row['text']}")
                decision.update(status="merged", canonical=canonical.model_dump(), reason="same lexical item")
            else:
                decision.update(status="excluded", reason="dictionary form or sense unresolved")
            continue
        identity = target.identity()
        note = ""
        if is_kanji:
            facts = kanjidic[target.text]
            readings = {
                group: list({kana(v): v for v in values if kana(v) in set(map(kana, facts["readings"][group]))}.values())
                for group, values in row["readings"].items()
            }
            if row["strokes"] not in facts["strokes"] or not any(readings.values()):
                raise ValueError(f"Kanjidic evidence differs for {target.text}")
            citation = f"KANJIDIC2 {target.text}, SHA-256 {provenance['sha256']}"
            values = {"readings": readings, "strokes": row["strokes"]}
            decision.update(kanjidic2=facts, confirmed_readings=readings)
        else:
            citation = f"JMdict {row['dictionary_id']}, {row['dictionary_match']}" if row["dictionary_id"] else row["dictionary_match"]
            aliases = {target_for(row, (a["text"], a["reading"])).identity() for a in row["aliases"]}
            collisions = (aliases - {identity}) & (identities | lookup.keys())
            found = lookup[identity]
            if collisions and not found and order not in DISTINCT:
                raise ValueError(f"Unreviewed canonical collision for {target.text}: {sorted(collisions)}")
            values = {
                "dictionary_id": row["dictionary_id"],
                "distinct_from": [Target(kind=kind, text=t[1], reading=t[2]) for t in sorted(collisions)]
                if not found else [],
            }
            if variants[order]:
                forms = "、".join(f"{v['text']}（{v['reading']}）" for v in variants[order])
                note = f"พบอีกแบบในชุดอ้างอิง {forms}"
            if order in REUSE_VARIANTS:
                note = f"ชุดอ้างอิงใช้รูป {row['text']}（{row['reading']}） · {thai}"
        matches = lookup[identity]
        if len(matches) > 1 or matches and not published(kind, matches[0]):
            raise ValueError(f"Canonical item is ambiguous or private: {target.key()}")
        if matches:
            canonical = matches[0]
            target = catalog_target(kind, canonical)
            reuse.append({"target": target, "row_sha256": digest(canonical)})
            decision.update(status="reused", canonical_id=canonical["id"], canonical_th=canonical["meaning_th"])
            if is_kanji and not canonical["meaning_th"]:
                note = f"{SCOPE_MEANING_PREFIX}{thai}"
        else:
            new.append({
                "target": target, "meaning_th": thai, "usage_notes": note,
                "credit": credit(KANJIDIC if is_kanji else JMDICT, f"{citation} · คำแปลไทยเรียบเรียงด้วย AI"),
                **values,
            })
            decision["status"] = "new"
            note = ""
        decision["canonical"] = target.model_dump()
        assignments.append({
            "reference_key": key, "target": target,
            "method": "exact" if identity == target_for(row).identity() else "reviewed_variant",
            "evidence": citation + (f" · {note}" if note and not is_kanji else ""),
        })
        placements[key] = {"target": target, "context_note_th": note}
    sentences, spoken = defaultdict(list), {}
    for line in (EDITORIAL / "sentences.txt").read_text(encoding="utf-8").splitlines():
        order, text, reading, pronunciation, thai, anchor = line.split("|")
        word = words[int(order)] if order.isdecimal() else None
        if (word and word["key"] not in placements) or anchor not in text:
            raise ValueError(f"Example lacks a published anchor: {text}")
        if not word and not order.startswith("kanji-"):
            raise ValueError(f"Unknown example unit: {order}")
        target = Target(kind="sentence", text=text, reading=reading)
        new.append({
            "target": target, "meaning_th": thai,
            "credit": credit(release.source_url, f"ประโยคแต่งสำหรับสอน {anchor} · {word['key'] if word else order}", original=True),
        })
        sentences[int(order) if word else order].append({"target": target, "required": False})
        spoken[text] = pronunciation or reading
    paths = assemble_paths(tables, glyphs, words, placements, sentences)
    plan = ImportPlan(
        catalog_sha256=baseline["sha256"], reference=release, new_content=new,
        reuse=reuse, assignments=assignments, paths=paths,
    )
    write_json(OUTPUT / "import-manifest.json", plan.model_dump(mode="json"))
    write_json(OUTPUT / "editorial-evidence.json", {
        "entries": decisions, "sentence_spoken_readings": spoken,
        "kanjidic2": provenance, "jmdict": release.manifest["dictionary"],
    })
    print(json.dumps({
        "reference": release.manifest["counts"],
        "decisions": {kind: Counter(d["status"] for d in decisions if d["reference"]["kind"] == kind)
                      for kind in ("kanji", "vocabulary")},
        "sentences": len(spoken), "units": {path.slug: len(path.units) for path in plan.paths},
        "manifest_sha256": digest(plan.model_dump(mode="json")),
    }))
    return plan


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture-current", action="store_true")
    args = parser.parse_args()
    if args.capture_current:
        print(json.dumps(capture(OUTPUT)))
    inventory, release, _ = load_inputs()
    write_json(OUTPUT / "inventory.json", inventory)
    build(read_baseline(OUTPUT / "catalog-snapshot.json"), inventory, release)


if __name__ == "__main__":
    main()
