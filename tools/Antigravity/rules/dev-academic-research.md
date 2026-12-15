---
trigger: model_decision
description: Terapkan rule ini setiap kali bekerja, memodifikasi, menguji, atau menggunakan proyek Academic Research Skills for Agentic AI (<PROJECT_ROOT>) beserta 7 skill akademiknya (academic-pipeline, academic-deep-research, academic-sr-screener, academic-paper, academic-paper-reviewer, academic-journal-finder, academic-integrity-checker), MCP server academic-journal-finder & academic-integrity-checker, dan integrasi database akademik (Scopus, Web of Science, ERIC, IEEE Xplore, PubMed).
---

# Academic Research Skills for Agentic AI Rules

## 1. Identitas Proyek & Repositori
- **Lokasi Lokal:** `<PROJECT_ROOT>` (root folder hasil clone repository ini)
- **GitHub Repository (`origin`):** `https://github.com/vnot-programming/academic-research-skills-agents`
- **Upstream (`upstream`):** `https://github.com/Imbad0202/academic-research-skills` (CC BY-NC 4.0)
- **Support / Sponsorship:** `https://saweria.co/vnot01` (dikonfigurasi di `.github/FUNDING.yml`, `README.md`, `NOTICE.md`, dan `LICENSE`)

## 2. Daftar Skill Utama & Referensi Instalasi Antigravity
Seluruh 7 skill utama dipasang di `~/.agents/skills/` (atau melalui symlink ke `<PROJECT_ROOT>`) agar perubahan dan folder `shared/` / `scripts/` selalu sinkron, dilengkapi Stdio MCP Server `academic-journal-finder` (`scripts/scopus_journal_finder_mcp.py`) dan `academic-integrity-checker` (`scripts/academic_integrity_checker_mcp.py`, lihat `tools/Antigravity/mcp_config.example.json`):

