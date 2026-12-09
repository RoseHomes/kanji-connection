"""Build the reviewed N4 plan against a read-only catalog snapshot."""

import argparse
import gzip
import json
from collections import Counter, defaultdict
from xml.etree import ElementTree

from import_learning_content import ROOT, capture
from jlpt_n5_reference import fetch_sources, load_reference, published, verify_file
from prepare_jlpt_n5 import read_baseline, write_json

# isort: split
from app.content_revision import digest
from app.expansion_import import ImportPlan, Target, index_catalog, kana

OUTPUT = ROOT / "private/jlpt-n4-import"
EDITORIAL = ROOT / "content/jlpt-n4"
DICTIONARIES = ROOT / "private/dictionaries"
EDRDG = "Electronic Dictionary Research and Development Group (EDRDG)"
JMDICT = "https://www.edrdg.org/jmdict/j_jmdict.html"
KANJIDIC = "https://www.edrdg.org/wiki/KANJIDIC_Project.html"
LICENSE = "https://creativecommons.org/licenses/by-sa/4.0/"
NOTES = {
    9: "空く ใช้เมื่อที่นั่งหรือสถานที่ว่างลง ส่วน 開く（あく）ใช้เมื่อสิ่งที่ปิดอยู่เปิดออก",
    14: "あす เป็นคำอ่านอีกแบบของ 明日（あした） มักพบในการประกาศหรือในภาษาเขียน",
    28: "รวมค่าที่ระบุ เช่น 十歳以下 รวมเด็กอายุสิบปี",
    35: "เมื่อใช้บอกจำนวน ให้รวมค่าที่ระบุด้วย",
    41: "ในหน่วยนี้ใช้ความหมายว่าเต็มหรือมีมาก ส่วน 一杯 ใช้บอกจำนวนหนึ่งแก้วหรือหนึ่งชามได้",
    106: "รูปเขียน N4 คือ 下りる（おりる） มักใช้กับการลงสู่ที่ต่ำ ส่วน 降りる ใช้บ่อยเมื่อลงจากรถ",
    123: "ガス คือแก๊ส ส่วน ガソリン คือน้ำมันเบนซิน",
    287: "十分（じゅうぶん）แปลว่าเพียงพอ ส่วน 十分（じゅっぷん）แปลว่าสิบนาที",
    370: "尋ねる หมายถึงถาม ส่วน 訪ねる ที่อ่านเหมือนกันหมายถึงไปเยี่ยม",
    371: "訪ねる หมายถึงไปเยี่ยม ส่วน 尋ねる ที่อ่านเหมือนกันหมายถึงถาม",
    441: "治る ใช้กับอาการป่วยที่หาย ส่วน 直る ใช้กับสิ่งของที่ซ่อมแล้วหรือสภาพที่กลับเป็นปกติ",
    442: "直る ใช้กับสิ่งของที่ซ่อมแล้วหรือสภาพที่กลับเป็นปกติ ส่วน 治る ใช้กับอาการป่วยที่หาย",
    512: "อ่าน ひらく เมื่อหมายถึงเปิดหรือจัดงาน เช่น 展覧会を開く",
    564: "皆（みな）มักพบในภาษาเขียนหรือภาษาที่เป็นทางการกว่า みんな",
}
DISTINCTIONS = {9: ("開く", "あく"), 14: ("明日", "あした"), 564: ("みんな", "みんな")}
VARIANTS = {106: ("降りる", "おりる")}
# One-based positions within the written-form/reading-filtered dictionary senses.
FOCUS = {
    3: (1,),
    41: (3, 4, 6),
    9: (3, 4),
    14: (1,),
    38: (1, 2),
    123: (1, 2),
    192: (1,),
    199: (1,),
    287: (1, 2),
    315: (1,),
    387: (2,),
    397: (1,),
    477: (3,),
    508: (1,),
    512: (5,),
    513: (1,),
    564: (1,),
    580: (1,),
}
CATEGORY_TOPICS = {
    1: "food-and-drink",
    2: "places-and-travel",
    3: "family-and-people",
    7: "everyday-objects",
    9: "dates-and-time",
}


def meanings(filename, rows, *, editorial=EDITORIAL):
    result = {}
    lines = (editorial / filename).read_text(encoding="utf-8").splitlines()
    for line, row in zip(lines, rows, strict=True):
        order, text, gloss = line.split("|")
        if int(order) != row["order"] or text != row["text"] or not gloss:
            raise ValueError(f"Thai gloss identity differs from {filename}: {line}")
        result[int(order)] = gloss
    return result


