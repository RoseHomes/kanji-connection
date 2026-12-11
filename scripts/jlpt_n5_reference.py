"""Pinned OpenJLPT inventory and editorial evidence for the N5 rehearsal."""

import csv
import gzip
import hashlib
import io
import json
import re
from collections import Counter, defaultdict
from urllib.request import urlopen
from xml.etree import ElementTree

from app.content_revision import digest
from app.expansion_import import (
    ReferenceRelease,
    Target,
    index_catalog,
    kana,
    nfc,
    pair,
)

VERSION = "0d1d3410bec90bd4098a7c72de820543cb4f707c"
REPO = "https://github.com/evanclan/OpenJLPT"
RAW = f"https://raw.githubusercontent.com/evanclan/OpenJLPT/{VERSION}"
FILES = {
    "kanji-n5.csv": (
        "data/csv/kanji-n5.csv",
        "d1d20aed0512e368314efe7d5d8e217984f9681b9ab6dd137c081d627c3d7d57",
    ),
    "vocab-n5.csv": (
        "data/csv/vocab-n5.csv",
        "ea82df093658fa35f24fd53073ce9a0a07765f50314bce04debf45b278ebfcd3",
    ),
    "vocab-n5.json": (
        "data/json/vocab/n5.json",
        "cbb221c9a3a92108fcd02fb088d9afacc70bc8c96570d5730425de0a49dad5f3",
    ),
    "NOTICE.md": (
        "NOTICE.md",
        "a2e6f45517bb1a1c047628991832244916888a4ced3aa26adeafb89705588557",
    ),
    "LICENSE": (
        "LICENSE",
        "28a9529c7d0bb4dc51f4bf5c116a3d16ef247a052f7591466768ddf563fd1cf5",
    ),
}


def sha256(raw):
    return hashlib.sha256(raw).hexdigest()


