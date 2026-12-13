# Academic Integrity Checker Protocol (`academic-integrity-checker`)

## 1. Architecture Overview

`scripts/academic_integrity_checker.py` + `scripts/academic_integrity_checker_mcp.py` implement a four-pillar Turnitin-style academic integrity workflow with two comparison modes and zero required external dependencies (Python Standard Library only; optional `pypdf` for PDF extraction, native `zipfile` + OOXML XML parser for `.docx`).

### Supported Input Formats
- Markdown (`.md`, `.markdown`), Plain Text (`.txt`, `.tex`, `.rst`)
- Microsoft Word (`.docx`) — native stdlib ZIP + `word/document.xml` parser with 20 MB XML safety cap
- PDF (`.pdf`) — `pypdf` if installed, automatic fallback to `pdftotext`

---

## 2. OpenAI-Compatible LiteLLM Integration (Optional Semantic Layer)

Semantic paraphrase detection (`/v1/embeddings`) and optional advisory copyediting (`/v1/chat/completions`) connect to any OpenAI-compatible **LiteLLM** gateway via environment variables (never hardcoded in source files):

| Environment Variable | Purpose | Example |
| :--- | :--- | :--- |
| `LITELLM_BASE_URL` | Base URL of your LiteLLM proxy (`/v1` auto-appended if omitted) | `http://<litellm-host>:4000/v1` |
| `LITELLM_API_KEY` | Optional Bearer API key for LiteLLM | `sk-...` (set locally only) |
| `LITELLM_EMBEDDING_MODEL` | Model alias served by LiteLLM `/v1/embeddings` | `text-embedding-3-small` or custom alias |
| `LITELLM_CHAT_MODEL` | Optional model alias served by LiteLLM `/v1/chat/completions` | `gpt-4o-mini` or custom alias |

**Graceful Degradation:** If `LITELLM_BASE_URL` or `LITELLM_EMBEDDING_MODEL` is unset, unreachable, or still being provisioned, the engine automatically runs full local deterministic matching (contiguous spans, k-shingling, Winnowing, TF-IDF cosine) and explicitly sets `semantic_engine: "degraded_local_tfidf_only (<reason>)"`.

---

## 3. Scholarly API Allowlist & Coverage Boundaries

All external scholarly lookups are strictly HTTPS host-pinned to:
- `https://api.openalex.org` (Works search + `abstract_inverted_index` reconstruction + `is_retracted`)
- `https://api.crossref.org` (Works bibliographic search + DOI metadata + retraction updates)
- `https://www.ebi.ac.uk` (Europe PMC REST abstracts & open-access metadata)
- `https://export.arxiv.org` (arXiv preprint abstracts)
- `https://api.elsevier.com` (Optional Elsevier Scopus Search API when `SCOPUS_API_KEY` / `ELSEVIER_API_KEY` is configured)

Optional polite-pool env vars: `OPENALEX_MAILTO` / `OPENALEX_POLITE_EMAIL`, `CROSSREF_POLITE_EMAIL`, `SCOPUS_API_KEY`.

**Explicit Boundary Disclosure:** Open scholarly APIs provide rich coverage of titles, abstracts, DOIs, and open-access metadata, but do **not** include paywalled full-text publisher PDFs or private institutional repositories (such as Turnitin's proprietary student paper database). Every report explicitly states this coverage boundary.

---

## 4. Turnitin-Style Similarity Filters

| Filter | Default | Effect |
| :--- | :--- | :--- |
| `exclude_quotes` | `True` | Masks direct quotations (`"..."`, `“...”`) and Markdown blockquotes (`> ...`) |
| `exclude_bibliography` | `True` | Excludes the detected `References` / `Bibliography` / `Daftar Pustaka` section |
| `min_match_words` | `7` (pairwise) / `6` (published) | Minimum contiguous word span counted as a verbatim match |
| `exclude_dois` | `[]` | Exclude specific DOIs (e.g., author's own preprint) from published similarity |

---

## 5. Self-Contained Report Bundle Structure

Every report run creates a new timestamped folder (e.g. `integrity_report_<slug>_<YYYYMMDD_HHMMSS>/`):

```text
integrity_report_<slug>_<YYYYMMDD_HHMMSS>/
├── originals/
│   └── <exact copy of original source file(s)>
├── integrity_report.md      # Turnitin-style Markdown report & revision checklist
├── integrity_report.json    # Structured JSON + original SHA-256 provenance
└── integrity_report.html    # Accessible visual HTML report (Bio-Digital Minimalism tokens)
```

---

## 6. MCP Server Registration (`mcp_config.json`)

```json
{
  "mcpServers": {
    "academic-integrity-checker": {
      "command": "python3",
      "args": [
        "<PATH_TO_REPO>/academic-research-skills/scripts/academic_integrity_checker_mcp.py"
      ],
      "env": {
        "LITELLM_BASE_URL": "http://<litellm-host>:4000/v1",
        "LITELLM_API_KEY": "",
        "LITELLM_EMBEDDING_MODEL": "",
        "LITELLM_CHAT_MODEL": "",
        "SCOPUS_API_KEY": ""
      }
    }
  }
}
```