| Nama Skill | Lokasi Sumber | Lokasi di Antigravity IDE | Fungsi Utama |
| :--- | :--- | :--- | :--- |
| **`academic-pipeline`** | `<PROJECT_ROOT>/academic-pipeline/SKILL.md` | `~/.agents/skills/academic-pipeline/SKILL.md` | Orkestrator end-to-end (`research → write → review → revise → finalize`) |
| **`academic-deep-research`** | `<PROJECT_ROOT>/academic-deep-research/SKILL.md` | `~/.agents/skills/academic-deep-research/SKILL.md` | Riset mendalam, literature review, systematic review, meta-analysis, fact-check |
| **`academic-sr-screener`** | `<PROJECT_ROOT>/academic-sr-screener/SKILL.md` | `~/.agents/skills/academic-sr-screener/SKILL.md` | Screening judul/abstrak & full-text berbasis protokol (PRISMA 2020, RIS/NBIB/CSV) |
| **`academic-paper`** | `<PROJECT_ROOT>/academic-paper/SKILL.md` | `~/.agents/skills/academic-paper/SKILL.md` | Penulisan naskah akademik, kalibrasi gaya, verifikasi sitasi, dan rebuttal |
| **`academic-paper-reviewer`** | `<PROJECT_ROOT>/academic-paper-reviewer/SKILL.md` | `~/.agents/skills/academic-paper-reviewer/SKILL.md` | Peer review multi-perspektif (5-seat panel + Devil's Advocate) |
| **`academic-journal-finder`** | `<PROJECT_ROOT>/academic-journal-finder/SKILL.md` | `~/.agents/skills/academic-journal-finder/SKILL.md` | Pencarian & evaluasi jurnal target terindeks Scopus (Q1–Q4, APC, durasi accepting, URL) + Stdio MCP Server |
| **`academic-integrity-checker`** | `<PROJECT_ROOT>/academic-integrity-checker/SKILL.md` | `~/.agents/skills/academic-integrity-checker/SKILL.md` | Audit integritas mirip Turnitin (similarity 2 artikel & vs jurnal terpublish, sinyal AI heuristik, halusinasi & sitasi, folder bundle laporan) + Stdio MCP Server |

## 3. Aturan Penamaan & Pemeliharaan Kontrak
1. **Standar Nama Skill:** Selalu gunakan nama standar `academic-pipeline`, `academic-deep-research`, `academic-sr-screener`, `academic-paper`, `academic-paper-reviewer`, `academic-journal-finder`, dan `academic-integrity-checker`. Jangan menggunakan nama lama (`deep-research` atau `sr-screener`) di kode, dokumentasi, maupun referensi lintas skill.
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

## 4B. MCP Server & CLI Academic Integrity Checker (`academic-integrity-checker`)
- **MCP Server (Stdio, Zero External Deps):** `<PROJECT_ROOT>/scripts/academic_integrity_checker_mcp.py` (contoh konfigurasi di `tools/Antigravity/mcp_config.example.json`).
- **Tools MCP:** `compare_two_articles`, `check_published_similarity`, `detect_ai_writing_signals`, `audit_citations_and_hallucinations`, `run_integrity_report`, dan `check_litellm_status`.
- **CLI Langsung:** `scripts/academic_integrity_checker.py` (`compare`, `published`, `ai-detect`, `citations`, `report`, `litellm-status`).
- **Integrasi LiteLLM (Opsional):** Menggunakan OpenAI-compatible gateway melalui env `LITELLM_BASE_URL`, `LITELLM_API_KEY`, `LITELLM_EMBEDDING_MODEL`, dan `LITELLM_CHAT_MODEL` (graceful fallback ke mesin lokal jika belum disiapkan).
- **Aturan Bundle Folder Laporan:** Setiap laporan wajib membuat folder baru berisi salinan file asli (`originals/`) dan laporan (`integrity_report.md`, `integrity_report.json`, `integrity_report.html`).

## 5. Protokol Release & Otomatisasi GitHub Release (`.github/workflows/release.yml`)
Setiap kali user meminta atau mengonfirmasi pembuatan **release** (`vX.Y.Z`) untuk `academic-research-skills`:
1. **Promosi Changelog & Sinkronisasi Versi:** Promosikan entri `## [Unreleased]` di `CHANGELOG.md` ke `## [X.Y.Z] - YYYY-MM-DD`, lalu sinkronkan versi suite (`X.Y.Z`) di `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `.claude/CLAUDE.md`, `CITATION.cff`, `POSITIONING.md`, `MODE_REGISTRY.md`, `docs/ARCHITECTURE.md`, `academic-pipeline/SKILL.md` (+ salinan `tools/Antigravity/skills/academic-pipeline/SKILL.md`), seluruh 9 README multibahasa, serta perbarui SHA-256 lock di `scripts/check_pipeline_boundary_semantics.py` dan daftar versi di `scripts/check_spec_consistency.py`.
2. **Verifikasi Pre-Release Wajib:** Jalankan seluruh lint sebelum tag:
   ```bash
   cd <PROJECT_ROOT>
   PYTHONPATH=scripts <VENV_PATH>/bin/python scripts/check_version_consistency.py --tag vX.Y.Z
   <VENV_PATH>/bin/python scripts/check_spec_consistency.py
   <VENV_PATH>/bin/python scripts/check_workflow_classification.py
   ```
3. **Eksekusi Wajib Setelah User Confirm Release:** Setelah user mengonfirmasi untuk melakukan release, agent **WAJIB** melakukan commit, membuat annotated tag, push branch `main`, dan **menjalankan `git push origin vX.Y.Z`**:
   ```bash
   git tag -a vX.Y.Z -m "Release vX.Y.Z"
   git push origin main
   git push origin vX.Y.Z
   ```
   Perintah `git push origin vX.Y.Z` otomatis memicu workflow `.github/workflows/release.yml` di GitHub Actions untuk menerbitkan halaman **GitHub Release** beserta catatan dari `CHANGELOG.md` memakai `GITHUB_TOKEN` bawaan (tanpa memerlukan PAT eksternal).

## 6. Roadmap Ekstensi Database Akademik
Pengembangan lanjutan pada fork ini difokuskan pada penambahan/ekstensi integrasi pencarian, pengambilan metadata, dan verifikasi literatur untuk:
- **Scopus**
- **Web of Science (WoS)**
- **ERIC**
- **IEEE Xplore**
- **PubMed**
- Serta sumber indeksasi akademik terkait lainnya.

## 7. Kepatuhan Lisensi (CC BY-NC 4.0)
- Pertahankan atribusi hak cipta penulis asli (`Cheng-I Wu` / `Imbad0202`) di `LICENSE` dan `NOTICE.md`.
- Cantumkan catatan modifikasi/ekstensi `vnot-programming` dan tautan dukungan `https://saweria.co/vnot01` pada perubahan baru.