N4_FILES = {
    "kanji-n4.csv": (
        "data/csv/kanji-n4.csv",
        "2ffea76270ae4181cf78fd6c960b686ce4d3047d0bd57069fe4620e0bd8a1fc5",
    ),
    "vocab-n4.csv": (
        "data/csv/vocab-n4.csv",
        "2e8fe87d271afec8626a4083b268dd9289b5a4be0f5e243a630710ef84d27916",
    ),
    "vocab-n4.json": (
        "data/json/vocab/n4.json",
        "b38512a6dc1e06a3615f377b3e58184c4a85b6f769c2e3f58f2a4ef0e1810927",
    ),
    **{name: FILES[name] for name in ("NOTICE.md", "LICENSE")},
}
N3_FILES = {
    "kanji-n3.csv": (
        "data/csv/kanji-n3.csv",
        "d63c9fc57b06fad9c77e6a9e606eddb2c5eaac11c252d654a4e47ca32fde2575",
    ),
    "vocab-n3.csv": (
        "data/csv/vocab-n3.csv",
        "46ba72fbc08c193f207648e4eea9a7879afb3b2638d74c4f5edd773c867892ba",
    ),
    "vocab-n3.json": (
        "data/json/vocab/n3.json",
        "17ca6bcbba9d212c3c9d38c38cecc2adef0fd8718cb7157bb48dd9d3a1724948",
    ),
    **{name: FILES[name] for name in ("NOTICE.md", "LICENSE")},
}
N2_FILES = {
    "kanji-n2.csv": (
        "data/csv/kanji-n2.csv",
        "26d35bbe223f5858494eb727376cc6b0840c1f1982df93b20998d97db208d6e6",
    ),
    "vocab-n2.csv": (
        "data/csv/vocab-n2.csv",
        "898840fe7f7c5c9e8975a0738380a1b86d762d038403b724dc2ece09d737fd30",
    ),
    "vocab-n2.json": (
        "data/json/vocab/n2.json",
        "4c7053d1b61f71ca4004252cafdf89439c65531900e7bab6c53078802acf3c5b",
    ),
    **{name: FILES[name] for name in ("NOTICE.md", "LICENSE")},
}
N1_FILES = {
    "kanji-n1.csv": (
        "data/csv/kanji-n1.csv",
        "a662d88ea06752d1924aa1825edbfc2ffb611452766f58ae7a94fb1dfc02bec3",
    ),
    "vocab-n1.csv": (
        "data/csv/vocab-n1.csv",
        "6eff6ba068a3951c29f9296a50016dee6c39060d43a13ad33a1e136f2928d35b",
    ),
    "vocab-n1.json": (
        "data/json/vocab/n1.json",
        "09325eb676ec26044e9019afb5ddd460a394a0d8cb51b0b34d30d03124c131ff",
    ),
    **{name: FILES[name] for name in ("NOTICE.md", "LICENSE")},
}
SOURCES = {1: N1_FILES, 2: N2_FILES, 3: N3_FILES, 4: N4_FILES, 5: FILES}
N3_SOURCE_CONSTRUCTION = "https://www.kyozai.jpf.go.jp/kyozai/material/BMA00001/ja/render.do"
# Phrase forms are checked against their lexical stems. The associated entry
# supplies evidence for the stem, and does not identify the entire phrase.
N2_PHRASES = {
    "一段と": ("1164690", "一段", "いちだん", "even more"),
    "おげんきで": ("1260720", "元気", "げんき", "healthy"),
    "おまちください": ("1410590", "待つ", "まつ", "to wait"),
    "ごぞんじですか": ("1593570", "ご存じ", "ごぞんじ", "knowing"),
    "しいんと": ("1631970", "しいん", "しいん", "silently (as the grave)"),
    "やたらに": ("1537780", "やたら", "やたら", "indiscriminately"),
}
N2_OTHER_READINGS = {
    "あちらこちら": ("あちこち", "あちこち"),
    "ずうっと": ("ずっと", "ずっと"),
    "そうっと": ("そっと", "そっと"),
    "ぴたり": ("ぴったり", "ぴったり"),
    "リポート": ("レポート", "れぽーと"),
}
N1_DICTIONARY_CORRECTIONS = {
    "嫋か": ("1566110", "しなやか", "しなやか"),
    "其れ共": ("1007010", "それとも", "それとも"),
    "中腹": ("1425430", "中っ腹", "ちゅうっぱら"),
    "何々": ("1188630", "どれどれ", "どれどれ"),
}
N1_ADVERB_STEMS = {
    "煌々と": ("1569020", "煌々", "こうこう", "と"),
    "矢鱈に": ("1537780", "矢鱈", "やたら", "に"),
}
N1_CANONICAL_VARIANTS = {
    "ウェートレス": ("1025690", "ウエートレス", "うえーとれす"),
    "タイヤ": ("1076120", "タイア", "たいあ"),
    "レクリエーション": ("1144860", "レクリェーション", "れくりぇーしょん"),
}


def n3_reviewed_forms(text, reading, lexeme):
    """Return attested spelling and inflection links used in the N3 editorial review."""
    kana_forms = set(lexeme.get("kana_forms", ()))
    pos = {p for sense in lexeme["senses"] for p in sense["pos"]}
    forms = set()
    if text in ("あっ", "あんまり", "いえ", "じゃあ", "明後日"):
        forms.update((r, r) for r in kana_forms - {reading})
    if text == "コンピューター" and "こんぴゅーた" in kana_forms:
        forms.add(("コンピュータ", "こんぴゅーた"))
    if text in ("挨拶", "怪我", "喧嘩", "コピー", "びっくり") and (
        reading in kana_forms and any("aux. verb suru" in p for p in pos)
    ):
        form = text if text == "コピー" else reading
        forms.add((form + "する", reading + "する"))
    if text == "ゆっくり" and reading in kana_forms and any("the 'to' particle" in p for p in pos):
        forms.add(("ゆっくりと", "ゆっくりと"))
    return forms


def fetch_sources(folder, level=5):
    folder.mkdir(parents=True, exist_ok=True)
    for name, (location, checksum) in SOURCES[level].items():
        path = folder / name
        if path.exists():
            verify_file(path, checksum)
            continue
        with urlopen(f"{RAW}/{location}", timeout=20) as response:
            data = response.read()
        if sha256(data) != checksum:
            raise ValueError(f"Pinned checksum differs for {name}")
        path.write_bytes(data)


