"""Build a category-only import from the validated, published N5 membership."""

import argparse
import json
from collections import defaultdict
from pathlib import Path

from import_learning_content import ROOT, ImportPlan, digest, read_baseline, write_json

# isort: split
from app.expansion_import import TABLE, row_target

BASE = ROOT / "private/jlpt-n5-import"

# The N5 unit keys and vocabulary ordinals point to the reviewed N5 release.
# The new path titles come from the category architecture, section 4.1.
CATEGORIES = {
    "numbers-and-counting": (
        "ตัวเลขและการนับ",
        [
            (
                "spoken-numbers",
                "อ่านตัวเลขและหลักจำนวน",
                [],
                [
                    57,
                    463,
                    272,
                    274,
                    227,
                    666,
                    282,
                    500,
                    189,
                    296,
                    530,
                    332,
                    590,
                    331,
                    660,
                ],
                [],
            ),
        ],
    ),
    "japanese-counters": (
        "ลักษณนามญี่ปุ่น",
        [
            (
                "general-counters",
                "นับสิ่งของและถามจำนวน",
                [],
                [49, 526, 542, 600, 644, 63, 610, 455, 629, 238],
                [],
            ),
            (
                "duration-counters",
                "นับจำนวนวันและระยะเวลา",
                [],
                [58, 545, 599, 643, 61, 607, 456, 639, 237, 424, 501, 527],
                [],
            ),
        ],
    ),
    "dates-and-time": (
        "วันและเวลา",
        [
            (
                "weekday-calendar",
                "วันในสัปดาห์",
                [],
                [224, 167, 307, 617, 202, 440, 467],
                [175588],
            ),
            (
                "months-and-years",
                "เดือน สัปดาห์ และปี",
                [],
                [254, 333, 650, 255, 334, 651, 245, 195, 652, 118, 271, 574, 575, 577],
                [],
            ),
            (
                "time-of-day",
                "ช่วงเวลาและความถี่",
                [],
                [11, 220, 236, 239, 277, 425, 513, 533, 573, 578, 632, 635, 648],
                [],
            ),
        ],
    ),
    "everyday-objects": (
        "สิ่งของในชีวิตประจำวัน",
        [
            (
                "things-at-home",
                "ของใช้ในบ้าน",
                [],
                [53, 128, 316, 322, 398, 409, 415, 550, 554, 571, 588, 661],
                [],
            ),
            (
                "personal-items",
                "ของใช้ส่วนตัว",
                [],
                [
                    85,
                    149,
                    163,
                    207,
                    208,
                    261,
                    309,
                    319,
                    327,
                    473,
                    515,
                    561,
                    564,
                    568,
                    614,
                ],
                [223306],
            ),
        ],
    ),
    "everyday-vocabulary": (
        "คำศัพท์ในชีวิตประจำวัน",
        [
            (
                "greetings-and-courtesy",
                "ทักทาย ขอบคุณ และขอโทษ",
                [],
                [
                    39,
                    44,
                    56,
                    124,
                    127,
                    204,
                    241,
                    252,
                    257,
                    259,
                    270,
                    320,
                    419,
                    420,
                    422,
                    494,
                ],
                [],
            ),
            (
                "daily-routine",
                "กิจวัตรที่บ้าน",
                [],
                [32, 38, 102, 103, 321, 324, 336, 338, 400, 475, 592, 628],
                [],
            ),
        ],
    ),
    "food-and-drink": (
        "อาหารและเครื่องดื่ม",
        [
            (
                "daily-meals",
                "มื้ออาหารและร้านอาหาร",
                ["食", "水"],
                [
                    12,
                    94,
                    105,
                    111,
                    172,
                    185,
                    191,
                    230,
                    234,
                    249,
                    302,
                    368,
                    369,
                    478,
                    479,
                    517,
                    534,
                    595,
                    633,
                    663,
                ],
                [],
            ),
            (
                "ingredients-and-serving",
                "วัตถุดิบและภาชนะ",
                [],
                [
                    100,
                    106,
                    160,
                    190,
                    205,
                    244,
                    262,
                    268,
                    275,
                    301,
                    370,
                    382,
                    442,
                    465,
                    489,
                    514,
                    539,
                    543,
                    624,
                    658,
                ],
                [],
            ),
        ],
    ),
    "family-and-people": (
        "ครอบครัวและผู้คน",
        [
            (
                "family",
                "สมาชิกในครอบครัวและคำเรียก",
                ["人", "子", "母", "父"],
                [
                    28,
                    29,
                    68,
                    99,
                    104,
                    107,
                    113,
                    114,
                    122,
                    123,
                    125,
                    126,
                    157,
                    161,
                    194,
                    657,
                ],
                [],
            ),
            (
                "people",
                "ผู้คนและการกล่าวถึงอย่างสุภาพ",
                ["女", "男", "友", "名"],
                [
                    27,
                    115,
                    116,
                    119,
                    138,
                    139,
                    141,
                    158,
                    219,
                    247,
                    326,
                    335,
                    439,
                    457,
                    525,
                    602,
                    606,
                    656,
                    671,
                ],
                [],
            ),
        ],
    ),
    "places-and-travel": (
        "สถานที่และการเดินทาง",
        [
            (
                "public-places",
                "สถานที่และจุดสังเกต",
                ["国", "出", "入"],
                [
                    70,
                    91,
                    140,
                    143,
                    201,
                    209,
                    228,
                    229,
                    231,
                    351,
                    380,
                    403,
                    430,
                    531,
                    569,
                    584,
                    598,
                    634,
                ],
                [],
            ),
            (
                "transport",
                "ยานพาหนะและการเดินทาง",
                ["行", "車"],
                [
                    48,
                    135,
                    147,
                    216,
                    284,
                    285,
                    359,
                    379,
                    388,
                    412,
                    438,
                    468,
                    480,
                    496,
                    523,
                    580,
                    659,
                    673,
                ],
                [226648],
            ),
        ],
    ),
    "verbs-and-adjectives": (
        "คำกริยากับคำคุณศัพท์",
        [
            (
                "common-actions",
                "การกระทำและคู่กริยาที่ใช้บ่อย",
                [],
                [
                    1,
                    8,
                    9,
                    38,
                    41,
                    73,
                    83,
                    108,
                    109,
                    145,
                    146,
                    154,
                    170,
                    289,
                    291,
                    360,
                    385,
                    390,
                    391,
                    460,
                ],
                [2312116],
            ),
            (
                "describing",
                "อธิบายขนาด อุณหภูมิ และลักษณะ",
                ["大", "小", "長", "高"],
                [
                    6,
                    18,
                    20,
                    22,
                    23,
                    24,
                    78,
                    96,
                    110,
                    132,
                    171,
                    184,
                    199,
                    330,
                    357,
                    374,
                    394,
                    448,
                    506,
                    522,
                    535,
                    594,
                ],
                [171315],
            ),
            (
                "communication",
                "การฟัง พูด อ่าน และเขียน",
                [],
                [45, 80, 150, 181, 240, 365, 505, 645, 646],
                [227740],
            ),
        ],
    ),
}