def read_kanjidic(path, glyphs):
    metadata = json.loads(path.with_name(path.name + ".source.json").read_bytes())
    root = ElementTree.fromstring(
        gzip.decompress(verify_file(path, metadata["sha256"]))
    )
    result = {}
    for node in root.findall("character"):
        glyph = node.findtext("literal")
        if glyph not in glyphs:
            continue
        result[glyph] = {
            "strokes": [int(x.text) for x in node.findall("misc/stroke_count")],
            "readings": {
                kind: [
                    x.text
                    for x in node.findall("reading_meaning/rmgroup/reading")
                    if x.get("r_type") == dictionary_kind
                ]
                for kind, dictionary_kind in (("on", "ja_on"), ("kun", "ja_kun"))
            },
            "gloss_en": [
                x.text
                for x in node.findall("reading_meaning/rmgroup/meaning")
                if "m_lang" not in x.attrib
            ],
        }
    return result, metadata


def make_target(kind, text, reading=""):
    return Target(kind=kind, text=text, reading=reading)


def credit(url, evidence, *, original=False):
    return {
        "source_url": url,
        "license": "CC BY-SA 4.0",
        "attribution": (
            "Kanji Connection · ตัวอย่างแต่งใหม่และตรวจด้วย AI"
            if original
            else f"{EDRDG} · OpenJLPT · Jonathan Waller (Tanos)"
        ),
        "evidence": f"{evidence} · {LICENSE}",
    }