def verify_file(path, checksum):
    data = path.read_bytes()
    if sha256(data) != checksum:
        raise ValueError(f"Source checksum differs for {path.name}")
    return data


def list_field(value):
    return list(dict.fromkeys(nfc(item) for item in value.split(";") if item.strip()))


def read_csv(data, required, level=5):
    reader = csv.DictReader(
        io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True
    )
    if (
        not reader.fieldnames
        or len(set(reader.fieldnames)) != len(reader.fieldnames)
        or not set(required) <= set(reader.fieldnames)
    ):
        raise ValueError("Unexpected or duplicate CSV header")
    for number, row in enumerate(reader, 1):
        if None in row or any(v is None for v in row.values()) or row["level"] != f"N{level}":
            raise ValueError(f"Invalid N{level} reference row {number}")
        yield number, row


def dictionary_evidence(path, wanted, *, details=False):
    metadata = json.loads(path.with_name(path.name + ".source.json").read_bytes())
    raw = verify_file(path, metadata["sha256"])
    result = {}
    with gzip.GzipFile(fileobj=io.BytesIO(raw)) as xml:
        for event, node in ElementTree.iterparse(xml, events=("start", "end")):
            if event == "start" and node.tag == "JMdict":
                root = node
            if event != "end" or node.tag != "entry":
                continue
            key = node.findtext("ent_seq")
            if key in wanted:
                forms = [nfc(x.text) for x in node.findall("k_ele/keb")]
                pairs = set()
                kana_forms = set()
                for reading in node.findall("r_ele"):
                    value = kana(reading.findtext("reb"))
                    restricted = [nfc(r.text) for r in reading.findall("re_restr")]
                    if reading.find("re_nokanji") is not None or not forms:
                        pairs.add((value, value))
                        kana_forms.add(value)
                    else:
                        pairs.update((form, value) for form in restricted or forms)
                        if not restricted:
                            kana_forms.add(value)
                result[key] = {
                    "pairs": sorted(pairs),
                    "kana_forms": sorted(kana_forms),
                    "senses": [
                        {
                            "written_restrictions": [
                                nfc(x.text) for x in s.findall("stagk")
                            ],
                            "reading_restrictions": [
                                kana(x.text) for x in s.findall("stagr")
                            ],
                            "pos": [x.text for x in s.findall("pos")],
                            "gloss_en": [
                                x.text
                                for x in s.findall("gloss")
                                if x.get(
                                    "{http://www.w3.org/XML/1998/namespace}lang", "eng"
                                )
                                == "eng"
                            ],
                        }
                        for s in node.findall("sense")
                    ],
                }
                if details:
                    active_pos = []
                    for sense, evidence in zip(node.findall("sense"), result[key]["senses"], strict=True):
                        active_pos = evidence["pos"] or active_pos
                        evidence["pos"] = active_pos
                        evidence.update({
                            tag: [label.text for label in sense.findall(tag)]
                            for tag in ("field", "misc", "dial", "s_inf")
                        })
            root.remove(node)
    return result, {
        "url": metadata["url"],
        "sha256": metadata["sha256"],
        "license": "CC BY-SA 4.0",
    }