def build(output):
    baseline = read_baseline(output / "catalog-snapshot.json")
    tables = baseline["tables"]
    n5 = next(
        p for p in tables["learning_paths"] if (p["kind"], p["slug"]) == ("jlpt", "n5")
    )
    live_categories = {
        p["slug"]: p for p in tables["learning_paths"] if p["kind"] == "category"
    }
    all_memberships = defaultdict(dict)
    for member in tables["learning_path_items"]:
        kind, key = next(
            (k, member[f"{k}_id"]) for k in TABLE if member[f"{k}_id"] is not None
        )
        all_memberships[member["path_id"]][kind, key] = member
    lookup = {
        row_target(kind, row): (kind, row["id"], row)
        for kind, table in TABLE.items()
        for row in tables[table]
    }
    ordered_vocab = {
        row["order"]: (row["text"], row["reading"])
        for row in json.loads((BASE / "reference-inventory.json").read_bytes())
        if row["kind"] == "vocabulary"
    }
    by_sentence = {
        int(row["provenance"]["source_url"].rsplit("/", 1)[-1]): (
            row["text_ja"],
            row["reading"],
        )
        for row in tables["example_sentences"]
        if row["provenance"]
        .get("source_url", "")
        .startswith("https://tatoeba.org/sentences/show/")
    }
    rows, paths = {}, []
    for slug, (title, specs) in CATEGORIES.items():
        path = live_categories.get(slug)
        path_members = all_memberships[path["id"]] if path else {}
        pos = (
            max(
                (
                    u["sort_order"]
                    for u in tables["learning_units"]
                    if path and u["path_id"] == path["id"]
                ),
                default=-1,
            )
            + 1
        )
        taken = set(path_members)
        units = []
        for key, unit_title, glyphs, words, sentences in specs:
            items = []
            identities = [("kanji", glyph, "") for glyph in glyphs]
            identities += [("vocabulary", *ordered_vocab[n]) for n in words if n != 584]
            if 584 in words:
                identities.append(("vocabulary", "街", "まち"))
            identities += [("sentence", *by_sentence[n]) for n in sentences]
            for identity in identities:
                kind, item_id, row = lookup[identity]
                n5_member = all_memberships[n5["id"]][kind, item_id]
                if (kind, item_id) in taken:
                    continue
                taken.add((kind, item_id))
                target = {
                    "kind": kind,
                    "text": identity[1],
                    "reading": row.get("reading", ""),
                }
                rows[identity] = {"target": target, "row_sha256": digest(row)}
                items.append(
                    {
                        "target": target,
                        "required": kind != "sentence",
                        "context_note_th": n5_member["context_note_th"],
                    }
                )
            if items:
                units.append(
                    {
                        "key": key,
                        "title_th": unit_title,
                        "position": pos,
                        "items": items,
                    }
                )
                pos += 1
        paths.append(
            {
                "kind": "category",
                "slug": slug,
                "title_th": title,
                "position": path["sort_order"] if path else len(paths),
                "units": units,
            }
        )
    plan = ImportPlan.model_validate(
        {
            "catalog_sha256": baseline["sha256"],
            "reuse": list(rows.values()),
            "paths": paths,
        }
    )
    write_json(output / "category-reviewed-manifest.json", plan.model_dump(mode="json"))
    print(
        {p.slug: (len(p.units), sum(len(u.items) for u in p.units)) for p in plan.paths}
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default=BASE / "experience", type=Path)
    build(parser.parse_args().output)