def split_words(words, size=19):
    groups = (len(words) + size - 1) // size
    for index in range(groups):
        yield words[index * len(words) // groups : (index + 1) * len(words) // groups]


def build(output, baseline, inventory, release):
    tables = baseline["tables"]
    lookup = index_catalog(tables)
    counts = release.manifest["counts"]["N4"]
    glyphs = [row for row in inventory if row["kind"] == "kanji"]
    words = {row["order"]: row for row in inventory if row["kind"] == "vocabulary"}
    kanji_th = meanings("kanji-th.txt", glyphs)
    vocab_th = meanings("vocabulary-th.txt", words.values())
    kanjidic, metadata = read_kanjidic(
        DICTIONARIES / "kanjidic2.xml.gz", {r["text"] for r in glyphs}
    )
    new, reuse, assignments, editorial, selected, audio_sentences = (
        [],
        {},
        [],
        [],
        {},
        {},
    )

    def use(kind, target, canonical):
        reuse[target.identity()] = {"target": target, "row_sha256": digest(canonical)}
        if not published(kind, canonical):
            raise ValueError(f"Canonical item is unavailable: {target.key()}")

    for row in inventory:
        kind, order = row["kind"], row["order"]
        glyph = kind == "kanji"
        text, reading = row["text"], row.get("reading", "")
        target = make_target(kind, text, reading)
        thai = (kanji_th if glyph else vocab_th)[order]
        note = "" if glyph else NOTES.get(order, "")
        distinct = []
        exact_match = True
        decision = {
            "key": row["key"],
            "form": text,
            "reading": reading,
            "thai_ai": thai,
            "intended_reference_gloss_en": row["reference_gloss_en"],
            "context_note_th": note,
        }
        editorial.append(decision)
        if glyph:
            facts = kanjidic[text]
            # The pinned level list can contain a reading removed from a later dictionary.
            readings = {
                group: [
                    value
                    for value in dict.fromkeys(values)
                    if kana(value) in set(map(kana, facts["readings"][group]))
                ]
                for group, values in row["readings"].items()
            }
            decision.update(
                confirmed_kanjidic2=facts,
                used_readings=readings,
                omitted_readings={
                    g: sorted(set(values) - set(readings[g]))
                    for g, values in row["readings"].items()
                },
            )
            if row["strokes"] not in facts["strokes"] or not any(readings.values()):
                decision.update(
                    status="excluded",
                    reason="KANJIDIC2 stroke count or readings could not be confirmed",
                )
                continue
            url = KANJIDIC
            evidence = f"KANJIDIC2 {text}; snapshot SHA-256 {metadata['sha256']}"
        else:
            senses = row["dictionary_senses"]
            focus = FOCUS.get(order, ())
            if any(index > len(senses) for index in focus):
                raise ValueError(f"JMdict focus no longer matches {text}")
            decision.update(
                jmdict_id=row["dictionary_id"],
                dictionary_match=row["dictionary_match"],
                confirmed_applicable_senses=senses,
                focused_senses=focus,
                pos=row["pos"],
                variants=row["aliases"],
            )
            if not row["dictionary_pair_verified"] or not senses:
                decision.update(
                    status="excluded",
                    reason="OpenJLPT pair or an applicable JMdict sense could not be confirmed",
                )
                continue
            url = JMDICT
            evidence = (
                f"JMdict {row['dictionary_id']}; {row['dictionary_match']}; "
                f"OpenJLPT gloss: {' / '.join(row['reference_gloss_en'])}"
            )
            if focus:
                evidence += f"; reviewed applicable sense positions {', '.join(map(str, focus))}"
            if order in VARIANTS:
                target = make_target(kind, *VARIANTS[order])
                exact_match = False
                evidence += (
                    f"; same reading and overlapping senses: {text} → {target.text}"
                )
            if order in DISTINCTIONS:
                alternate = make_target(kind, *DISTINCTIONS[order])
                if lookup[alternate.identity()]:
                    distinct = [alternate]
                    evidence += f"; N4 pronunciation or sense differs from {alternate.text} ({alternate.reading})"
        matches = lookup[target.identity()]
        if len(matches) > 1:
            raise ValueError(f"Ambiguous canonical item: {target.key()}")
        if matches:
            canonical = matches[0]
            target = make_target(
                kind,
                canonical.get("character") or canonical["written_form"],
                canonical.get("reading", ""),
            )
            use(kind, target, canonical)
            decision.update(
                status="reused",
                canonical_th=canonical["meaning_th"],
                canonical_id=canonical["id"],
            )
        else:
            if not exact_match:
                raise ValueError(
                    f"Expected canonical variant is absent: {target.key()}"
                )
            entry = {
                "target": target,
                "meaning_th": thai,
                "usage_notes": note,
                "credit": credit(url, evidence + "; คำแปลไทยเรียบเรียงและตรวจด้วย AI"),
            }
            if glyph:
                entry.update(readings=readings, strokes=row["strokes"])
            else:
                entry.update(dictionary_id=row["dictionary_id"], distinct_from=distinct)
            new.append(entry)
            decision["status"] = "new"
        assignments.append(
            {
                "reference_key": row["key"],
                "target": target,
                "method": "exact" if exact_match else "reviewed_variant",
                "evidence": evidence,
            }
        )
        decision.update(canonical=target.model_dump(), evidence=evidence)
        placement = {"target": target}
        if note and matches:
            placement["context_note_th"] = note
        if glyph and matches and (not canonical["meaning_th"] or text == "注"):
            placement["context_note_th"] = f"ความหมายในหน่วยนี้ {thai}"
        selected[row["key"]] = placement

    topics, used = [], set()
    for line in (EDITORIAL / "topics.txt").read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#"):
            continue
        title, raw_orders = line.split("|")
        orders = list(map(int, raw_orders.split()))
        if used.intersection(orders) or len(orders) != len(set(orders)):
            raise ValueError(
                f"Repeated topical word in {title}: {used.intersection(orders)}"
            )
        used.update(orders)
        topics.append((title, [words[o] for o in orders]))
    topics.append(
        ("การกระทำและการเปลี่ยนแปลง", [row for o, row in words.items() if o not in used])
    )

    units, categories, order_to_unit = [], defaultdict(list), {}
    category_paths = {
        x["slug"]: x for x in tables["learning_paths"] if x["kind"] == "category"
    }
    words_to_glyphs = defaultdict(list)
    # Slot each glyph by the first N4 word containing it. This is a written-form
    # relationship and makes no assertion about standalone pronunciation.
    word_sequence = [
        row for _, group in topics for row in group if row["key"] in selected
    ]
    for row in glyphs:
        if row["key"] not in selected:
            continue
        word = next((w for w in word_sequence if row["text"] in w["text"]), None)
        words_to_glyphs[word["order"] if word else None].append(row)
    for topic, (title, group) in enumerate(topics, 1):
        eligible = [row for row in group if row["key"] in selected]
        for part, chunk in enumerate(split_words(eligible), 1):
            kanji = [glyph for row in chunk for glyph in words_to_glyphs[row["order"]]]
            unit = {
                "key": f"topic-{topic:02d}-{part:02d}",
                "title_th": f"{title} ({part})",
                "intro_th": "ฝึกคำศัพท์และคันจิ N4 ตามชุดอ้างอิง OpenJLPT ประโยคอาจมีคำพื้นฐานจาก N5",
                "position": len(units),
                "items": [selected[row["key"]] for row in kanji + chunk],
            }
            units.append(unit)
            for row in chunk:
                order_to_unit[row["order"]] = unit
            if category := CATEGORY_TOPICS.get(topic):
                categories[category].append((unit, kanji + chunk))
    for part, chunk in enumerate(split_words(words_to_glyphs[None], size=12), 1):
        units.append(
            {
                "key": f"kanji-{part:02d}",
                "title_th": f"คันจิในคำประสม ({part})",
                "intro_th": "ฝึกจำความหมายของตัวอักษรและสังเกตคำอ่านที่เปลี่ยนไปตามคำประสม",
                "position": len(units),
                "items": [selected[row["key"]] for row in chunk],
            }
        )

    for line in (EDITORIAL / "sentences.txt").read_text(encoding="utf-8").splitlines():
        order, japanese, reading, spoken, thai = line.split("|")
        order = int(order)
        target = make_target("sentence", japanese, reading)
        if lookup[target.identity()]:
            use("sentence", target, lookup[target.identity()][0])
        else:
            new.append(
                {
                    "target": target,
                    "meaning_th": thai,
                    "credit": credit(
                        release.source_url,
                        "ประโยคแต่งใหม่สำหรับ Kanji Connection",
                        original=True,
                    ),
                }
            )
        order_to_unit[order]["items"].append({"target": target, "required": False})
        audio_sentences[japanese] = spoken

    paths = [
        {
            "kind": "jlpt",
            "slug": "n4",
            "title_th": "JLPT N4",
            "level": 4,
            "position": 1,
            "units": units,
        }
    ]
    for slug, proposed in categories.items():
        current = category_paths[slug]
        existing = {
            (kind, row[column])
            for row in tables["learning_path_items"]
            if row["path_id"] == current["id"]
            for kind, column in (("kanji", "kanji_id"), ("vocabulary", "vocabulary_id"))
            if row[column] is not None
        }
        position = (
            max(
                row["sort_order"]
                for row in tables["learning_units"]
                if row["path_id"] == current["id"]
            )
            + 1
        )
        extensions = []
        for unit, rows in proposed:
            items = [
                selected[row["key"]]
                for row in rows
                if not any(
                    (row["kind"], candidate["id"]) in existing
                    for candidate in lookup[selected[row["key"]]["target"].identity()]
                )
            ]
            if len(items) >= 5:
                extensions.append(
                    {
                        **unit,
                        "key": f"n4-{unit['key']}",
                        "title_th": f"{unit['title_th']} · N4",
                        "intro_th": "ฝึกคำศัพท์ตามหัวข้อ ระดับ N4",
                        "position": position + len(extensions),
                        "items": items,
                    }
                )
        if extensions:
            paths.append(
                {
                    "kind": "category",
                    "slug": slug,
                    "title_th": current["title_th"],
                    "position": current["sort_order"],
                    "units": extensions,
                }
            )

    plan = ImportPlan(
        catalog_sha256=baseline["sha256"],
        reference=release,
        new_content=new,
        reuse=list(reuse.values()),
        assignments=assignments,
        paths=paths,
    )
    write_json(output / "import-manifest.json", plan.model_dump(mode="json"))
    write_json(
        output / "editorial-evidence.json",
        {
            "license": LICENSE,
            "kanjidic2": metadata,
            "jmdict": release.manifest["dictionary"],
            "translation_method": "AI editorial Thai gloss from the Japanese identity, OpenJLPT target sense and JMdict/KANJIDIC2 evidence",
            "entries": editorial,
            "sentence_spoken_readings": audio_sentences,
        },
    )
    print(
        json.dumps(
            {
                "reference": counts,
                "decisions": {
                    kind: Counter(
                        row["status"]
                        for row in editorial
                        if row["key"].startswith(kind + ":")
                    )
                    for kind in counts
                    if kind != "sentence"
                },
                "units": {path.slug: len(path.units) for path in plan.paths},
                "sentences": len(audio_sentences),
                "plan_sha256": digest(plan.model_dump(mode="json")),
            }
        )
    )


def load_inputs(output=OUTPUT):
    return load_reference(output / "source", DICTIONARIES / "JMdict_e.gz", level=4)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture-current", action="store_true")
    args = parser.parse_args()
    OUTPUT.mkdir(parents=True, exist_ok=True)
    if args.capture_current:
        print(json.dumps(capture(OUTPUT)))
    fetch_sources(OUTPUT / "source", level=4)
    baseline = read_baseline(OUTPUT / "catalog-snapshot.json")
    inventory, release, _ = load_inputs()
    build(OUTPUT, baseline, inventory, release)


if __name__ == "__main__":
    main()