def load_reference(folder, jmdict, level=5):
    files = SOURCES[level]
    raw = {name: verify_file(folder / name, sha) for name, (_, sha) in files.items()}
    kanji_file, vocab_file = f"kanji-n{level}.csv", f"vocab-n{level}.csv"
    json_rows = json.loads(raw[f"vocab-n{level}.json"])
    examples = {item["id"]: item for item in json_rows}
    vocab = list(
        read_csv(
            raw[vocab_file],
            (
                "id",
                "word",
                "reading",
                "level",
                "jmdict_id",
                "other_forms",
                "example_ja",
                "pos",
            ),
            level,
        )
    )
    wanted = {r["jmdict_id"] for _, r in vocab if r["jmdict_id"]}
    if level == 1:
        wanted.update(v[0] for v in N1_DICTIONARY_CORRECTIONS.values())
        wanted.update(v[0] for v in N1_ADVERB_STEMS.values())
    if level == 2:
        wanted.update(phrase[0] for phrase in N2_PHRASES.values())
        wanted.add("2088750")
    dictionary, dictionary_source = dictionary_evidence(jmdict, wanted, details=level == 1)
    inventory = []
    for order, row in read_csv(
        raw[kanji_file],
        ("character", "level", "onyomi", "kunyomi", "freq", "strokes"),
        level,
    ):
        text = nfc(row["character"])
        Target(kind="kanji", text=text)
        inventory.append(
            {
                "key": f"kanji:{text}",
                "kind": "kanji",
                "text": text,
                "level": level,
                "order": order,
                "file": kanji_file,
                "strokes": int(row["strokes"]),
                "frequency": int(row["freq"]) if row["freq"] else None,
                "readings": {
                    "on": list_field(row["onyomi"]),
                    "kun": list_field(row["kunyomi"]),
                },
                "reference_gloss_en": list_field(row["meanings"]),
            }
        )
    for order, row in vocab:
        text, reading = nfc(row["word"]), kana(row["reading"])
        Target(kind="vocabulary", text=text, reading=reading)
        if not re.fullmatch(r"[a-f0-9]{10}", row["id"]):
            raise ValueError("Invalid or missing upstream vocabulary ID")
        parallel = examples.get(row["id"])
        if not parallel or (
            nfc(parallel["word"]),
            kana(parallel["reading"]),
            parallel["level"],
        ) != (text, reading, f"N{level}"):
            raise ValueError("CSV and JSON vocabulary identities differ")
        dictionary_id = row["jmdict_id"] or None
        lexeme = dictionary.get(dictionary_id, {"pairs": [], "senses": []})
        kana_form = level in (1, 2, 3, 4) and kana(text) == reading and reading in lexeme.get("kana_forms", ())
        stem = reading.removesuffix("する")
        verbal_noun = (
            level in (2, 3, 4) and stem != reading and kana(text) == reading
            and stem in lexeme.get("kana_forms", ())
            and any("aux. verb suru" in p for s in lexeme["senses"] for p in s["pos"])
        )
        construction = (
            level == 3 and text == reading == "よると" and dictionary_id == "1168660"
            and ("依る", "よる") in lexeme["pairs"]
            and any("to be based on" in s["gloss_en"] for s in lexeme["senses"])
        )
        confirmed = (text, reading) in lexeme["pairs"] or kana_form or verbal_noun or construction
        # Reading restrictions govern possible pairs. A written alternative from the
        # CSV alone is retained for review but does not authorize an alias import.
        aliases = (
            [
                {"text": w, "reading": r}
                for w, r in lexeme["pairs"]
                if (w, r) != (text, reading) and (
                    level in (1, 5) or r == reading or text == w
                )
            ]
            if confirmed
            else []
        )
        # This reviewed kana variant is the existing N5 canonical spelling.
        if (level == 4 and text == "皆" and dictionary_id == "1202150"
                and (text, "みんな") in lexeme["pairs"] and "みんな" in lexeme["kana_forms"]):
            aliases.append({"text": "みんな", "reading": "みんな"})
        if level == 3 and confirmed:
            reviewed = n3_reviewed_forms(text, reading, lexeme)
            if construction:
                reviewed.add(("によると", "によると"))
            existing = {(a["text"], a["reading"]) for a in aliases}
            aliases.extend({"text": w, "reading": r} for w, r in sorted(reviewed - existing))
        senses = [
            s
            for s in lexeme["senses"]
            if (not s["written_restrictions"] or text in s["written_restrictions"]
                or (kana_form and any(
                    (form, reading) in lexeme["pairs"] for form in s["written_restrictions"]
                )))
            and (not s["reading_restrictions"] or reading in s["reading_restrictions"])
        ]
        sentence_refs = [
            {"tatoeba_id": e.get("tatoeba_id"), "has_furigana": bool(e.get("furigana"))}
            for e in parallel.get("examples", [])
        ]
        if row["example_ja"] and not any(
            e["ja"] == row["example_ja"] for e in parallel.get("examples", [])
        ):
            raise ValueError("CSV and JSON sentence evidence differ")
        inventory.append(
            {
                "key": f"vocabulary:{row['id']}",
                "kind": "vocabulary",
                "text": text,
                "reading": reading,
                "level": level,
                "order": order,
                "file": vocab_file,
                "dictionary_id": dictionary_id,
                "dictionary_pair_verified": confirmed,
                "source_other_forms": list_field(row["other_forms"]),
                "pos": list_field(row["pos"]),
                "aliases": aliases,
                "dictionary_senses": senses,
                "reference_gloss_en": list_field(row["meanings"]),
                "example_candidates": sentence_refs,
            }
        )
        if level in (1, 2, 3, 4):
            inventory[-1]["dictionary_match"] = (
                "suru derivation" if verbal_noun else "kana spelling" if kana_form
                else "exact restricted pair" if confirmed else "unresolved"
            )
        if level == 1 and confirmed:
            aliases.extend(
                alias for sound in lexeme.get("kana_forms", ())
                if (alias := {"text": sound, "reading": sound}) not in aliases
                and (text, reading) != (sound, sound)
            )
            if text in N1_CANONICAL_VARIANTS:
                number, form, sound = N1_CANONICAL_VARIANTS[text]
                if dictionary_id != number:
                    raise ValueError(f"N1 loanword dictionary identity changed: {text}")
                alternate = {"text": form, "reading": sound}
                if alternate not in aliases:
                    aliases.append(alternate)
                inventory[-1].update(
                    canonical_form=form, canonical_reading=sound,
                    dictionary_match="verified loanword; retained published spelling and reading variant",
                )
        if construction:
            inventory[-1]["dictionary_match"] = "attested construction from JMdict 1168660"
            inventory[-1]["external_evidence"] = N3_SOURCE_CONSTRUCTION
        if level == 2 and not confirmed:
            review = inventory[-1]
            if text in N2_PHRASES:
                stem_id, stem_form, stem_reading, gloss = N2_PHRASES[text]
                stem = dictionary[stem_id]
                valid_form = (
                    (stem_form, stem_reading) in stem["pairs"]
                    or stem_form == stem_reading and stem_reading in stem["kana_forms"]
                )
                phrase_senses = [sense for sense in stem["senses"] if gloss in sense["gloss_en"]]
                if not valid_form or not phrase_senses:
                    raise ValueError(f"N2 phrase evidence changed for {text}")
                review.update(
                    source_dictionary_id=dictionary_id, dictionary_id=None,
                    dictionary_pair_verified=True, dictionary_senses=phrase_senses,
                    dictionary_match=f"reviewed phrase built on JMdict {stem_id}: {stem_form}",
                )
            elif text == reading == "いっていらっしゃい":
                stem = dictionary["2088750"]
                if ("行ってらっしゃい", "いってらっしゃい") not in stem["pairs"]:
                    raise ValueError("N2 farewell variant evidence changed")
                review.update(
                    dictionary_pair_verified=True, dictionary_senses=stem["senses"],
                    dictionary_match="uncontracted farewell formula, JMdict 2088750",
                    aliases=[{"text": "いってらっしゃい", "reading": "いってらっしゃい"}],
                )
        if level == 2 and confirmed:
            other = N2_OTHER_READINGS.get(text)
            if other:
                other_form, other_reading = other
                if other not in lexeme["pairs"] and (
                    kana(other_form) != other_reading or other_reading not in lexeme["kana_forms"]
                ):
                    raise ValueError(f"Reviewed alternative missing for {text}")
                aliases.append({"text": other_form, "reading": other_reading})
            if text == reading == "よる" and dictionary_id == "1168660":
                aliases.append({"text": "によると", "reading": "によると"})
        if level == 1 and not confirmed:
            review = inventory[-1]
            if text in N1_DICTIONARY_CORRECTIONS:
                number, form, sound = N1_DICTIONARY_CORRECTIONS[text]
                source = dictionary[number]
                if reading != sound or not (
                    (form, sound) in source["pairs"] or form == sound and sound in source["kana_forms"]
                ):
                    raise ValueError(f"Reviewed N1 form no longer attested: {form}/{sound}")
                applicable = [
                    sense for sense in source["senses"]
                    if (not sense["written_restrictions"] or form in sense["written_restrictions"])
                    and (not sense["reading_restrictions"] or sound in sense["reading_restrictions"])
                ]
                review.update(
                    dictionary_id=number, dictionary_pair_verified=True, dictionary_senses=applicable,
                    dictionary_match="corrected written form",
                    canonical_form=form, aliases=[{"text": form, "reading": sound}],
                )
            elif text in N1_ADVERB_STEMS:
                number, form, sound, ending = N1_ADVERB_STEMS[text]
                source = dictionary[number]
                if (form, sound) not in source["pairs"] or (text, reading) != (form + ending, sound + ending):
                    raise ValueError(f"Reviewed N1 adverb no longer attested: {text}/{reading}")
                review.update(
                    dictionary_pair_verified=True, dictionary_senses=source["senses"],
                    dictionary_match=f"adverbial phrase built on JMdict {number}: {form} + {ending}",
                    aliases=[{"text": reading, "reading": reading}],
                )
    counts = Counter(row["kind"] for row in inventory)
    if (
        (level == 5 and counts != {"kanji": 84, "vocabulary": 674})
        or (level == 3 and counts != {"kanji": 387, "vocabulary": 1659})
        or (level == 2 and counts != {"kanji": 398, "vocabulary": 1778})
        or (level == 1 and counts != {"kanji": 1345, "vocabulary": 3070})
        or len(examples) != len(vocab)
        or len(json_rows) != len(vocab)
    ):
        raise ValueError(f"Pinned N{level} inventory count differs: {counts}")
    if len({r["key"] for r in inventory}) != len(inventory) or len(
        {pair(r["kind"], r["text"], r.get("reading", "")) for r in inventory}
    ) != len(inventory):
        raise ValueError("Duplicate normalized reference identity")
    manifest = {
        "counts": {f"N{level}": dict(counts)},
        "inventory_sha256": digest(inventory),
        "sources": {
            name: {"url": f"{RAW}/{location}", "sha256": sha}
            for name, (location, sha) in files.items()
        },
        "dictionary": dictionary_source,
    }
    release = ReferenceRelease(
        source_key="openjlpt" if level == 5 else f"openjlpt-n{level}",
        version=VERSION,
        source_url=f"{REPO}/tree/{VERSION}",
        license="CC BY-SA 4.0",
        attribution="OpenJLPT · Jonathan Waller (Tanos) · JMdict/KANJIDIC2 (EDRDG) · Tatoeba (candidate references only)",
        evidence=f"{RAW}/NOTICE.md",
        manifest=manifest,
        manifest_sha256=digest(manifest),
    )
    return inventory, release, examples


