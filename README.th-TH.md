# Academic Research Skills สำหรับ Agentic AI

**Academic Research Skills for Agentic AI: วิจัย → เขียนบทความ → ตรวจสอบโดยผู้ทรงคุณวุฒิ → แก้ไขปรับปรุง → จัดรูปแบบพร้อมส่งตีพิมพ์**

[![Version](https://img.shields.io/badge/version-v3.25.1-blue)](https://github.com/vnot-programming/academic-research-skills-agents/releases/tag/v3.25.1)
[![DOI](https://img.shields.io/badge/DOI-10.5281%2Fzenodo.25231733-blue)](https://doi.org/10.5281/zenodo.25231733)
[![License: CC BY-NC 4.0](https://img.shields.io/badge/license-CC%20BY--NC%204.0-lightgrey)](https://creativecommons.org/licenses/by-nc/4.0/)
[![Sponsor](https://img.shields.io/badge/support-Saweria-orange)](https://saweria.co/vnot01)

> **หมายเหตุ Fork:** ดูแลและพัฒนาต่อที่ [vnot-programming/academic-research-skills-agents](https://github.com/vnot-programming/academic-research-skills-agents) (fork จาก [Imbad0202/academic-research-skills](https://github.com/Imbad0202/academic-research-skills), สัญญาอนุญาต CC BY-NC 4.0) โดยเพิ่มเติมส่วนขยาย **Scopus Search API (`scripts/scopus_client.py`)**, สกิล **ค้นหาวารสารเป้าหมายในฐานข้อมูล Scopus (`academic-journal-finder`) + Stdio MCP Server (`scripts/scopus_journal_finder_mcp.py`)** และแผนการเชื่อมต่อฐานข้อมูล Web of Science, ERIC, IEEE และ PubMed สนับสนุนโปรเจกต์ได้ที่ [Saweria](https://saweria.co/vnot01)

**คำสำคัญ:** `academic-research`, `agentic-ai`, `literature-review`, `systematic-review`, `peer-review`, `scopus`, `journal-finder`, `web-of-science`, `pubmed`, `ieee`, `eric`, `scholarly-publishing`

[English](README.md) | [简体中文版](README.zh-CN.md) | [繁體中文版](README.zh-TW.md) | [日本語版](README.ja-JP.md) | [한국어](README.ko-KR.md) | [Español](README.es-ES.md) | [Português](README.pt-BR.md) | [Bahasa Indonesia](README.id-ID.md)

ชุดสกิลวิจัยทางวิชาการแบบครบวงจรสำหรับ Agentic AI (Claude Code, Antigravity IDE และแพลตฟอร์มที่รองรับ) ครอบคลุมทุกขั้นตอนตั้งแต่การตั้งคำถามวิจัย การทบทวนวรรณกรรม การเขียนบทความ การจำลองการประเมินโดยผู้ทรงคุณวุฒิ ไปจนถึงการคัดเลือกวารสารเป้าหมายที่อยู่ในฐานข้อมูล Scopus

**ติดตั้งใน 30 วินาที** (Claude Code CLI / VS Code / JetBrains, v3.7.0+):

```text
/plugin marketplace add Imbad0202/academic-research-skills
/plugin install academic-research-skills
```

จากนั้นลองเรียกใช้ `/ars-plan` เพื่อวางโครงสร้างบทความผ่านบทสนทนาแบบโสกราตีส หรือดูรายละเอียดการติดตั้งแบบ symlink, Antigravity IDE และการตั้งค่า MCP Server ในหัวข้อ [การติดตั้งอย่างรวดเร็ว](#การติดตั้งอย่างรวดเร็ว)

> **AI คือผู้ช่วยนักบิน (Copilot) ไม่ใช่นักบินหลักของคุณ** ระบบสามารถช่วยร่างเนื้อหาหรือทั้งบทความในโหมด `full` ได้ แต่การตัดสินใจทั้งหมดยังคงเป็นของคุณ และไปป์ไลน์จะหยุดรอการยืนยันในทุกขั้นตอน ระบบช่วยจัดการงานที่ต้องใช้เวลาสูง (ค้นหาเอกสารอ้างอิง จัดรูปแบบการอ้างอิง ตรวจสอบข้อมูลและตรรกะ) เพื่อให้คุณทุ่มเทให้กับส่วนที่ต้องใช้ความคิดเชิงวิชาการอย่างแท้จริง ได้แก่ การกำหนดโจทย์วิจัย การเลือกระเบียบวิธี การตีความผล และข้อโต้แย้งหลัก ผู้เขียนคือตัวคุณและคุณเป็นผู้รับผิดชอบต่อทุกข้อกล่าวอ้างในต้นฉบับ
>
> เครื่องมือนี้ไม่ใช่ *humanizer* สำหรับปกปิดการใช้ AI แต่ถูกออกแบบเพื่อยกระดับคุณภาพงานเขียนทางวิชาการ *Style Calibration* เรียนรู้สำนวนจากผลงานเดิมของคุณ และ *Writing Quality Check* ช่วยตรวจจับรูปแบบประโยคที่ดูไม่เป็นธรรมชาติ เป้าหมายคือคุณภาพทางวิชาการ ไม่ใช่การหลบเลี่ยง

### ทำไมต้องเน้นการทำงานร่วมกับมนุษย์ (*Human-in-the-Loop*) แทนระบบอัตโนมัติเต็มรูปแบบ?

- **Lu et al. (2026, *Nature* 651:914–919)** พัฒนา **The AI Scientist** ซึ่งเป็นระบบวิจัย AI อัตโนมัติเต็มรูปแบบชุดแรกที่ผ่านการประเมินแบบปิดบังชื่อในเวิร์กช็อป ICLR 2025 แต่ได้ชี้ให้เห็นข้อจำกัดเชิงโครงสร้างของระบบไร้การกำกับดูแล ได้แก่ บั๊กในการทดลอง ผลลัพธ์หลอน (hallucination) การสร้างระเบียบวิธีขึ้นเอง *frame-lock* และการอ้างอิงเอกสารที่ไม่มีอยู่จริง
- **ARS** ออกแบบบนหลักการว่า **นักวิจัยมนุษย์ที่ทำงานร่วมกับ AI สามารถหลีกเลี่ยงความผิดพลาดเหล่านี้ได้ดีกว่าการทำงานแยกกัน** ด่านตรวจสอบความถูกต้อง Stage 2.5 และ Stage 4.5 ใช้รายการตรวจสอบเชิงบังคับ 7 รูปแบบ ([`academic-pipeline/references/ai_research_failure_modes.md`](academic-pipeline/references/ai_research_failure_modes.md)) ร่วมกับการตรวจสอบการอ้างอิงแบบกำหนดแน่นอนข้าม 4 ดัชนี (v3.11) และการตรวจสอบความสอดคล้องของข้ออ้างอิง (*L3 claim-faithfulness audit*, `ARS_CLAIM_AUDIT=1`)
- งานวิจัยของ **Zhao et al. (2026)**, **Ren et al. (2026)**, **Gartenberg et al. (2026)**, **Wang, Li et al. (2026)** และ **King & Worthington (2026)** เป็นหลักฐานอ้างอิงในการออกแบบให้มนุษย์เป็นผู้ตรวจสอบและตัดสินใจหลักในทุกด่าน

---

## สถาปัตยกรรมและไปป์ไลน์

**👉 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)** — ภาพรวมสถาปัตยกรรม 10 ขั้นตอน: แผนภาพการทำงาน ตารางบทบาทเอเจนต์ในแต่ละด่าน การไหลของข้อมูล ด่านควบคุมคุณภาพ และรายการโหมดทั้งหมด

## การติดตั้งอย่างรวดเร็ว

**ความต้องการเบื้องต้น**

- [Claude Code](https://docs.claude.com/en/docs/claude-code/setup) หรือ **Antigravity IDE** (มีชุดคอนฟิกในโฟลเดอร์ `tools/Antigravity/`)
- `ANTHROPIC_API_KEY` (สำหรับ Claude Code) หรือโมเดลที่เชื่อมต่อใน IDE ของคุณ
- *ตัวเลือกเสริม:* Pandoc สำหรับไฟล์ DOCX และ `tectonic` / `xelatex` สำหรับไฟล์ PDF LaTeX มาตรฐาน APA 7.0 (หากใช้เฉพาะ Markdown ไม่จำเป็นต้องติดตั้ง) บทความที่มีตัวอักษร CJK ต้องติดตั้ง [ฟอนต์ CJK](docs/SETUP.md) สำหรับการสร้าง PDF
- *ตัวเลือกเสริม (Python 3.9+):* ใช้สำหรับ *write-scope guard*, ไคลเอนต์ Scopus API (`scripts/scopus_client.py`) และ **Academic Journal Finder CLI & Stdio MCP Server** (`scripts/scopus_journal_finder.py` และ `scripts/scopus_journal_finder_mcp.py` ซึ่งใช้เฉพาะ Python Standard Library โดยไม่พึ่งพาแพ็กเกจภายนอก)

> **ต้องการทราบว่ามาตรการควบคุมใดทำงานในช่องทางการติดตั้งของคุณ?** ดูตารางสรุปได้ที่ [docs/CONTROL_AVAILABILITY.md](docs/CONTROL_AVAILABILITY.md)

**การติดตั้งแบบ Symlink (จาก Fork นี้):**

```bash
git clone https://github.com/vnot-programming/academic-research-skills-agents.git ~/academic-research-skills

# ติดตั้งสกิลทั้ง 6 ตัว (สำหรับ .claude/skills/ หรือ ~/.agents/skills/)
mkdir -p ~/.agents/skills
for s in academic-deep-research academic-paper academic-paper-reviewer academic-pipeline academic-sr-screener academic-journal-finder; do
  ln -sfn ~/academic-research-skills/$s ~/.agents/skills/$s
done
```

**การตั้งค่า Stdio MCP Server (`academic-journal-finder`):**

เพิ่มการตั้งค่าด้านล่างในไฟล์ `mcp_config.json` (ดูตัวอย่างใน [tools/Antigravity/mcp_config.example.json](tools/Antigravity/mcp_config.example.json)):

```json
{
  "mcpServers": {
    "academic-journal-finder": {
      "command": "python3",
      "args": [
        "/path/to/academic-research-skills/scripts/scopus_journal_finder_mcp.py"
      ],
      "env": {
        "SCOPUS_API_KEY": "",
        "SCOPUS_SJR_CSV": ""
      }
    }
  }
}
```

**เอกสารอ้างอิงเพิ่มเติม:**
- **👉 [docs/SETUP.md](docs/SETUP.md)** — คู่มือการติดตั้งฉบับสมบูรณ์ (6 วิธี, API keys, Pandoc/tectonic, และการตรวจสอบข้ามโมเดล `ARS_CROSS_MODEL`)
- **👉 [docs/DATA_FLOWS.md](docs/DATA_FLOWS.md)** — รายละเอียดข้อมูลที่ส่งออกนอกเครื่อง แคชในเครื่อง และวิธีปิดแต่ละช่องทาง
- **👉 [docs/RISK_REGISTER.md](docs/RISK_REGISTER.md)** — ทะเบียนความเสี่ยงและมาตรการควบคุมที่มีอยู่
- **👉 [docs/PERFORMANCE.md](docs/PERFORMANCE.md)** — ประมาณการโทเคนและค่าใช้จ่ายในแต่ละโหมด

---

## ภาพรวมความสามารถหลัก

- **Deep Research (`academic-deep-research`)** — ทีมวิจัย 13 เอเจนต์ รองรับโหมดโสกราตีส การทบทวนวรรณกรรมอย่างเป็นระบบตามแนวทาง PRISMA การตรวจจับเจตนา และการตรวจสอบเอกสารผ่าน Semantic Scholar / OpenAlex / Crossref / Scopus API (`scripts/scopus_client.py`)
- **Academic Paper (`academic-paper`)** — ระบบเขียนบทความ 12 เอเจนต์ พร้อม *Style Calibration*, *Writing Quality Check*, การแปลงเป็น LaTeX/DOCX/PDF, การตรวจสอบการอ้างอิง, *revision coach*, *AI disclosure* และ *rebuttal audit*
- **Academic Paper Reviewer (`academic-paper-reviewer`)** — คณะผู้ทรงคุณวุฒิจำลอง 7 เอเจนต์ (*Journal-Fit Reviewer* + ผู้ประเมิน 3 คนตามสาขา + *Devil's Advocate*) ประเมินตามเกณฑ์ที่มีหลักฐานอ้างอิงจากต้นฉบับ พร้อม *R&R Traceability Matrix*
- **Academic Pipeline (`academic-pipeline`)** — ตัวประสานงาน 10 ขั้นตอน พร้อมจุดยืนยันโดยผู้ใช้ ด่านตรวจสอบความถูกต้องบังคับ (Stage 2.5 และ 4.5), *Material Passport*, `repro_lock` และ *Experiment Provenance Intake*
- **SR-Screener (`academic-sr-screener`)** — ระบบคัดกรองบทความตามโปรโตคอลด้วย AI ผู้ประเมินแบบปิดบัง 2 ตัว + ผู้ตัดสินคนที่ 3 รหัสเหตุผลการคัดออกที่มีลำดับชัดเจน สถิติ PRISMA 2020 การส่งออกไฟล์ RIS สำหรับ EndNote/Zotero และไฟล์ `literature_corpus[]`
- **Academic Journal Finder (`academic-journal-finder`) + Stdio MCP Server** *(ส่วนขยายของ fork `vnot-programming`)* — ค้นหาและประเมินวารสารเป้าหมายในฐานข้อมูล Scopus ด้วยกลไกแบบไฮบริด (**OpenAlex Works→Sources**, **DOAJ Public API**, ตัวเลือกเสริม **Elsevier Scopus Serial Title API** และ **ไฟล์ CSV ของ SCImago/Scopus**) ผสานด่านตรวจสอบหน้าเว็บสำนักพิมพ์แบบเรียลไทม์ เพื่อสร้างตารางเปรียบเทียบ 6 คอลัมน์โดยไม่แต่งตัวเลขขึ้นเอง: ชื่อวารสาร, สำนักพิมพ์, ควอร์ไทล์ (Scopus), ค่า APC โดยประมาณ*, ระยะเวลาพิจารณาตอบรับ และ URL

**ขอบเขตการตรวจสอบความถูกต้อง:** ARS ตรวจสอบต้นฉบับและกระบวนการที่รายงาน (การมีอยู่ของเอกสารอ้างอิง ความสอดคล้องของข้ออ้างอิง ระเบียบวิธี ตาราง/ภาพ) แต่ไม่ได้รับรองความถูกต้องแท้จริงของข้อมูลดิบหรือการทำซ้ำของการทดลองจริง ดูรายละเอียดใน [POSITIONING.md](POSITIONING.md#integrity-checks-and-the-empirical-work-boundary)

---

## ตัวอย่างการใช้งาน

### เริ่มต้นใช้งานด่วน

```text
# เริ่มกระบวนการวิจัยและเขียนบทความครบวงจร
"ฉันต้องการเขียนบทความวิจัยเรื่องการใช้ AI คัดแยกขยะขวดพลาสติกในระบบเศรษฐกิจหมุนเวียน"

# เริ่มด้วยการชี้แนะแบบโสกราตีส
"ช่วยฉันกำหนดคำถามวิจัยเกี่ยวกับเครื่องรับคืนขวดพลาสติกอัจฉริยะบน Edge AI"

# ค้นหาวารสารเป้าหมายใน Scopus จากไฟล์ต้นฉบับ
"ช่วยค้นหาวารสารเป้าหมายใน Scopus (ควอร์ไทล์, ประมาณการ APC, ระยะเวลาพิจารณา, URL) สำหรับไฟล์ draft.md"

# ตรวจสอบบทความที่มีอยู่แล้ว
"ช่วยรีวิวบทความนี้" (พร้อมแนบหรือวางข้อความต้นฉบับ)
```

### สกิลทั้ง 6 ตัว (38 โหมด)

- **`academic-deep-research` (8 โหมด):** `full`, `quick`, `systematic-review`, `socratic`, `fact-check`, `lit-review`, `three-way-scan`, `review`
- **`academic-paper` (11 โหมด):** `full`, `plan`, `outline-only`, `revision`, `revision-coach`, `abstract-only`, `lit-review`, `format-convert`, `citation-check`, `disclosure`, `rebuttal-audit`
- **`academic-paper-reviewer` (6 โหมด):** `full`, `re-review`, `quick`, `methodology-focus`, `guided`, `calibration`
- **`academic-pipeline` (ตัวประสานงาน + ดำเนินการต่อ):** `full pipeline` (Stage 1–6), `mid-entry` (Stage 2.5 / Stage 4), `resume_from_passport=<hash>`
- **`academic-sr-screener` (8 โหมด):** `protocol`, `quick`, `pilot`, `ta-screen`, `ft-screen`, `adjudicate`, `audit`, `report`
- **`academic-journal-finder` (3 โหมด + 4 เครื่องมือ MCP):**
  - `match`: แนะนำวารสารเป้าหมาย Scopus Q1–Q4 ที่ตรงกับต้นฉบับหรือหัวข้อวิจัย
  - `lookup`: ตรวจสอบข้อมูลวารสารรายฉบับด้วยชื่อหรือเลข ISSN (เช่น `2772-9125`)
  - `compare`: เปรียบเทียบวารสารเป้าหมายหลายฉบับด้านควอร์ไทล์ ค่า APC และความเร็วในการพิจารณา
  - คำสั่ง CLI โดยตรง: `python3 scripts/scopus_journal_finder.py from-manuscript --file draft.md --limit 10 --format markdown`

### รูปแบบการอ้างอิงและโครงสร้างบทความที่รองรับ
- **รูปแบบการอ้างอิง:** APA 7.0 (ค่าเริ่มต้น), Chicago (Notes & Author-Date), MLA, IEEE, Vancouver
- **โครงสร้างบทความ:** IMRaD (วิจัยเชิงประจักษ์), *Thematic Literature Review*, *Theoretical Analysis*, *Case Study*, *Policy Brief*, *Conference Paper*

---

## รายละเอียดสกิล

### Deep Research (v2.12.1)
ทีมวิจัย 13 เอเจนต์ 8 โหมด (`full`, `quick`, `review`, `lit-review`, `three-way-scan`, `fact-check`, `socratic`, `systematic-review`) พร้อมโปรโตคอล Scopus Search API ใน [`academic-deep-research/references/scopus_api_protocol.md`](academic-deep-research/references/scopus_api_protocol.md)

### Academic Paper (v3.3.1)
ไปป์ไลน์การเขียนบทความ 12 เอเจนต์ 11 โหมด รองรับการส่งออก Markdown + DOCX (ผ่าน Pandoc) + LaTeX → PDF (`tectonic` / `xelatex`)

### Academic Paper Reviewer (v1.11.1)
การประเมินบทความหลายมุมมองด้วย 7 เอเจนต์แบบอ้างอิงหลักฐานตามเกณฑ์ (6 โหมด: `full`, `re-review`, `quick`, `methodology-focus`, `guided`, `calibration`)

### Academic Pipeline (v3.25.1)
ตัวประสานงาน 10 ขั้นตอน พร้อมด่านตรวจสอบความถูกต้องบังคับ (Stage 2.5 และ 4.5), *R&R Traceability Matrix* (Schema 11), *Compliance Agent* (PRISMA-trAIce + RAISE) และ *Collaboration Depth Observer*

### SR-Screener (v1.0.0)
การคัดกรองงานวิจัย 4 เอเจนต์ระหว่าง `academic-deep-research` และ `academic-paper` (8 โหมด: `protocol`, `quick`, `pilot`, `ta-screen`, `ft-screen`, `adjudicate`, `audit`, `report`) ดูรายละเอียดใน [`academic-sr-screener/SKILL.md`](academic-sr-screener/SKILL.md)

### Academic Journal Finder (v1.0.0) + Stdio MCP Server
สกิลค้นหาและประเมินวารสารเป้าหมายที่อยู่ในฐานข้อมูล Scopus (ส่วนขยายของ fork `vnot-programming`) ประกอบด้วย 3 โหมด (`match`, `lookup`, `compare`) ใช้เอนจิน Python มาตรฐาน ([`scripts/scopus_journal_finder.py`](scripts/scopus_journal_finder.py)) ที่ผสานการรวมแหล่งตีพิมพ์จาก OpenAlex Works→Sources, DOAJ Public API (ค่า APC อย่างเป็นทางการและ `publication_time_weeks`), Elsevier Scopus Serial Title API แบบเลือกใช้ (`SCOPUS_API_KEY` สำหรับ CiteScore และควอร์ไทล์ Q1–Q4) และไฟล์ SCImago/Scopus CSV ในเครื่อง (`SCOPUS_SJR_CSV`) ควบคู่กับเซิร์ฟเวอร์ MCP แบบ Stdio JSON-RPC 2.0 ที่ไม่ต้องติดตั้งแพ็กเกจเสริม ([`scripts/scopus_journal_finder_mcp.py`](scripts/scopus_journal_finder_mcp.py)) ซึ่งเปิดให้เรียกใช้เครื่องมือ `find_target_journals`, `lookup_journal_metrics`, `extract_manuscript_profile` และ `search_scopus_articles` พร้อมระบบจำกัดโดเมน HTTPS และระบุช่องที่ยังต้องยืนยันใน `verification_gaps` ก่อนแสดงตาราง 6 คอลัมน์ ดูรายละเอียดใน [`academic-journal-finder/SKILL.md`](academic-journal-finder/SKILL.md) และ [`academic-journal-finder/references/journal_metrics_protocol.md`](academic-journal-finder/references/journal_metrics_protocol.md)

### Academic Integrity Checker (v1.0.0) + Stdio MCP Server
สกิลตรวจสอบความซ้ำซ้อนและความถูกต้องทางวิชาการสไตล์ Turnitin (ส่วนขยายของ fork `vnot-programming`) ประกอบด้วย 5 โหมด (`compare`, `published`, `ai-detect`, `citations`, `full-report`) ใช้เอนจินไฮบริด ([`scripts/academic_integrity_checker.py`](scripts/academic_integrity_checker.py)) รองรับ `.md`, `.txt`, `.docx` และ `.pdf` พร้อมการเชื่อมต่อ **LiteLLM OpenAI-compatible** แบบเลือกใช้, การตรวจสอบกับ OpenAlex / Crossref / Europe PMC / arXiv / Scopus, โฟลเดอร์บันเดิลรายงาน (`originals/` + `integrity_report.md`/`.json`/`.html`) และเซิร์ฟเวอร์ Stdio MCP ([`scripts/academic_integrity_checker_mcp.py`](scripts/academic_integrity_checker_mcp.py)) ดูรายละเอียดใน [`academic-integrity-checker/SKILL.md`](academic-integrity-checker/SKILL.md)

---

## สัญญาอนุญาตและการอ้างอิงแหล่งที่มา

ผลงานนี้อยู่ภายใต้สัญญาอนุญาต [CC-BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/)

**รูปแบบการให้เครดิต:**
```text
Based on Academic Research Skills by Cheng-I Wu
https://github.com/Imbad0202/academic-research-skills
Extended by vnot-programming (https://github.com/vnot-programming/academic-research-skills-agents)
```

---

## ประวัติการเปลี่ยนแปลง (Changelog)

ดูประวัติการเปลี่ยนแปลงฉบับเต็มได้ที่ [CHANGELOG.md](CHANGELOG.md)

- **v3.25.1 (2026-12-15):** อัปเดตข้อมูลอ้างอิง Zenodo และ GitHub (`CITATION.cff`, `POSITIONING.md`, ป้าย DOI `10.5281/zenodo.25231733` ใน README ทั้ง 9 ภาษา, ORCID `0000-0001-9168-8020`) และเพิ่มเวิร์กโฟลว์เผยแพร่ GitHub Release อัตโนมัติ (`.github/workflows/release.yml`)
- **v3.25.0 (2026-12-15):** เปิดตัว 2 สกิลใหม่ (`academic-journal-finder` v1.0.0 และ `academic-integrity-checker` v1.0.0 — รวม 7 สกิล 43 โหมด), 2 Stdio MCP Server แบบไร้แพ็กเกจเสริม (`scripts/scopus_journal_finder_mcp.py`, `scripts/academic_integrity_checker_mcp.py`), ไคลเอนต์ Elsevier Scopus Search API (`scripts/scopus_client.py`), คู่มือภาษาอินโดนีเซียและภาษาไทย (`README.id-ID.md`, `README.th-TH.md`) และการแก้ไขตัวจัดรูปแบบ/รีโซลเวอร์จากต้นน้ำ
- **v3.24.5 (2026-11-26):** เพิ่มการตรวจสอบการอ้างอิงซ้ำหลังการแก้ไข กฎ *exact-title* ระดับ Tier 0 การตรวจข้อสมมติฐานของข้อกล่าวอ้าง และการปรับปรุงตัวจัดรูปแบบ
