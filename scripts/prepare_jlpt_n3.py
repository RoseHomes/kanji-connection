"""Build the N3 plan and evidence from pinned sources and the editorial files."""

import argparse
import json
from collections import Counter, defaultdict

from import_learning_content import ROOT, capture
from jlpt_n5_reference import fetch_sources, load_reference, published
from prepare_jlpt_n4 import JMDICT, KANJIDIC, credit, meanings, read_kanjidic, split_words
from prepare_jlpt_n5 import read_baseline, write_json

# isort: split
from app.content_revision import digest
from app.expansion_import import ImportPlan, Target, index_catalog, kana, pair
from app.learning_paths import SCOPE_MEANING_PREFIX

OUTPUT = ROOT / "private/jlpt-n3-import"
EDITORIAL = ROOT / "content/jlpt-n3"
DICTIONARIES = ROOT / "private/dictionaries"
# Standard written forms, a context-complete expression, and one canonical spelling.
VARIANTS = {
    300: ("川", "かわ"),
    1082: ("出", "で"),
    1120: ("銅貨", "どうか"),
    1225: ("値", "ね"),
    1613: ("によると", "によると"),
}
# Different readings, constructions, or meanings with a shared JMdict entry.
DISTINCT = {
    2, 18, 25, 37, 38, 51, 54, 231, 232, 272, 468, 485, 528, 563, 575, 576,
    692, 988, 990, 1068, 1069, 1108, 1162, 1218, 1255, 1311, 1332,
    1342, 1393, 1499, 1542, 1543, 1544, 1567, 1583,
}
NOTES = {
    2: "ใช้ 挨拶する เมื่อเป็นคำกริยา",
    18: "夜が明ける คือฟ้าสาง ส่วน ドアを開ける คือเปิดประตู",
    37: "ใช้เมื่อทำให้ตัวตนหรือสิ่งที่ซ่อนอยู่ปรากฏ เช่น 姿を現す",
    38: "ใช้เมื่อแสดงความคิดหรือความรู้สึกผ่านคำพูด ท่าทาง หรือสัญลักษณ์ เช่น 感謝を表す",
    51: "เป็นรูปภาษาพูดของ あまり เมื่อใช้กับคำปฏิเสธจะแปลว่าไม่ค่อย",
    231: "ใช้กับการแลกหรือเปลี่ยนจากสิ่งหนึ่งไปเป็นอีกสิ่ง เช่น 円をドルに換える",
    232: "ใช้กับการเปลี่ยนสิ่งที่ทำหน้าที่อยู่ เช่น 電池を替える",
    254: "陰 คือด้านที่หลบแสง ส่วน 影 คือเงาหรือรูปเงาที่เห็น",
    272: "硬い มักบอกความแข็งทางกายภาพ เช่น โลหะ ส่วน 堅い มักใช้กับความมั่นคงหรือแข็งแรง",
    300: "รายการอ้างอิงใช้รูป 河 ซึ่งอ่าน かわ เช่นเดียวกับ 川",
    528: "工場（こうば）มักใช้กับโรงงานหรือเวิร์กช็อป ส่วน こうじょう เป็นอีกคำอ่านที่ใช้ทั่วไป",
    575: "こんにち ใช้ได้ในภาษาเขียนหรือเมื่อหมายถึงยุคปัจจุบัน ส่วน きょう ใช้ทั่วไปเมื่อหมายถึงวันนี้",
    576: "พบทั้ง コンピューター และ コンピュータ ความยาวของเสียงท้ายต่างกัน",
    988: "玉 ใช้กับของกลม ส่วน 弾 ที่อ่าน たま เหมือนกันใช้กับกระสุน",
    990: "ในความหมายว่ากระสุน ใช้รูป 弾（たま）",
    1068: "勤め เน้นงานหรือการทำงาน ส่วน 務め เน้นหน้าที่ที่รับผิดชอบ",
    1069: "務め ใช้เมื่อพูดถึงหน้าที่ที่ต้องรับผิดชอบ",
    1082: "ใช้รูป 出 เพื่อให้เห็นว่าเป็นคำนาม เช่น 水の出が悪い",
    1120: "รูปเขียน 銅貨 ระบุความหมายว่าเหรียญทองแดง",
    1162: "留める ใช้เช่น ボタンを留める ส่วน 止める มักใช้เมื่อทำให้การเคลื่อนไหวหรือกิจกรรมหยุด",
    1218: "ชื่อประเทศมีคำอ่านทั้ง にっぽん และ にほん",
    1225: "ใช้รูป 値 เพื่อแยกจากคำลงท้ายประโยค ね",
    1255: "日は昇る ใช้เมื่อดวงอาทิตย์ขึ้น ส่วน 山に登る หมายถึงปีนเขา",
    1312: "ความหมายนี้เป็นคำยืมจาก bun และอ้างถึงทรงผม ส่วน バン ที่หมายถึงรถตู้เป็นอีกคำหนึ่ง",
    1311: "張る ใช้กับการขึงให้ตึง เช่น ロープを張る ส่วน 貼る ใช้กับการแปะติดพื้นผิว",
    1342: "独り เน้นว่าลำพัง ส่วน 一人 ใช้บอกจำนวนหนึ่งคนได้ด้วย",
    1393: "船 ใช้ทั่วไป ส่วน 舟 มักใช้หมายถึงเรือลำเล็ก",
    1499: "みょうごにち เป็นคำอ่านทางการของ 明後日 ในการสนทนาทั่วไปมักอ่าน あさって",
    1542: "ใช้รูป 基 เมื่อต้องการเน้นหลักหรือฐาน",
    1543: "元 ใช้เช่น 元の場所 ซึ่งหมายถึงที่เดิม",
    1544: "素 ใช้เมื่อหมายถึงสิ่งตั้งต้น เช่น スープの素",
    1567: "คำนี้มักเขียนคำอ่านว่า いう และมักออกเสียงเป็น ゆう ในภาษาพูด",
    1613: "วางหลังแหล่งข้อมูล เช่น 案内によると ตามประกาศ",
}
GLOSS_OVERRIDES = {220, 850, 1042}


