"""Build the N1 import and its review evidence from the pinned dictionaries."""

import argparse
import json
import re
from collections import Counter, defaultdict

from import_learning_content import ROOT, capture, read_baseline, write_json
from jlpt_n5_reference import audit_matches, fetch_sources, load_reference, published
from prepare_jlpt_n3 import catalog_target, target_for
from prepare_jlpt_n4 import JMDICT, KANJIDIC, credit, read_kanjidic

# isort: split
from app.content_revision import digest
from app.expansion_import import ImportPlan, Target, index_catalog, kana, pair
from app.learning_paths import SCOPE_MEANING_PREFIX

OUTPUT = ROOT / "private/jlpt-n1-import"
EDITORIAL = ROOT / "content/jlpt-n1"
DICTIONARIES = ROOT / "private/dictionaries"


def load_inputs():
    fetch_sources(OUTPUT / "source", level=1)
    return load_reference(OUTPUT / "source", DICTIONARIES / "JMdict_e.gz", level=1)


def rows(name, columns):
    for number, line in enumerate((EDITORIAL / name).read_text(encoding="utf-8").splitlines(), 1):
        if not line:
            continue
        values = line.split("\t")
        if len(values) != columns or not all(values):
            raise ValueError(f"Invalid {name} row {number}")
        yield values


def confirmed_kanji(row, facts):
    readings = {
        group: list({
            kana(r): r for r in values
            if kana(r) in {kana(s) for s in facts["readings"][group]}
        }.values())
        for group, values in row["readings"].items()
    }
    if row["strokes"] not in facts["strokes"] or not any(readings.values()):
        raise ValueError(f"Kanji evidence differs for {row['text']}")
    return readings


def select_canonical(ref, catalog):
    target = (
        target_for(ref, (ref["canonical_form"], ref.get("canonical_reading", ref["reading"])))
        if ref.get("canonical_form") else target_for(ref)
    )
    exact = catalog.get(target.identity(), [])
    if exact:
        return target
    if not ref.get("dictionary_id") and ref["text"] != "矢鱈に":
        return target
    same_reading = [
        catalog[identity][0] for a in ref["aliases"]
        if a["reading"] == ref["reading"]
        and all(not sense["written_restrictions"] or a["text"] in sense["written_restrictions"]
                for sense in ref["dictionary_senses"])
        and len(catalog.get(identity := pair("vocabulary", a["text"], a["reading"]), ())) == 1
        and published("vocabulary", catalog[identity][0])
        and str(catalog[identity][0]["provenance"].get("jmdict_id")) == str(ref["dictionary_id"])
    ]
    if same_reading:
        return catalog_target("vocabulary", min(same_reading, key=lambda existing: existing["id"]))
    return target


def reconcile_spellings(selected_refs, catalog):
    targets = {key: select_canonical(ref, catalog) for key, ref in selected_refs.items()}
    spellings = defaultdict(list)
    for key, ref in selected_refs.items():
        if ref.get("dictionary_id"):
            senses = tuple((tuple(s["pos"]), tuple(s["gloss_en"])) for s in ref["dictionary_senses"])
            spellings[ref["dictionary_id"], ref["reading"], senses].append(key)
    for group in spellings.values():
        preferred = min(group, key=lambda key: not bool(catalog.get(targets[key].identity())))
        target = targets[preferred]
        for key in group:
            ref = selected_refs[key]
            if any((a["text"], a["reading"]) == (target.text, target.reading) for a in ref["aliases"]):
                targets[key] = target
    return targets


