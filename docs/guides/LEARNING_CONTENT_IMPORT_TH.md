# คู่มือนำเข้าเนื้อหาตามหมวดและ JLPT

ทั้ง N4 และ N5 ใช้ `ImportPlan` และ `apply_plan` จาก `backend/app/expansion_import.py` เพื่อตรวจแผนและเพิ่มข้อมูลด้วยตัวเขียนแบบ insert-only ร่วมกับตัวนำเข้าหนังสือ ส่วนที่ 1–5 อธิบายคำสั่งของงาน N5 เดิม รวมถึง `scripts/import_learning_content.py` ซึ่งจำกัดคำสั่ง `apply` ให้ใช้ PostgreSQL ที่ `127.0.0.1` ชื่อ `kanji_test` หรือ `kanji_expansion_dev` ผ่าน `EXPANSION_TEST_DATABASE_URL`

โมเดลแผนและตัวอ่าน OpenJLPT รองรับไฟล์ตรึงรุ่นตั้งแต่ N5 ถึง N1 แผนที่มีเฉพาะหมวดสามารถใช้ `reference: null` และไม่มี `assignments`

สำหรับ N1 ให้รัน `scripts/prepare_jlpt_n1.py --capture-current` ด้วยสภาพแวดล้อม Python เดียวกับ N2 สคริปต์อ่านฐานข้อมูลเพื่อบันทึกแคตตาล็อก และใช้ไฟล์ TSV ใน `content/jlpt-n1/` เพื่อประกอบแผน ตัวเลขเซนส์ของคำศัพท์เริ่มจาก 1 ตามลำดับของเซนส์ JMdict ที่ใช้ได้กับรูปเขียนและคำอ่านนั้น ระบุ `--require-complete` เพื่อตรวจว่ารายการอ้างอิงทุกแถวมีผลพิจารณา ก่อนเข้าสู่ขั้นตอนซ้อมและตรวจการเผยแพร่

หลักฐานการเปิดใช้ N1 อยู่ใน `private/jlpt-n1-import/` โดย `catalog-snapshot.json` เก็บข้อมูลก่อนนำเข้า `restore-rehearsal.json` เก็บผลทดสอบกู้คืนในฐานแยก และ `final-production-activation.json` เก็บรหัสระเบียนที่เผยแพร่ หากต้องพัก N1 ให้ใช้รหัสหน่วยใหม่จากใบผลนั้นปิดเฉพาะเส้นทาง N1 และสามหน่วยที่เพิ่มในหมวดเดิม โดยเก็บรหัสระเบียนและประวัติของผู้เรียนไว้ การเผยแพร่ข้อมูลกับ Storage แยกจากการดีพลอยแอป ดัชนี `frontend/public/assets/japanese-audio-n1-index.json` ใช้ชุดเสียงที่ตรวจแฮชจาก URL สาธารณะแล้ว

## โครงสร้างไฟล์ JLPT

เมื่อต้องทดสอบ N3 หรือ N4 ใหม่ ให้เตรียม PostgreSQL ทดสอบที่ว่างบน `127.0.0.1` แล้วตั้ง `EXPANSION_TEST_DATABASE_URL` ตามส่วนทดสอบด้านล่าง จากนั้นใช้ `scripts/serve_n3_experience.py --initialize` หรือ `scripts/serve_n4_experience.py --initialize` เพื่อสร้างฐานทดสอบจาก snapshot และแผนนำเข้าของระดับนั้น