def target_from_catalog(kind, row):
    text = row.get("character") or row.get("written_form") or row["text_ja"]
    return {"kind": kind, "text": text, "reading": row.get("reading", "")}


def published(kind, row):
    return (
        row.get("review_status" if kind == "kanji" else "status") == "published"
        and row.get("access_tier") == "free"
    )


def audit_matches(inventory, tables, examples):
    lookup = index_catalog(tables)
    reference_siblings = defaultdict(list)
    for item in inventory:
        if item.get("dictionary_id"):
            reference_siblings[item["dictionary_id"]].append(item["key"])
    by_form, by_reading, by_dict = (
        defaultdict(list),
        defaultdict(list),
        defaultdict(list),
    )
    for item in tables["vocabularies"]:
        by_form[nfc(item["written_form"])].append(item)
        by_reading[kana(item["reading"])].append(item)
        if owner := item["provenance"].get("jmdict_id"):
            by_dict[str(owner)].append(item)
    places = {
        r["id"]: r["slug"]
        for r in tables["lessons"]
        if published("vocabulary", r) and r["catalog_visible"]
    }
    lesson_matches = defaultdict(set)
    for name, kind, key in (
        ("lesson_kanjis", "kanji", "kanji_id"),
        ("lesson_vocabularies", "vocabulary", "vocabulary_id"),
    ):
        for place in tables[name]:
            if place["lesson_id"] in places:
                lesson_matches[(kind, place[key])].add(places[place["lesson_id"]])
    reviewed_sentences = []
    for section in tables["lesson_sections"]:
        if section["lesson_id"] in places and published("vocabulary", section):
            for block_index, block in enumerate(section["blocks"]):
                for index, example in enumerate(block.get("sentences", [])):
                    reviewed_sentences.append(
                        {
                            "chapter": places[section["lesson_id"]],
                            "position": section["position"],
                            "pointer": f"/blocks/{block_index}/sentences/{index}",
                            **example,
                        }
                    )
    result = []
    for ref in inventory:
        kind, text, reading = ref["kind"], ref["text"], ref.get("reading", "")
        identity = pair(kind, text, reading)
        exact = lookup.get(identity, [])
        alias, alternate, homophones = {}, {}, []
        blockers = []
        siblings = [
            key
            for key in reference_siblings.get(ref.get("dictionary_id"), [])
            if key != ref["key"]
        ]
        if siblings:
            blockers.append("reference_jmdict_shared_identity")
        if kind == "vocabulary":
            candidates = [(a["text"], a["reading"]) for a in ref["aliases"]]
            candidates.extend((form, reading) for form in ref["source_other_forms"])
            for form, pronunciation in candidates:
                if pair(kind, form, pronunciation) != identity:
                    alias.update(
                        (r["id"], r)
                        for r in lookup.get(pair(kind, form, pronunciation), [])
                    )
            if ref["dictionary_id"]:
                alias.update(
                    (r["id"], r)
                    for r in by_dict[ref["dictionary_id"]]
                    if r not in exact
                )
            alternate = {r["id"]: r for r in by_form[text] if r not in exact}
            homophones = [
                r["written_form"]
                for r in by_reading[reading]
                if r["written_form"] != text
            ]
            if not ref["dictionary_pair_verified"]:
                blockers.append("dictionary_pair_unverified")
            if len(ref["dictionary_senses"]) > 1:
                blockers.append("sense_selection")
            if ref["example_candidates"]:
                blockers.append("source_sentence_attribution_and_translation")
        row = exact[0] if len(exact) == 1 else None
        if len(exact) > 1:
            outcome = "conflict"
            blockers.append("normalized_canonical_collision")
        elif row:
            outcome = "reuse_published" if published(kind, row) else "reuse_restricted"
            if outcome == "reuse_restricted":
                blockers.append("canonical_visibility")
        elif alias or alternate:
            outcome = "unresolved_variant"
            blockers.append("variant_or_reading_review")
        else:
            outcome = "new_candidate"
        if not row or not re.search(r"[ก-๛]", row["meaning_th"] or ""):
            blockers.append("thai_meaning_not_confirmed")
        if not row:
            blockers.append("new_or_variant_license_review")
        # Only exact complete sentences are recognized here. Earlier prose
        # fragments and substring matches are not a Thai gloss or a linked example.
        source_examples = {
            nfc(e["ja"])
            for e in examples.get(ref["key"].split(":", 1)[1], {}).get("examples", [])
        }
        attested = [
            {"chapter": e["chapter"], "pointer": e["pointer"], "text": e["text"]}
            for e in reviewed_sentences
            if nfc(e["text"]) in source_examples
        ]
        catalog_sentences = [
            s["id"]
            for s in tables.get("example_sentences", [])
            if nfc(s["text_ja"]) in source_examples and published("vocabulary", s)
        ]
        if not attested and not catalog_sentences:
            blockers.append("reviewed_example_missing")
        result.append(
            {
                "key": ref["key"],
                "kind": kind,
                "text": text,
                "reading": reading,
                "classification": outcome,
                "canonical": target_from_catalog(kind, row) if row else None,
                "canonical_id": row["id"] if row else None,
                "canonical_sha256": digest(row) if row else None,
                "other_reference_keys_with_same_dictionary_id": siblings,
                "existing_meaning_th": row["meaning_th"] if row else None,
                "source_lesson_slugs": sorted(lesson_matches[(kind, row["id"])])
                if row
                else [],
                "exact_candidates": [target_from_catalog(kind, r) for r in exact],
                "variant_candidates": [
                    target_from_catalog(kind, r) for r in alias.values()
                ],
                "alternate_reading_candidates": [
                    target_from_catalog(kind, r) for r in alternate.values()
                ],
                "homophones_not_used_for_matching": sorted(set(homophones)),
                "approved_book_sentence_exact_matches": attested,
                "catalog_sentence_exact_matches": catalog_sentences,
                "review_flags": blockers,
                "publication_ready": False,
            }
        )
    return result, reviewed_sentences
