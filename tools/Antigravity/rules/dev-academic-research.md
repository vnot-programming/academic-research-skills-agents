---
trigger: model_decision
description: Terapkan rule ini setiap kali bekerja, memodifikasi, menguji, atau menggunakan proyek Academic Research Skills for Agentic AI (<PROJECT_ROOT>) beserta 6 skill akademiknya (academic-pipeline, academic-deep-research, academic-sr-screener, academic-paper, academic-paper-reviewer, academic-journal-finder), MCP server academic-journal-finder, dan integrasi database akademik (Scopus, Web of Science, ERIC, IEEE Xplore, PubMed).
---

# Academic Research Skills for Agentic AI Rules

## 1. Identitas Proyek & Repositori
- **Lokasi Lokal:** `<PROJECT_ROOT>` (root folder hasil clone repository ini)
- **GitHub Repository (`origin`):** `https://github.com/vnot-programming/academic-research-skills-agents`
- **Upstream (`upstream`):** `https://github.com/Imbad0202/academic-research-skills` (CC BY-NC 4.0)
- **Support / Sponsorship:** `https://saweria.co/vnot01` (dikonfigurasi di `.github/FUNDING.yml`, `README.md`, `NOTICE.md`, dan `LICENSE`)

## 2. Daftar Skill Utama & Referensi Instalasi Antigravity
Seluruh 6 skill utama dipasang di `~/.agents/skills/` (atau melalui symlink ke `<PROJECT_ROOT>`) agar perubahan dan folder `shared/` / `scripts/` selalu sinkron, dilengkapi Stdio MCP Server `academic-journal-finder` (`scripts/scopus_journal_finder_mcp.py`, lihat `tools/Antigravity/mcp_config.example.json`):

| Nama Skill | Lokasi Sumber | Lokasi di Antigravity IDE | Fungsi Utama |
| :--- | :--- | :--- | :--- |
| **`academic-pipeline`** | `<PROJECT_ROOT>/academic-pipeline/SKILL.md` | `~/.agents/skills/academic-pipeline/SKILL.md` | Orkestrator end-to-end (`research → write → review → revise → finalize`) |
| **`academic-deep-research`** | `<PROJECT_ROOT>/academic-deep-research/SKILL.md` | `~/.agents/skills/academic-deep-research/SKILL.md` | Riset mendalam, literature review, systematic review, meta-analysis, fact-check |
| **`academic-sr-screener`** | `<PROJECT_ROOT>/academic-sr-screener/SKILL.md` | `~/.agents/skills/academic-sr-screener/SKILL.md` | Screening judul/abstrak & full-text berbasis protokol (PRISMA 2020, RIS/NBIB/CSV) |
| **`academic-paper`** | `<PROJECT_ROOT>/academic-paper/SKILL.md` | `~/.agents/skills/academic-paper/SKILL.md` | Penulisan naskah akademik, kalibrasi gaya, verifikasi sitasi, dan rebuttal |
| **`academic-paper-reviewer`** | `<PROJECT_ROOT>/academic-paper-reviewer/SKILL.md` | `~/.agents/skills/academic-paper-reviewer/SKILL.md` | Peer review multi-perspektif (5-seat panel + Devil's Advocate) |
| **`academic-journal-finder`** | `<PROJECT_ROOT>/academic-journal-finder/SKILL.md` | `~/.agents/skills/academic-journal-finder/SKILL.md` | Pencarian & evaluasi jurnal target terindeks Scopus (Q1–Q4, APC, durasi accepting, URL) + Stdio MCP Server |

## 3. Aturan Penamaan & Pemeliharaan Kontrak
1. **Standar Nama Skill:** Selalu gunakan nama standar `academic-pipeline`, `academic-deep-research`, `academic-sr-screener`, `academic-paper`, `academic-paper-reviewer`, dan `academic-journal-finder`. Jangan menggunakan nama lama (`deep-research` atau `sr-screener`) di kode, dokumentasi, maupun referensi lintas skill.
2. **Hash Pinning (SHA-256) & Routing Sync:** Setiap modifikasi pada prompt agen, kontrak pipeline, atau skrip resolver wajib memperbarui hash SHA-256 yang di-pin jika berubah (antara lain di `scripts/check_pipeline_boundary_semantics.py`, `scripts/check_v3_9_4_temporal_verification.py`, `scripts/check_670_revision_roadmap_integration.py`, `scripts/check_claim_standing_candidate_ledger_integration.py`, `scripts/test_resolve_human_subjects_authority.py`, dan `evals/heldout/within_session_ideation_diversity/nonproduction_variant.json`) serta memastikan `scripts/test_check_routing_core_sync.py` tetap sinkron.
3. **Pengujian (`pytest`):** Jalankan test menggunakan virtual environment Python (`<VENV_PATH>`) dengan `PATH` venv aktif agar subproses `python` pada test adapter dapat ditemukan:
   ```bash
   cd <PROJECT_ROOT>
   PATH="<VENV_PATH>/bin:$PATH" pytest -q
   ```

## 4. MCP Server & CLI Jurnal Target Scopus (`academic-journal-finder`)
- **MCP Server (Stdio, Zero External Deps):** `<PROJECT_ROOT>/scripts/scopus_journal_finder_mcp.py` (contoh konfigurasi di `tools/Antigravity/mcp_config.example.json` untuk `~/.gemini/config/mcp_config.json`).
- **Tools MCP:** `find_target_journals`, `lookup_journal_metrics`, `extract_manuscript_profile`, dan `search_scopus_articles`.
- **CLI Langsung:** `scripts/scopus_journal_finder.py` (`from-manuscript`, `find`, `lookup`) dan `scripts/scopus_client.py` (`search`, `doi`, `title`).
- **Aturan Anti-Halusinasi Metrik Jurnal:** Setiap field yang masuk `verification_gaps` (`scopus_quartile`, `apc_official_fee`, `acceptance_duration`) wajib diverifikasi langsung terhadap SCImagoJR / halaman resmi penerbit sebelum menyajikan tabel 6 kolom (`Nama Jurnal | Penerbit | Kuartil (Scopus) | Estimasi APC* | Durasi Accepting | URL`).

## 5. Roadmap Ekstensi Database Akademik
Pengembangan lanjutan pada fork ini difokuskan pada penambahan/ekstensi integrasi pencarian, pengambilan metadata, dan verifikasi literatur untuk:
- **Scopus**
- **Web of Science (WoS)**
- **ERIC**
- **IEEE Xplore**
- **PubMed**
- Serta sumber indeksasi akademik terkait lainnya.

## 6. Kepatuhan Lisensi (CC BY-NC 4.0)
- Pertahankan atribusi hak cipta penulis asli (`Cheng-I Wu` / `Imbad0202`) di `LICENSE` dan `NOTICE.md`.
- Cantumkan catatan modifikasi/ekstensi `vnot-programming` dan tautan dukungan `https://saweria.co/vnot01` pada perubahan baru.