ไฟล์น้ำหนัก MADLAD เป็นข้อมูลดาวน์โหลดสำหรับการทดลองแปลของ N1 หากต้องใช้ซ้ำ ให้ดาวน์โหลด `model.bin` ลงใน `private/jlpt-n1-import/models/madlad/` แล้วตรวจ SHA-256 กับ `manifest.json` ในโฟลเดอร์เดียวกัน [แหล่งไฟล์ MADLAD](https://huggingface.co/Zoowr/madlad400-3b-mt-ct2-int8/blob/dc87a252892a42d835675f68543d574709d1d8f1/model.bin)

หากต้องรันเครื่องมือช่วยบรรณาธิการ N1 เดิม ให้ติดตั้งเฉพาะชุดที่สคริปต์ใช้ใน Python 3.13 สำหรับ `choose-examples.py` ใช้ `pip install fugashi==1.5.2 unidic-lite==1.0.8` ส่วน `translate-glosses.py` และสคริปต์ที่นำเข้าโมดูลนี้ใช้ `pip install ctranslate2==4.9.2 sentencepiece==0.2.3 numpy==2.5.5` ขั้นตอนแปลในเครื่องต้องวาง `model.bin` ของ M2M-100 ใน `private/jlpt-n1-import/models/m2m100/` โดยสคริปต์ตรวจ SHA-256 กับค่า `PIN` ก่อนโหลดโมเดล [รุ่น M2M-100 ที่ใช้](https://huggingface.co/mydubber-org/m2m100-418M-ct2-int8/tree/71ff251591f41fa743595db5577a144460d77296)

| ขอบเขต | ตำแหน่งและสิ่งที่เก็บ |
| --- | --- |
| ต้นฉบับบรรณาธิการสำหรับระดับใหม่ | `content/jlpt-nX/` เก็บเฉพาะข้อมูลที่ต้องเขียนหรือเลือกเองและเผยแพร่ได้ เช่น ความหมายไทย ประโยคที่ตรวจแล้ว การจัดหน่วย และประกาศสิทธิ์ เก็บคำตัดสินเรื่องเซนส์หรือรูปแปรไว้หนึ่งแห่ง |
| แหล่งที่ตรึงรุ่น | `private/jlpt-nX-import/source/` เก็บสำเนา OpenJLPT ที่ตรวจ SHA-256 ได้ ใช้ไฟล์ JMdict และ KANJIDIC2 กับ sidecar ใน `private/dictionaries/` ร่วมกัน เก็บสำเนาพจนานุกรมรุ่นที่ใช้จริงเมื่อจำเป็นต้องสร้างชุดเดิมซ้ำ |
| ผลสร้างและหลักฐานเผยแพร่ | `private/jlpt-nX-import/` เก็บ snapshot ฐานข้อมูลก่อนนำเข้า manifest รายงานหลักฐาน ผลซ้อม สำเนาที่ผูกกับ SHA-256 ใบอนุมัติ ใบรับผล และแผนกู้คืน บันทึกเสียงและ mapping อยู่ในชุดงานเดียวกัน |
| ไฟล์ที่แอปเปิดใช้ | API อ่านระเบียนที่เผยแพร่จากฐานข้อมูล ฟรอนต์เอนด์อ่านดัชนีเสียงที่สร้างแล้วจาก `frontend/public/assets/` และเล่น MP3 จาก Storage หรือเซิร์ฟเวอร์ทดสอบในเครื่อง |

N4 ใช้ `scripts/prepare_jlpt_n4.py` อ่านไฟล์ต้นฉบับสี่ไฟล์ใน `content/jlpt-n4/`

- `kanji-th.txt` และ `vocabulary-th.txt` เก็บความหมายไทย และระบุเลขแถวพร้อมรูปเขียนเพื่อยืนยันว่าคำแปลตรงกับไฟล์อ้างอิง
- `sentences.txt` เก็บประโยคแต่งใหม่ คำแปลไทย คำอ่านสำหรับแสดงผล คำอ่านสำหรับตรวจเสียง และเลขแถวคำศัพท์ที่เชื่อมกับหน่วย ตัวเตรียมเสียงใช้คำอ่านจากรายงานหลักฐานที่สร้างจากไฟล์นี้
- `topics.txt` เก็บการเลือกคำศัพท์ตามหัวข้อ ตัวสร้างแผนใช้จัดกลุ่มและสร้างรายการในหน่วย JLPT และหมวดเดิม
- `NOTICE.md` เก็บเครดิตและเงื่อนไขสิทธิ์ของชุดข้อมูลที่เรียบเรียง ส่วนตัวตรวจไฟล์อ้างอิงตรวจ `NOTICE.md` ของ OpenJLPT แยกต่างหากใน `source/`

N5 ใช้ต้นฉบับเทียบเคียงกันใน `private/jlpt-n5-import/current/` ได้แก่ `kanji-th.txt`, `vocabulary-th.txt`, `reviewed-examples.txt` และ `unit-topics.txt` เก็บตัวสร้าง `build_reviewed.py`, ตัวตรวจพจนานุกรม `read_evidence.py`, ตัวเลือกเซนส์ `select_senses.py` และหลักฐานสิทธิ์ของ Tatoeba ร่วมกับชุดนี้ ไฟล์ต้นฉบับใน N5 ใช้รูปแบบเดิมเพื่อสร้างชุดที่ได้รับอนุมัติซ้ำได้ งานเพิ่มหมวดและสถานะการเรียน revision `0004` อยู่ใน `private/jlpt-n5-import/experience/` พร้อมแผนและหลักฐานอนุมัติอีกชุด

แผน N5 ที่ใช้เผยแพร่คือ `current/reviewed-manifest.json` คู่กับสำเนาที่ได้รับอนุมัติ ส่วน `import-manifest.json` ที่อยู่เหนือ `current/` เป็นแผนร่างสำหรับการตรวจครั้งแรก สำหรับ N4 ตัวสร้างเขียนแผนนำเข้า `import-manifest.json` และหลักฐาน `editorial-evidence.json` จากต้นฉบับโดยตรง ผลซ้อมในเครื่องอยู่ใน `rehearsal.json` และ `production-preflight.json` บันทึกขอบเขตสำหรับขออนุมัติ

เก็บ snapshot ณ เวลาก่อนนำเข้า สำเนา manifest ที่ได้รับอนุมัติ ใบรับผล และไฟล์เสียงที่เผยแพร่จริงตามแฮช แม้ไฟล์เหล่านี้เกิดจากการสร้างอัตโนมัติ ส่วนรายงานชั่วคราวที่ถอดข้อมูลจาก CSV ให้สร้างเมื่อต้องใช้

สำหรับ N3–N1 ให้เพิ่มรายการไฟล์พร้อม SHA-256 ในตัวอ่านอ้างอิงเดิมตามระดับ เก็บต้นฉบับตามบทบาทในตาราง แล้วสร้าง `ImportPlan` ผ่านตัวตรวจและตัวนำเข้าชุดเดียวกัน เก็บผลสร้างเพื่อใช้ซ้อมและตรวจ release ที่ตรงกับแฮช หากต้องเก็บผลตรวจด้วยคน ให้แยกจากรายงานที่รันซ้ำได้และเก็บร่วมกับหลักฐานของชุดนั้น

## 1. เตรียมและตรวจสอบข้อมูลอ้างอิง

รันจาก root โครงการใน PowerShell

```powershell
$python = '.\.venv\Scripts\python.exe'
$importer = 'scripts/import_learning_content.py'
& $python $importer fetch
& $python $importer capture-current
& $python $importer prepare
```

- `fetch` ตรวจ SHA-256 ของไฟล์ CSV, JSON, `NOTICE.md` และ `LICENSE` ที่ commit `0d1d3410bec90bd4098a7c72de820543cb4f707c` และใช้ไฟล์เดิมเมื่อตรง hash [OpenJLPT snapshot](https://github.com/evanclan/OpenJLPT/tree/0d1d3410bec90bd4098a7c72de820543cb4f707c)
- `capture-current` ใช้การเชื่อมต่ออ่านของ runtime ใน transaction แบบ `REPEATABLE READ, READ ONLY` เก็บเฉพาะตารางเนื้อหา ตรวจนับจาก snapshot โดยไม่แตะตารางบัญชี ใช้ `--output private/<โฟลเดอร์ใหม่>` ก่อนชื่อคำสั่งเมื่อเปลี่ยน baseline และเก็บไฟล์ baseline ไว้ในพื้นที่ private
- `prepare` ต้องมี `private/dictionaries/JMdict_e.gz` และ sidecar `.source.json` ที่ผ่าน checksum ตัวตรวจเทียบ `re_restr`, `re_nokanji`, `stagk` และ `stagr` รุ่นพจนานุกรมและ hash ถูกบันทึกใน release manifest หากต้องระบุไฟล์อื่นให้ส่ง `--jmdict <path>` ก่อนชื่อคำสั่ง การทบทวนรูปเขียนและคำอ่านใช้แหล่งที่มาของแต่ละคู่ [เงื่อนไข EDRDG](https://www.edrdg.org/edrdg/licence.html)

## 2. อ่านผลและตัดสินใจทีละรายการ

| ไฟล์ใน `private/jlpt-n5-import/` | ใช้ตรวจอะไร |
| --- | --- |
| `reference-inventory.json` | ทุกรายการใน reference พร้อม upstream key, คำอ่าน, รูปแปร, senses, ตัวชี้ไปยังแหล่งประโยค และลำดับเดิม |
| `canonical-mappings.json` | ผลเทียบ canonical, แถวที่ตรง, แถวที่อาจตรงแบบรูปแปร, รูปเขียนเดียวแต่ต่างคำอ่าน, provenance, fingerprint และข้อที่ต้องตรวจ |
| `new-and-unresolved.json` | คิวเพิ่มระเบียนหรือพิจารณารูปแปร |
| `validation-and-conflicts.json` และ `editorial-review.csv` | ผลรวม เหตุที่ติดค้าง และช่องบันทึกผลตรวจ หาก CSV มีผลตรวจในคอลัมน์บรรณาธิการ การรันซ้ำจะเขียน `editorial-review.regenerated.csv` ให้เทียบก่อนรวม |
| `unit-proposals.json` และ `category-proposals.json` | ข้อเสนอหน่วยและหมวดจากการเลือกด้วยมือ คิวที่ยังไม่ได้จัดหมวด และ prerequisites เชิงบรรณาธิการ |
| `audio-coverage.json` | ผลค้นหา index เดิมด้วยชนิด ข้อความ คำอ่าน และขอบเขตการใช้ พร้อมประมาณพื้นที่จากขนาด MP3 เดิม |
| `import-manifest.json` และ `approval-template.json` | แผนร่างและแบบฟอร์มอนุมัติ แถวที่มีความหมายไทยหรือใช้เสียงได้ในคลังเดิมยังต้องผ่านการตรวจสำหรับบริบทของเส้นทางใหม่ |

ตรวจการสะกด NFC และคีย์ `(written_form, reading)` โดย normalize คาตาคานะเป็นฮิรางานะเฉพาะด้านคำอ่าน ให้บรรณาธิการเลือกความหมายและตรวจคำพ้องเสียง คำอ่านอื่น และรูปเขียนตามบริบท เมื่อสองรายการอ้างอิงชี้ไป lexical identity เดียวกัน ให้บันทึกคำตัดสินและเลือก assignment ที่จะใช้กับ canonical target หนึ่งรายการต่อ release/level ตัวชี้อ้างอิงทั้งสองยังอยู่ใน inventory ไม่มีการนับซ้ำเป็นเนื้อหาใหม่

บันทึกเซนส์ที่เลือก แหล่งคำอ่าน ความหมายไทย ประโยค และสิทธิ์ก่อนเพิ่ม `new_content` แหล่งประโยคจาก Tatoeba ต้องตรวจเครดิตของประโยคและคำแปลตาม ID และหลักฐานจริง รวมถึงสิทธิ์ก่อนคัดข้อความ ประโยคจากหนังสือเดิมทั้งห้ารายการให้ตรวจสิทธิ์ใช้ซ้ำในเส้นทางใหม่และความเกี่ยวข้องกับหน่วยก่อนเพิ่ม ระดับ JLPT ในไฟล์เป็นระบบอ้างอิงเพื่อเตรียมสอบ [OpenJLPT NOTICE](https://github.com/evanclan/OpenJLPT/blob/0d1d3410bec90bd4098a7c72de820543cb4f707c/NOTICE.md) · [JLPT FAQ](https://jlpt.jp/sp/e/faq/index.html)

## 3. ซ้อมแผนและบันทึกการอนุมัติ

คัดลอก `import-manifest.json` เป็น `reviewed-manifest.json` แล้วแก้ในสำเนา ให้แผนเหลือเฉพาะระเบียน การจัดระดับ หน่วย และ membership ที่บรรณาธิการอนุมัติ ใช้ `reuse` พร้อม canonical fingerprint สำหรับระเบียนเดิม ใช้ `new_content` พร้อมข้อมูลและเครดิตที่ตรวจแล้วสำหรับระเบียนใหม่ เลือกตำแหน่งหน่วยที่ว่างในเส้นทางเดิม และจัด membership ทุกตัวไว้ในหน่วย `needs_review` แม้หมวดแม่จะเปิดอยู่แล้ว

ตั้ง `EXPANSION_TEST_DATABASE_URL` ให้ชี้ PostgreSQL สำหรับทดสอบที่ว่างและฟังเฉพาะ loopback แล้วรัน

```powershell
$folder = 'private/jlpt-n5-import'
$plan = "$folder/reviewed-manifest.json"
& $python $importer dry-run --manifest $plan
$hash = (Get-Content "$folder/dry-run-results.json" -Raw | ConvertFrom-Json).plan_sha256
```

`dry-run` สร้าง schema ใน transaction บนฐานทดสอบว่าง ใส่ snapshot ต้นฉบับ ซ้อมแผนสองครั้ง เปรียบเทียบ public paths และข้อมูลเดิม แล้ว rollback ทั้ง DDL และข้อมูล ตรวจว่าตารางใน `public` ว่างอีกครั้ง `dry-run-<sha>.json` เป็นหลักฐานของแต่ละแผน ส่วน `dry-run-results.json` ชี้ผลซ้อมล่าสุด

ผู้อนุมัติที่ได้รับมอบหมายต้องจัดทำ `approval.json` แยกจาก template โดยระบุ `plan_sha256` ให้ตรงกับผลซ้อม, `reviewer`, `decision_reference` ที่อ้างกลับไปใบตรวจเนื้อหา/สิทธิ์ได้ และ `approved: true` ระบุ hash เดียวกันอย่างชัดเจนใน CLI หากแก้แผนต้องซ้อมและขออนุมัติใหม่

```powershell
& $python $importer seal --manifest $plan --approval "$folder/approval.json" --approve-sha256 $hash
```

`seal` ตรวจหลักฐานและเขียนไฟล์ manifest/decision ลงพื้นที่ private ส่วน `apply` เป็นคำสั่งเดียวที่ commit และต้องมีการอนุมัติอย่างชัดเจนสำหรับการนำเข้าจริง ตั้ง DSN ใหม่ให้เป็นของฐาน staging ภายในเครื่อง แล้วเลือกใส่ `--bootstrap-empty` เฉพาะครั้งแรกบนฐานว่างที่ต้องสร้างสำเนาคลังจาก snapshot

```powershell
& $python $importer apply `
  --manifest "$folder/approved-$hash.manifest.json" `
  --approval "$folder/approved-$hash.decision.json" `
  --approve-sha256 $hash --bootstrap-empty
```

การรันซ้ำกับ staging revision `0003` ที่เตรียมไว้แล้วให้ตัด `--bootstrap-empty` ออก แผนใช้ natural keys, foreign keys, advisory lock และ transaction เดียว ข้อมูลที่มีอยู่และตรงกันจะถูกข้าม หากค่าขัดกัน งานทั้งก้อน rollback ให้ตรวจ conflict และซ้อมแผนใหม่ก่อนดำเนินการต่อ

## 4. เกณฑ์ก่อนเผยแพร่ในเฟสถัดไป

1. ปิดข้อค้างเรื่องความหมายไทย เซนส์ รูปแปร คำอ่าน ประโยค สิทธิ์ แหล่งอ้างอิง และการตรวจเสียงตามขอบเขต release
2. ตรวจหน่วยที่จะเปิดจริง สรุปตัวหาร OpenJLPT แยกจากจำนวนรายการพร้อมเรียน และทดสอบ Guided Learning, Full Lesson, หมวด, การกรอง JLPT, ข้อมูล private และ 30 บทเดิมบน staging
3. ขออนุมัติการเผยแพร่แยกต่างหาก รวมถึงการใช้ revision `0003` บน production หากยังอยู่ที่ `0002` เตรียม backup และแผนย้อนสถานะก่อนใช้ deployment workflow ที่ได้รับอนุญาต
4. ใช้ publication transaction ที่ผ่าน review กับชุดแถวที่อนุมัติเท่านั้น ตรวจ mapping กับ release/level และสิทธิ์ของ target ก่อนสลับ visibility แล้วตรวจ public API หลังเผยแพร่ คงแถวบทเดิมและประวัติผู้เรียนไว้ Pipeline ในคู่มือนี้จบที่ staging แบบ private

## 5. ทดสอบบัญชีและการขยายหมวด N5 ในเครื่อง

`prepare_n5_categories.py` ใช้ snapshot คลัง revision `0003` และระเบียนที่เผยแพร่ใน N5 เพื่อสร้างแผนเฉพาะการเพิ่มหน่วยและการจัดหมวด `serve_n5_experience.py --initialize` รับเฉพาะฐาน PostgreSQL ว่างชื่อ `kanji_expansion_dev` ที่ `127.0.0.1` ใช้แผนและ snapshot ใน `private/jlpt-n5-import/experience/` จากนั้นเปิด API ทดสอบที่ `127.0.0.1:8184` ใช้คำสั่งเดิมโดยตัด `--initialize` เมื่อเปิดฐานที่เตรียมแล้ว

เปิดหน้าเว็บด้วย Vite ที่ `127.0.0.1:5179` ตั้ง `VITE_API_URL=http://127.0.0.1:8184` และ `N5_LOCAL_API=8184` ใน shell ของ frontend เพื่อทดสอบไฟล์เสียงที่สร้างในเครื่อง การลงชื่อเข้าใช้ใช้การตั้งค่า Supabase Auth ที่มีอยู่ การบันทึกตำแหน่ง รายการที่เรียนแล้ว และคำตอบเกิดขึ้นใน PostgreSQL แยกของเครื่อง

การเปิดใช้จริงต้องอนุมัติร่วมกันสำหรับ revision `0004` แผนเพิ่มหมวดที่ผ่านการซ้อม อัปโหลดเสียงชุดที่ผ่านเกณฑ์ แล้วดีพลอยแอป ตรวจ revision และสำรองข้อมูลตามขอบเขตก่อนเริ่ม ใช้ SHA-256 ของแผนที่ซ้อมจริงในใบอนุมัติ และยืนยันสิทธิ์เจ้าของบัญชีกับเลขบทเดิมหลังเปิดใช้ หากต้องพักชุดใหม่หลังเริ่มเก็บผลการเรียน ให้ปิดการเข้าถึงชุดใหม่โดยเก็บตารางความคืบหน้าและประวัติไว้