def build(baseline, inventory, release, examples):
    tables = baseline["tables"]
    catalog = index_catalog(tables)
    references = {target_for(row).identity(): row for row in inventory}
    matches, catalog_sentences = audit_matches(inventory, tables, examples)
    kanjidic, source = read_kanjidic(
        DICTIONARIES / "kanjidic2.xml.gz",
        {row["text"] for row in inventory if row["kind"] == "kanji"},
    )
    decisions = {}
    for row, match in zip(inventory, matches, strict=True):
        key = row["key"]
        if key != match["key"]:
            raise ValueError("Reference audit order differs from the pinned inventory")
        decisions[key] = {"reference": row, "catalog_audit": match, "status": "pending_editorial"}
        if row["kind"] == "kanji":
            facts = kanjidic[row["text"]]
            decisions[key].update(kanjidic2=facts, confirmed_readings=confirmed_kanji(row, facts))
        elif not row["dictionary_pair_verified"] or not row["dictionary_senses"]:
            decisions[key]["status"] = "pending_dictionary_resolution"

    units = {}
    for key, title, intro in rows("units.tsv", 3):
        if key in units:
            raise ValueError(f"Repeated unit {key}")
        units[key] = {"key": key, "title_th": title, "intro_th": intro, "position": len(units), "items": []}
    if not units:
        raise ValueError("No N1 units were authored")

    new, reuse, assignments = [], [], []
    reviewed = set()
    entries = list(rows("entries.tsv", 5))
    if (EDITORIAL / "entries-extension.tsv").exists():
        entries.extend(rows("entries-extension.tsv", 5))
    contextual_notes = {
        pair("vocabulary", form, reading): note
        for form, reading, note in rows("vocabulary-context.tsv", 3)
    } if (EDITORIAL / "vocabulary-context.tsv").exists() else {}
    selected_refs = {}
    for unit, form, reading, sense_indexes, thai in entries:
        kind = "kanji" if reading == "-" else "vocabulary"
        ref = references[pair(kind, form, "" if kind == "kanji" else reading)]
        selected_refs[ref["key"]] = ref
    canonical_targets = reconcile_spellings(selected_refs, catalog)
    vocabulary_by_id = defaultdict(set)
    for word in tables["vocabularies"]:
        if number := word["provenance"].get("jmdict_id"):
            vocabulary_by_id[str(number)].add(pair("vocabulary", word["written_form"], word["reading"]))
    for key, ref in selected_refs.items():
        if number := ref.get("dictionary_id"):
            vocabulary_by_id[number].add(canonical_targets[key].identity())
    planned_identities = {t.identity() for t in canonical_targets.values()}
    claimed = {}
    unit_refs = defaultdict(set)
    for unit, form, reading, sense_indexes, thai in entries:
        kind = "kanji" if reading == "-" else "vocabulary"
        identity = pair(kind, form, "" if kind == "kanji" else reading)
        ref = references[identity]
        key = ref["key"]
        if key in reviewed or not re.search(r"[ก-๛]", thai):
            raise ValueError(f"Duplicate or invalid Thai editorial entry: {ref['key']}")
        reviewed.add(key)
        decision = decisions[key]
        target = canonical_targets[key]
        unit_refs[unit].add(form)
        if kind == "kanji":
            if sense_indexes != "-":
                raise ValueError(f"Unexpected JMdict sense for {form}")
            citation = f"KANJIDIC2 {form} · SHA-256 {source['sha256']}"
            values = {"readings": decision["confirmed_readings"], "strokes": ref["strokes"]}
        else:
            if not ref["dictionary_pair_verified"]:
                raise ValueError(f"Unconfirmed form and reading: {form} / {reading}")
            selection = [int(index) for index in sense_indexes.split(",")]
            senses = ref["dictionary_senses"]
            if len(selection) != len(set(selection)) or not all(1 <= n <= len(senses) for n in selection):
                raise ValueError(f"Invalid sense selection for {form} / {reading}")
            decision["selected_senses"] = [senses[n - 1] for n in selection]
            parts_of_speech = sorted({
                pos for sense in decision["selected_senses"] for pos in sense["pos"]
            })
            citation = (
                f"JMdict {ref['dictionary_id']} · {ref['dictionary_match']} "
                f"· selected pair-compatible senses {sense_indexes}"
                if ref["dictionary_id"] else ref["dictionary_match"]
            ) + (f" · POS {', '.join(parts_of_speech)}" if parts_of_speech else "")
            values = {"dictionary_id": ref["dictionary_id"]}

        found = catalog.get(target.identity(), [])
        if target.identity() in claimed:
            decision.update(
                status="merged", thai_ai=thai, canonical=target.model_dump(),
                canonical_reference_key=claimed[target.identity()],
            )
            continue
        claimed[target.identity()] = key
        note = (
            f"ชุดอ้างอิงใช้รูป {form}（{reading}）"
            if kind == "vocabulary" and identity != target.identity() else ""
        )
        if register := contextual_notes.get(identity):
            note = " · ".join(filter(None, (note, register)))
        if found:
            if len(found) != 1 or not published(kind, found[0]):
                raise ValueError(f"Canonical identity requires resolution: {identity}")
            canonical = found[0]
            target = catalog_target(kind, canonical)
            reuse.append({"target": target, "row_sha256": digest(canonical)})
            decision.update(status="reused", canonical_id=canonical["id"], canonical_th=canonical["meaning_th"])
            if thai != canonical["meaning_th"]:
                note = " · ".join(filter(None, (SCOPE_MEANING_PREFIX + thai, note)))
        else:
            if kind == "vocabulary" and ref["dictionary_id"]:
                aliases = {
                    pair("vocabulary", a["text"], a["reading"]) for a in ref["aliases"]
                }
                same_dictionary = vocabulary_by_id[ref["dictionary_id"]] - {target.identity()}
                if same_dictionary - aliases:
                    raise ValueError(f"Shared JMdict identity needs explicit evidence: {identity} / {same_dictionary - aliases}")
                distinct = (aliases & (catalog.keys() | planned_identities)) - {target.identity()}
                if distinct:
                    values["distinct_from"] = [
                        Target(kind="vocabulary", text=other[1], reading=other[2])
                        for other in sorted(distinct)
                    ]
                    decision["retained_distinct_forms"] = [t.model_dump() for t in values["distinct_from"]]
            decision["status"] = "new"
            new.append({
                "target": target, "meaning_th": thai,
                "credit": credit(KANJIDIC if kind == "kanji" else JMDICT, f"{citation} · คำแปลไทยเรียบเรียงด้วย AI"),
                **values,
            })
        decision.update(thai_ai=thai, canonical=target.model_dump())
        assignments.append({
            "reference_key": key, "target": target, "evidence": citation,
            "method": "exact" if identity == target.identity() else "reviewed_variant",
        })
        units[unit]["items"].append({"target": target, "context_note_th": note})

    spoken_readings = {}
    originals = list(rows("sentences.tsv", 6))
    if (EDITORIAL / "sentences-extension.tsv").exists():
        originals.extend(rows("sentences-extension.tsv", 6))
    for unit, anchor, sentence, reading, spoken, thai in originals:
        items = units[unit]["items"]
        if anchor not in sentence or anchor not in unit_refs[unit]:
            raise ValueError(f"Sentence has no vocabulary anchor in {unit}: {sentence}")
        target = Target(kind="sentence", text=sentence, reading=reading)
        if sentence in spoken_readings or not target.identity()[2]:
            raise ValueError(f"Duplicate sentence or missing reading: {sentence}")
        spoken_target = Target(kind="sentence", text=sentence, reading=spoken)
        spoken_readings[sentence] = spoken_target.reading
        found = catalog.get(target.identity(), [])
        if found:
            if len(found) != 1 or not published("sentence", found[0]) or thai != found[0]["meaning_th"]:
                raise ValueError(f"Canonical example requires resolution: {sentence}")
            target = catalog_target("sentence", found[0])
            reuse.append({"target": target, "row_sha256": digest(found[0])})
        else:
            new.append({
                "target": target, "meaning_th": thai,
                "credit": credit(release.source_url, f"ประโยคแต่งสำหรับสอน {anchor} · {unit}", original=True),
            })
        items.append({"target": target, "required": False})
    if (EDITORIAL / "corpus-sentences.tsv").exists():
        for unit, anchor, sentence, reading, spoken, thai, sentence_id, author, historical_license in rows("corpus-sentences.tsv", 9):
            if anchor not in sentence or (anchor not in unit_refs[unit] and not any(
                len(form) == 1 and form in sentence for form in unit_refs[unit]
            )):
                raise ValueError(f"Corpus sentence has no matching unit anchor: {sentence}")
            if not sentence_id.isdecimal() or historical_license not in {"CC BY 2.0 FR", "CC0 1.0"}:
                raise ValueError(f"Invalid corpus attribution: {sentence}")
            target = Target(kind="sentence", text=sentence, reading=reading)
            Target(kind="sentence", text=sentence, reading=spoken)
            if sentence in spoken_readings or target.identity() in catalog:
                raise ValueError(f"Corpus sentence requires canonical reconciliation: {sentence}")
            spoken_readings[sentence] = spoken
            new.append({
                "target": target, "meaning_th": thai,
                "credit": {
                    "source_url": f"https://tatoeba.org/sentences/show/{sentence_id}",
                    "attribution": f"{author} · Tatoeba",
                    "license": historical_license,
                    "evidence": "ข้อความจาก Tatoeba ตรวจเทียบกับชุดส่งออก · คำแปลไทยเรียบเรียงด้วย AI",
                },
            })
            units[unit]["items"].append({"target": target, "required": False})
    for unit in units.values():
        if not any(i["target"].kind == "sentence" for i in unit["items"]):
            raise ValueError(f"No example sentence for {unit['key']}")

    paths = [{
        "kind": "jlpt", "slug": "n1", "title_th": "JLPT N1", "level": 1,
        "position": 4, "units": list(units.values()),
    }]
    if (EDITORIAL / "categories.tsv").exists():
        placements = defaultdict(list)
        for unit_key, category_slug, forms in rows("categories.tsv", 3):
            unit = units[unit_key]
            wanted = set(forms.split())
            items = [item for item in unit["items"]
                     if item["target"].kind == "vocabulary" and item["target"].text in wanted]
            if len(items) != len(wanted) or len(items) < 5:
                raise ValueError(f"Incomplete category selection: {unit_key}")
            placements[category_slug].append({**unit, "items": items})
        categories = {r["slug"]: r for r in tables["learning_paths"] if r["kind"] == "category"}
        for slug, additions in placements.items():
            category = categories[slug]
            offset = max(
                (row["sort_order"] for row in tables["learning_units"] if row["path_id"] == category["id"]),
                default=-1,
            ) + 1
            paths.append({
                "kind": "category", "slug": slug, "title_th": category["title_th"],
                "position": category["sort_order"],
                "units": [
                    {**unit, "position": offset + index, "title_th": f"{unit['title_th']} · N1"}
                    for index, unit in enumerate(additions)
                ],
            })
    plan = ImportPlan(
        catalog_sha256=baseline["sha256"], reference=release, new_content=new,
        reuse=reuse, assignments=assignments, paths=paths,
    )
    counts = {
        kind: Counter(d["status"] for d in decisions.values() if d["reference"]["kind"] == kind)
        for kind in ("kanji", "vocabulary")
    }
    write_json(OUTPUT / "inventory.json", inventory)
    write_json(OUTPUT / "import-manifest.json", plan.model_dump(mode="json"))
    write_json(OUTPUT / "editorial-evidence.json", {
        "entries": list(decisions.values()), "sentence_spoken_readings": spoken_readings,
        "kanjidic2": source, "jmdict": release.manifest["dictionary"],
        "reusable_catalog_sentence_references": catalog_sentences,
    })
    print(json.dumps({
        "reference": release.manifest["counts"], "decisions": counts,
        "sentences": len(spoken_readings), "units": len(units),
        "manifest_sha256": digest(plan.model_dump(mode="json")),
    }))
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture-current", action="store_true")
    parser.add_argument("--require-complete", action="store_true")
    args = parser.parse_args()
    if args.capture_current:
        print(json.dumps(capture(OUTPUT)))
    baseline = read_baseline(OUTPUT / "catalog-snapshot.json")
    counts = build(baseline, *load_inputs())
    if args.require_complete and any(n for count in counts.values() for state, n in count.items()
                                     if state.startswith("pending_")):
        raise SystemExit("N1 has pending entries and is not ready for a full production release")


if __name__ == "__main__":
    main()