def load_inputs():
    fetch_sources(OUTPUT / "source", level=3)
    return load_reference(OUTPUT / "source", DICTIONARIES / "JMdict_e.gz", level=3)


def target_for(row, variant=None):
    text, reading = variant or (row["text"], row.get("reading", ""))
    return Target(kind=row["kind"], text=text, reading=reading)


def catalog_target(kind, row):
    return Target(
        kind=kind, text=row.get("character") or row.get("written_form") or row["text_ja"],
        reading=row.get("reading", ""),
    )


def grammatical_group(row):
    pos = row["pos"]
    if any(part.startswith("v") and part not in ("vs", "vt", "vi") for part in pos):
        return "actions", "การกระทำและการเปลี่ยนแปลง"
    if any(part.startswith(("adj", "adv")) or part in ("conj", "int", "exp") for part in pos):
        return "expressions", "การบรรยายและสำนวน"
    return "concepts", "สิ่งต่าง ๆ และแนวคิด"


def assemble_paths(tables, glyphs, words, placements, reused, sentence_rows):
    themes, assigned = [], set()
    for number, line in enumerate((EDITORIAL / "topics.txt").read_text(encoding="utf-8").splitlines(), 1):
        title, category, orders = line.split("|")
        group = [words[int(order)] for order in orders.split()]
        keys = {row["key"] for row in group}
        if assigned & keys or len(keys) != len(group):
            raise ValueError(f"Repeated topical word in {title}")
        assigned.update(keys)
        themes.append((f"theme-{number:02d}", title, category, group))
    other = defaultdict(list)
    for row in words.values():
        if row["key"] not in assigned:
            other[grammatical_group(row)].append(row)
    themes.extend((key, title, "", group) for (key, title), group in other.items())
    in_order = [row for _, _, _, group in themes for row in group if row["key"] in placements]
    by_word = defaultdict(list)
    for glyph in glyphs:
        if glyph["key"] not in placements:
            continue
        match = next(
            (row["key"] for row in in_order if glyph["text"] in placements[row["key"]]["target"].text), None
        )
        by_word[match].append(glyph)
    units, categories = [], defaultdict(list)
    for key, title, category, group in themes:
        group = [row for row in group if row["key"] in placements]
        for part, chunk in enumerate(split_words(group), 1):
            kanji = [glyph for row in chunk for glyph in by_word[row["key"]]]
            items = [placements[row["key"]] for row in kanji + chunk]
            units.append({
                "key": f"{key}-{part:02d}", "title_th": f"{title} ({part})",
                "position": len(units), "items": items + [
                    sentence for row in chunk for sentence in sentence_rows[row["order"]]
                ],
                "intro_th": "อ่านคันจิและคำศัพท์ N3 ตามชุดอ้างอิง OpenJLPT แล้วฝึกจำรูปเขียน คำอ่าน และความหมาย",
            })
            if category:
                categories[category].append((units[-1], chunk))
    for part, chunk in enumerate(split_words(by_word[None], size=12), 1):
        units.append({
            "key": f"kanji-{part:02d}", "title_th": f"คันจิในคำประสม ({part})",
            "intro_th": "จำความหมายของคันจิและสังเกตคำอ่านเมื่ออยู่ในคำประสม",
            "position": len(units), "items": [placements[row["key"]] for row in chunk],
        })
    paths = [{"kind": "jlpt", "slug": "n3", "title_th": "JLPT N3", "level": 3, "position": 2, "units": units}]
    for slug, groups in categories.items():
        path = next(path for path in tables["learning_paths"] if path["kind"] == "category" and path["slug"] == slug)
        position = max(row["sort_order"] for row in tables["learning_units"] if row["path_id"] == path["id"]) + 1
        additions = []
        for unit, words_in_unit in groups:
            items = [
                placements[row["key"]] for row in words_in_unit
                if row["key"] not in reused and row["order"] not in GLOSS_OVERRIDES
            ]
            if len(items) >= 5:
                additions.append({
                    **unit, "key": f"n3-{unit['key']}", "title_th": f"{unit['title_th']} · N3",
                    "intro_th": "ฝึกคำศัพท์ตามหัวข้อ ระดับ N3",
                    "position": position + len(additions), "items": items,
                })
        if additions:
            paths.append({
                "kind": "category", "slug": slug, "title_th": path["title_th"],
                "position": path["sort_order"], "units": additions,
            })
    return paths


