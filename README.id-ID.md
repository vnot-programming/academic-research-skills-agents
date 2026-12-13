# Academic Research Skills untuk Agentic AI

**Academic Research Skills for Agentic AI: riset → penulisan → peer review → revisi → finalisasi**

[![Version](https://img.shields.io/badge/version-v3.24.5-blue)](https://github.com/Imbad0202/academic-research-skills/releases/tag/v3.24.5)
[![DOI](https://img.shields.io/badge/DOI-10.5281%2Fzenodo.20696614-blue)](https://doi.org/10.5281/zenodo.20696614)
[![License: CC BY-NC 4.0](https://img.shields.io/badge/license-CC%20BY--NC%204.0-lightgrey)](https://creativecommons.org/licenses/by-nc/4.0/)
[![Sponsor](https://img.shields.io/badge/support-Saweria-orange)](https://saweria.co/vnot01)

> **Catatan Fork:** Dikelola di [vnot-programming/academic-research-skills-agents](https://github.com/vnot-programming/academic-research-skills-agents) (fork dari [Imbad0202/academic-research-skills](https://github.com/Imbad0202/academic-research-skills), lisensi CC BY-NC 4.0) dengan ekstensi **Scopus Search API (`scripts/scopus_client.py`)**, skill **Scopus Target Journal Finder (`academic-journal-finder`) + Stdio MCP Server (`scripts/scopus_journal_finder_mcp.py`)**, skill **Academic Integrity Checker (`academic-integrity-checker`, mirip Turnitin: cek similarity 2 artikel & vs jurnal terpublish, deteksi sinyal AI, cek halusinasi & sitasi) + Stdio MCP Server (`scripts/academic_integrity_checker_mcp.py`)**, serta rencana integrasi Web of Science, ERIC, IEEE, dan PubMed. Dukung pengembangan fork ini melalui [Saweria](https://saweria.co/vnot01).

**Kata kunci:** `academic-research`, `agentic-ai`, `literature-review`, `systematic-review`, `peer-review`, `scopus`, `journal-finder`, `web-of-science`, `pubmed`, `ieee`, `eric`, `scholarly-publishing`

[English](README.md) | [简体中文版](README.zh-CN.md) | [繁體中文版](README.zh-TW.md) | [日本語版](README.ja-JP.md) | [한국어](README.ko-KR.md) | [Español](README.es-ES.md) | [Português](README.pt-BR.md) | [ภาษาไทย](README.th-TH.md)

Rangkaian lengkap skill riset akademik untuk agen AI (Claude Code, Antigravity IDE, dan platform kompatibel) yang mencakup seluruh alur kerja dari perumusan masalah hingga publikasi dan pemilihan jurnal target terindeks Scopus.

**Instalasi dalam 30 detik** (Claude Code CLI / VS Code / JetBrains, v3.7.0+):

```text
/plugin marketplace add Imbad0202/academic-research-skills
/plugin install academic-research-skills
```

Setelah terpasang, coba `/ars-plan` untuk menyusun struktur naskah melalui dialog Sokratik, atau lihat bagian [Instalasi Cepat](#instalasi-cepat) untuk prasyarat, instalasi symlink, Antigravity IDE, dan konfigurasi MCP Server.

> **AI adalah kopilot Anda, bukan pilotnya.** AI dapat menyusun draf—bahkan naskah penuh pada mode `full`—namun setiap keputusan tetap di tangan Anda, dan pipeline berhenti pada tiap tahap untuk meminta konfirmasi. AI membantu pekerjaan teknis (pencarian literatur, pemformatan sitasi, verifikasi referensi, pengecekan konsistensi logika) agar Anda dapat berfokus pada inti pemikiran ilmiah: merumuskan pertanyaan penelitian, memilih metodologi, menafsirkan makna data, dan memutuskan argumen utama. Anda tetap penulisnya dan bertanggung jawab atas setiap klaim yang dikirimkan ke jurnal.
>
> Berbeda dari *humanizer*, perangkat ini tidak menyembunyikan penggunaan AI—melainkan membantu meningkatkan mutu tulisan ilmiah. *Style Calibration* mempelajari gaya bahasa Anda dari karya sebelumnya, sementara *Writing Quality Check* mendeteksi pola kalimat yang terasa generik. Tujuannya adalah kualitas akademik, bukan kecurangan.

### Mengapa *Human-in-the-Loop*, bukan otomatisasi penuh?

- **Lu et al. (2026, *Nature* 651:914–919)** membangun **The AI Scientist**, sistem riset AI otonom penuh pertama yang lolos peer review buta pada workshop ICLR 2025, namun mencatat berbagai mode kegagalan bawaan sistem tanpa pengawasan manusia: bug implementasi, hasil terhalusinasi, jalan pintas, fabrikasi metodologi, *frame-lock*, dan sitasi fiktif.
- **ARS** dirancang di atas prinsip bahwa **peneliti manusia yang diperkuat AI menghindari kegagalan tersebut lebih baik daripada keduanya secara terpisah**. Gerbang integritas Stage 2.5 dan Stage 4.5 menjalankan daftar periksa pemblokir 7-mode ([`academic-pipeline/references/ai_research_failure_modes.md`](academic-pipeline/references/ai_research_failure_modes.md)), dilengkapi verifikasi sitasi deterministik lintas indeks (v3.11) dan audit kesetiaan klaim (*L3 claim-faithfulness audit*, `ARS_CLAIM_AUDIT=1`).
- **Zhao et al. (2026)** mengaudit 111 juta referensi di 2,5 juta makalah dan menemukan ratusan ribu sitasi halusinasi; **Ren et al. (2026)**, **Gartenberg et al. (2026)**, **Wang, Li et al. (2026)**, dan **King & Worthington (2026)** menjadi jangkar desain agar setiap verifikasi dan keputusan editorial tetap berada di bawah kendali peneliti manusia.

---

## Arsitektur & Pipeline

**👉 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)** — gambaran menyeluruh pipeline 10 tahap: diagram alur, matriks agen per tahap, aliran data, grafik ketergantungan skill, gerbang kualitas, dan daftar lengkap seluruh mode.

## Instalasi Cepat

**Prasyarat**

- [Claude Code](https://docs.claude.com/en/docs/claude-code/setup) atau **Antigravity IDE** (folder `tools/Antigravity/` tersedia di repo ini)
- `ANTHROPIC_API_KEY` (untuk Claude Code) atau provider model yang aktif di IDE Anda
- *Opsional:* Pandoc untuk DOCX, `tectonic` / `xelatex` untuk PDF LaTeX APA 7.0 (output Markdown bekerja tanpa keduanya). Naskah dengan aksara CJK memerlukan [font CJK](docs/SETUP.md) untuk kompilasi PDF.
- *Opsional (Python 3.9+):* diperlukan untuk *write-scope guard*, klien Scopus API (`scripts/scopus_client.py`), serta **Academic Journal Finder CLI & Stdio MCP Server** (`scripts/scopus_journal_finder.py` & `scripts/scopus_journal_finder_mcp.py`, 100% Python Standard Library tanpa dependensi eksternal).

> **Kontrol mana yang aktif pada jalur instalasi Anda?** Lihat peta ketersediaan kontrol: [docs/CONTROL_AVAILABILITY.md](docs/CONTROL_AVAILABILITY.md).

**Instalasi Symlink (Clone Fork ini):**

```bash
git clone https://github.com/vnot-programming/academic-research-skills-agents.git ~/academic-research-skills

# Pasang seluruh 7 skill (contoh untuk .claude/skills/ atau ~/.agents/skills/)
mkdir -p ~/.agents/skills
for s in academic-deep-research academic-paper academic-paper-reviewer academic-pipeline academic-sr-screener academic-journal-finder academic-integrity-checker; do
  ln -sfn ~/academic-research-skills/$s ~/.agents/skills/$s
done
```

**Konfigurasi Stdio MCP Server (`academic-journal-finder` & `academic-integrity-checker`):**

Tambahkan blok berikut ke `mcp_config.json` Anda (lihat juga [tools/Antigravity/mcp_config.example.json](tools/Antigravity/mcp_config.example.json)):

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
    },
    "academic-integrity-checker": {
      "command": "python3",
      "args": [
        "/path/to/academic-research-skills/scripts/academic_integrity_checker_mcp.py"
      ],
      "env": {
        "LITELLM_BASE_URL": "http://<LITELLM_HOST>:4000/v1",
        "LITELLM_API_KEY": "",
        "LITELLM_EMBEDDING_MODEL": "",
        "LITELLM_CHAT_MODEL": "",
        "SCOPUS_API_KEY": ""
      }
    }
  }
}
```

**Dokumentasi Pendukung:**
- **👉 [docs/SETUP.md](docs/SETUP.md)** — panduan instalasi lengkap (6 metode instalasi, API key, Pandoc/tectonic, cross-model verification `ARS_CROSS_MODEL`).
- **👉 [docs/DATA_FLOWS.md](docs/DATA_FLOWS.md)** — transparansi aliran data keluar, cache lokal, dan cara menonaktifkan tiap jalur.
- **👉 [docs/RISK_REGISTER.md](docs/RISK_REGISTER.md)** — daftar risiko yang diketahui beserta kontrol mitigasinya.
- **👉 [docs/PERFORMANCE.md](docs/PERFORMANCE.md)** — estimasi anggaran token per mode dan rekomendasi pengaturan.

---

## Ringkasan Fitur Utama

- **Deep Research (`academic-deep-research`)** — tim riset 13 agen dengan mode Sokratik, systematic review PRISMA, deteksi niat, pemantauan kesehatan dialog, verifikasi Semantic Scholar / OpenAlex / Crossref / Scopus API (`scripts/scopus_client.py`).
- **Academic Paper (`academic-paper`)** — penulisan naskah 12 agen dengan *Style Calibration*, *Writing Quality Check*, konversi LaTeX/DOCX/PDF, manajemen sitasi, *revision coach*, *AI disclosure*, dan *rebuttal audit*.
- **Academic Paper Reviewer (`academic-paper-reviewer`)** — peer review multi-perspektif 7 agen (*Journal-Fit Reviewer* + 3 reviewer dinamis + *Devil's Advocate*) berbasis bukti naskah, *R&R Traceability Matrix*, dan batas *read-only*.
- **Academic Pipeline (`academic-pipeline`)** — orkestrator 10 tahap dengan checkpoint adaptif, verifikasi integritas wajib (Stage 2.5 & 4.5), *Material Passport*, `repro_lock`, dan *Experiment Provenance Intake*.
- **SR-Screener (`academic-sr-screener`)** — screening sistematis berbasis protokol dengan 2 AI reviewer *blinded* + adjudikator ketiga, kode eksklusi terurut, hitungan PRISMA 2020, ekspor RIS EndNote/Zotero, dan handoff `literature_corpus[]`.
- **Academic Journal Finder (`academic-journal-finder`) + Stdio MCP Server** *(ekstensi fork `vnot-programming`)* — pencarian dan evaluasi jurnal target terindeks Scopus dengan mesin hibrida multi-sumber (**OpenAlex Works→Sources**, **DOAJ Public API**, opsional **Elsevier Scopus Serial Title API**, opsional **SCImago/Scopus CSV lokal**) serta gerbang verifikasi live halaman penerbit untuk menghasilkan tabel 6 kolom yang akurat tanpa halusinasi metrik: `Nama Jurnal | Penerbit | Kuartil (Scopus) | Estimasi APC* | Durasi Accepting | URL`.
- **Academic Integrity Checker (`academic-integrity-checker`) + Stdio MCP Server** *(ekstensi fork `vnot-programming`)* — audit integritas akademik mirip Turnitin untuk `.md/.txt/.docx/.pdf`: perbandingan **2 artikel** (exact verbatim spans, k-shingling/Winnowing, TF-IDF, plus opsional **LiteLLM OpenAI-compatible embeddings**), perbandingan **1 artikel vs jurnal ilmiah terpublish** (OpenAlex, Crossref, Europe PMC, arXiv, opsional Scopus), **deteksi sinyal AI heuristik** (burstiness, MATTR-50, AI-isms, tortured phrases) dengan saran revisi etis, **audit halusinasi & sitasi** (DOI mismatch, retraksi, claim-vs-abstract grounding), serta otomatis membuat **folder bundle laporan** berisi salinan file asli (`originals/`) dan laporan lengkap (`integrity_report.md`, `.json`, `.html`).

**Batas Integritas & Verifikasi:** ARS memeriksa naskah dan proses yang dilaporkan (keberadaan sitasi, keselarasan klaim–sumber, metodologi, kesesuaian tabel/gambar), namun tidak membuktikan keaslian data mentah atau keterulangan eksperimen lapangan. Lihat [POSITIONING.md](POSITIONING.md#integrity-checks-and-the-empirical-work-boundary).

---

## Contoh Penggunaan

### Mulai Cepat

```text
# Jalankan pipeline riset lengkap
"Saya ingin menulis artikel ilmiah tentang dampak AI pada sistem daur ulang plastik"

# Mulai dengan bimbingan Sokratik
"Bantu saya merumuskan pertanyaan penelitian tentang reverse vending machine berbasis edge AI"

# Cari jurnal target terindeks Scopus dari draf naskah
"Cari jurnal target Scopus (kuartil, estimasi APC, durasi accepting, URL) untuk naskah draft.md"

# Review naskah yang sudah ada
"Review naskah ini" (lalu lampirkan/tempel naskah Anda)
```

### Contoh per Skill (7 Skill, 43 Mode)

- **`academic-deep-research` (8 mode):** `full`, `quick`, `systematic-review`, `socratic`, `fact-check`, `lit-review`, `three-way-scan`, `review`.
- **`academic-paper` (11 mode):** `full`, `plan`, `outline-only`, `revision`, `revision-coach`, `abstract-only`, `lit-review`, `format-convert`, `citation-check`, `disclosure`, `rebuttal-audit`.
- **`academic-paper-reviewer` (6 mode):** `full`, `re-review`, `quick`, `methodology-focus`, `guided`, `calibration`.
- **`academic-pipeline` (Orkestrator + Resume):** `full pipeline` (Stage 1–6), `mid-entry` (Stage 2.5 / Stage 4), `resume_from_passport=<hash>`.
- **`academic-sr-screener` (8 mode):** `protocol`, `quick`, `pilot`, `ta-screen`, `ft-screen`, `adjudicate`, `audit`, `report`.
- **`academic-journal-finder` (3 mode + 4 MCP tools):**
  - `match`: *"Carikan rekomendasi jurnal target Scopus Q1/Q2 untuk naskah ini"*
  - `lookup`: *"Cek kuartil Scopus, APC, dan durasi review jurnal Cleaner Waste Systems (ISSN 2772-9125)"*
  - `compare`: *"Bandingkan 5 jurnal target terbaik antara Elsevier, Springer, dan IEEE berdasarkan biaya APC dan kecepatan review"*
  - CLI langsung: `python3 scripts/scopus_journal_finder.py from-manuscript --file draft.md --limit 10 --format markdown`
- **`academic-integrity-checker` (5 mode + 6 MCP tools):**
  - `compare`: *"Bandingkan dua artikel draft_v1.docx dan draft_v2.docx untuk cek similarity & plagiarisme"*
  - `published`: *"Cek kemiripan naskah draft.md terhadap artikel jurnal ilmiah terpublish"*
  - `ai-detect`: *"Cek sinyal tulisan AI, AI-ism, dan tortured phrase pada naskah draft.md beserta saran revisinya"*
  - `citations`: *"Audit seluruh sitasi, DOI, retraksi, dan potensi halusinasi referensi di draft.md"*
  - `full-report`: *"Jalankan cek integritas lengkap mirip Turnitin untuk draft.md dan simpan bundle file asli + laporan"*
  - CLI langsung: `python3 scripts/academic_integrity_checker.py report --file draft.md`

### Format Sitasi & Struktur Naskah yang Didukung
- **Format Sitasi:** APA 7.0 (default), Chicago (Notes & Author-Date), MLA, IEEE, Vancouver.
- **Struktur Naskah:** IMRaD (riset empiris), *Thematic Literature Review*, *Theoretical Analysis*, *Case Study*, *Policy Brief*, *Conference Paper*.

---

## Detail Skill

### Deep Research (v2.12.1)
Tim riset 13 agen dengan 8 mode (`full`, `quick`, `review`, `lit-review`, `three-way-scan`, `fact-check`, `socratic`, `systematic-review`), termasuk protokol Scopus Search API di [`academic-deep-research/references/scopus_api_protocol.md`](academic-deep-research/references/scopus_api_protocol.md).

### Academic Paper (v3.3.1)
Pipeline penulisan 12 agen dengan 11 mode (`full`, `plan`, `outline-only`, `revision`, `revision-coach`, `abstract-only`, `lit-review`, `format-convert`, `citation-check`, `disclosure`, `rebuttal-audit`). Output: Markdown + DOCX (Pandoc) + LaTeX → PDF (`tectonic` / `xelatex`).

### Academic Paper Reviewer (v1.11.1)
Peer review multi-perspektif 7 agen dengan penilaian naratif berbasis kriteria dan bukti. Mode: `full`, `re-review`, `quick`, `methodology-focus`, `guided`, `calibration`.

### Academic Pipeline (v3.24.5)
Orkestrator 10 tahap dengan verifikasi integritas wajib (Stage 2.5 + 4.5), review dua tahap, *R&R Traceability Matrix* (Schema 11), *Compliance Agent* (PRISMA-trAIce + RAISE), dan *Collaboration Depth Observer*.

### SR-Screener (v1.0.0)
Screening 4 agen antara `academic-deep-research` dan `academic-paper` (8 mode: `protocol`, `quick`, `pilot`, `ta-screen`, `ft-screen`, `adjudicate`, `audit`, `report`). Lihat [`academic-sr-screener/SKILL.md`](academic-sr-screener/SKILL.md).

### Academic Journal Finder (v1.0.0) + Stdio MCP Server
Pencarian dan evaluasi jurnal target terindeks Scopus (ekstensi fork `vnot-programming`). Mode: `match`, `lookup`, `compare`. Mesin Python standar ([`scripts/scopus_journal_finder.py`](scripts/scopus_journal_finder.py)) menggabungkan agregasi OpenAlex Works→Sources, DOAJ Public API (APC resmi Gold/Diamond OA & `publication_time_weeks`), Elsevier Scopus Serial Title API opsional (`SCOPUS_API_KEY` untuk CiteScore & kuartil Q1–Q4), dan SCImago/Scopus CSV lokal opsional (`SCOPUS_SJR_CSV`), dipasangkan dengan Stdio MCP Server JSON-RPC 2.0 tanpa dependensi eksternal ([`scripts/scopus_journal_finder_mcp.py`](scripts/scopus_journal_finder_mcp.py)) yang menyediakan tool `find_target_journals`, `lookup_journal_metrics`, `extract_manuscript_profile`, dan `search_scopus_articles`. Menerapkan *HTTPS host allow-listing* dan menandai setiap metrik yang belum terverifikasi di `verification_gaps` agar wajib dikonfirmasi ke halaman resmi penerbit sebelum mengeluarkan tabel 6 kolom (`Nama Jurnal`, `Penerbit`, `Kuartil (Scopus)`, `Estimasi APC*`, `Durasi Accepting`, `URL`). Lihat [`academic-journal-finder/SKILL.md`](academic-journal-finder/SKILL.md) dan [`academic-journal-finder/references/journal_metrics_protocol.md`](academic-journal-finder/references/journal_metrics_protocol.md).

### Academic Integrity Checker (v1.0.0) + Stdio MCP Server
Audit integritas akademik mirip Turnitin (ekstensi fork `vnot-programming`). Mode: `compare`, `published`, `ai-detect`, `citations`, `full-report`. Mesin hibrida ([`scripts/academic_integrity_checker.py`](scripts/academic_integrity_checker.py)) mendukung `.md`, `.txt`, `.docx` (parser OOXML bawaan), dan `.pdf` (`pypdf`/`pdftotext`), dilengkapi integrasi opsional **LiteLLM OpenAI-compatible** (`/v1/embeddings` & `/v1/chat/completions`) serta pencarian langsung ke OpenAlex, Crossref, Europe PMC, arXiv, dan Scopus opsional. Setiap laporan otomatis membuat folder baru berisi salinan file asli (`originals/`) dan laporan (`integrity_report.md`, `.json`, `.html`), dipasangkan dengan Stdio MCP Server tanpa dependensi eksternal ([`scripts/academic_integrity_checker_mcp.py`](scripts/academic_integrity_checker_mcp.py)). Lihat [`academic-integrity-checker/SKILL.md`](academic-integrity-checker/SKILL.md) dan [`academic-integrity-checker/references/integrity_protocol.md`](academic-integrity-checker/references/integrity_protocol.md).

---

## Lisensi & Atribusi

Karya ini dilisensikan di bawah [CC-BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/).

**Format Atribusi:**
```text
Based on Academic Research Skills by Cheng-I Wu
https://github.com/Imbad0202/academic-research-skills
Extended by vnot-programming (https://github.com/vnot-programming/academic-research-skills-agents)
```

---

## Changelog

Riwayat lengkap rilis tersedia di [CHANGELOG.md](CHANGELOG.md).

- **Unreleased (Fork Extensions `vnot-programming`, 2026-12):** Menambahkan skill `academic-integrity-checker` v1.0.0 + Stdio MCP Server (`scripts/academic_integrity_checker.py`, `scripts/academic_integrity_checker_mcp.py`) dengan fitur mirip Turnitin (perbandingan 2 artikel, perbandingan 1 artikel vs jurnal terpublish, deteksi sinyal AI heuristik + saran revisi etis, audit halusinasi & sitasi, integrasi opsional LiteLLM OpenAI-compatible, serta bundle folder file asli + laporan MD/JSON/HTML), skill `academic-journal-finder` v1.0.0 + Stdio MCP Server, klien Elsevier Scopus Search API (`scripts/scopus_client.py`), serta lokalisasi README Bahasa Indonesia (`README.id-ID.md`) dan Bahasa Thailand (`README.th-TH.md`).
- **v3.24.5 (2026-11-26):** Pengecekan ulang sitasi setelah revisi, aturan *exact-title* Tier 0, pemeriksaan premis klaim pada `source_verification_agent`, dan penyempurnaan *formatter* & resolver.
- **v3.24.4 (2026-11-19):** Varian *committee-correspondence* untuk komite etik riset, temuan di bawah konsensus (`CORROBORATED` / `SINGLE-REVIEWER`) pada roadmap & surat penulis, dan dukungan verifikator cross-model baru.
- **v3.24.3 (2026-11-14):** Surat penulis dalam bahasa pengguna pada review `full`, peningkatan *field analyst*, serta penghitungan teks CJK pada pemeriksaan Phase 1.