def build(baseline, inventory, release):
    tables = baseline["tables"]
    lookup = index_catalog(tables)
    glyphs = [row for row in inventory if row["kind"] == "kanji"]
    words = {row["order"]: row for row in inventory if row["kind"] == "vocabulary"}
    kanji_th = meanings("kanji-th.txt", glyphs, editorial=EDITORIAL)
    vocab_th = meanings("vocabulary-th.txt", words.values(), editorial=EDITORIAL)
    kanjidic, provenance = read_kanjidic(DICTIONARIES / "kanjidic2.xml.gz", {r["text"] for r in glyphs})
    reference_targets = {
        target_for(row, VARIANTS.get(row["order"]) if row["kind"] == "vocabulary" else None).identity()
        for row in inventory
    }
    new, reused, assignments, placements, decisions = [], {}, [], {}, []
    for row in inventory:
        kind, order, key = row["kind"], row["order"], row["key"]
        is_kanji = kind == "kanji"
        thai = (kanji_th if is_kanji else vocab_th)[order]
        target = target_for(row, None if is_kanji else VARIANTS.get(order))
        identity = target.identity()
        note = "" if is_kanji else NOTES.get(order, "")
        decision = {"reference": row, "thai_ai": thai, "canonical": target.model_dump()}
        decisions.append(decision)
        if is_kanji:
            facts = kanjidic[row["text"]]
            readings = {
                group: list({kana(value): value for value in values if kana(value) in set(map(kana, facts["readings"][group]))}.values())
                for group, values in row["readings"].items()
            }
            if row["strokes"] not in facts["strokes"] or not any(readings.values()):
                raise ValueError(f"Disputed KANJIDIC2 evidence for {target.text}")
            citation = f"KANJIDIC2 {target.text}; SHA-256 {provenance['sha256']}"
            decision.update(kanjidic2=facts, confirmed_readings=readings)
            values = {"strokes": row["strokes"], "readings": readings}
        else:
            if not row["dictionary_pair_verified"] or not row["dictionary_senses"]:
                raise ValueError(f"Unreviewed dictionary pair {row['text']}")
            aliases = {
                pair(kind, alias["text"], alias["reading"])
                for alias in row["aliases"]
            }
            if order in VARIANTS and identity not in aliases:
                raise ValueError(f"Variant lacks dictionary evidence for {row['text']}")
            citation = f"JMdict {row['dictionary_id']}; {row['dictionary_match']}"
            if row.get("external_evidence"):
                citation += f"; {row['external_evidence']}"
            if order in VARIANTS:
                citation += f"; {row['text']} → {target.text}"
            distinct = []
            for alias in sorted((aliases - {identity}) & (reference_targets | lookup.keys())):
                if order not in DISTINCT and not lookup[identity]:
                    raise ValueError(f"Undecided canonical alias for {target.text}: {alias[1:]}")
                if order in DISTINCT:
                    distinct.append(Target(kind=kind, text=alias[1], reading=alias[2]))
            values = {"dictionary_id": row["dictionary_id"], "distinct_from": distinct}
        matches = lookup[identity]
        if len(matches) > 1 or (matches and not published(kind, matches[0])):
            raise ValueError(f"Canonical item is ambiguous or private: {target.key()}")
        if matches:
            canonical = matches[0]
            target = catalog_target(kind, canonical)
            reused[key] = {"target": target, "row_sha256": digest(canonical)}
            decision.update(status="reused", canonical_id=canonical["id"], canonical_th=canonical["meaning_th"])
            if is_kanji and canonical["meaning_th"] != thai or not is_kanji and order in GLOSS_OVERRIDES:
                note = f"{SCOPE_MEANING_PREFIX}{thai}" + (f" · {note}" if note else "")
        else:
            new.append({
                "target": target, "meaning_th": thai, "usage_notes": note,
                "credit": credit(KANJIDIC if is_kanji else JMDICT, citation + "; คำแปลไทยเรียบเรียงจากหลักฐานด้วย AI"),
                **values,
            })
            decision["status"] = "new"
            note = ""
        evidence = citation + (f"; {NOTES[order]}" if not is_kanji and order in NOTES else "")
        assignments.append({
            "reference_key": key, "target": target,
            "method": "exact" if identity == target_for(row).identity() else "reviewed_variant",
            "evidence": evidence,
        })
        placements[key] = {"target": target, "context_note_th": note}
    sentence_rows, spoken = defaultdict(list), {}
    for line in (EDITORIAL / "sentences.txt").read_text(encoding="utf-8").splitlines():
        order, text, reading, pronunciation, thai, *inflection = line.split("|")
        word = words[int(order)]
        anchor = placements[word["key"]]["target"].text
        if (inflection or [anchor])[0] not in text:
            raise ValueError(f"Example lacks anchor {anchor}: {text}")
        target = Target(kind="sentence", text=text, reading=reading)
        new.append({
            "target": target, "meaning_th": thai,
            "credit": credit(release.source_url, f"ประโยคแต่งสำหรับสอน {anchor} · {word['key']}", original=True),
        })
        sentence_rows[int(order)].append({"target": target, "required": False})
        spoken[text] = pronunciation
    paths = assemble_paths(tables, glyphs, words, placements, reused, sentence_rows)
    plan = ImportPlan(
        catalog_sha256=baseline["sha256"], reference=release, new_content=new,
        reuse=list(reused.values()), assignments=assignments, paths=paths,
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
