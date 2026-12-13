# Scopus Target Journal Metrics Protocol & MCP Guide

> Extended by `vnot-programming` (<https://saweria.co/vnot01>) under CC BY-NC 4.0 attribution to Cheng-I Wu / Imbad0202 (`academic-research-skills`).

## 1. Architecture & Multi-Source Strategy

No single public API provides all six target-journal decision fields simultaneously. `scripts/scopus_journal_finder.py` therefore combines four deterministic data layers plus a mandatory web-verification gate:

| Layer | Endpoint / Source | Fields Supplied | Auth Required |
| :--- | :--- | :--- | :--- |
| 1. OpenAlex Works→Sources | `https://api.openalex.org/works`, `/sources` | Topic-matched journals, publisher, ISSN, homepage URL, OA flag, `apc_usd`, 2-yr citedness | None (`OPENALEX_MAILTO` optional) |
| 2. DOAJ Public API | `https://doaj.org/api/search/journals/issn:...` | Gold/Diamond OA official APC + currency, `publication_time_weeks` | None |
| 3. Elsevier Serial Title API | `https://api.elsevier.com/content/serial/title` | Official Scopus indexing, CiteScore, percentile → Q1–Q4, SJR, SNIP | `SCOPUS_API_KEY` (optional) |
| 4. Local SCImago / Scopus CSV | `SCOPUS_SJR_CSV` / `--sjr-csv` | Offline ISSN → Q1–Q4, SJR, H-index, active status | None (local CSV file) |
| 5. Live Publisher Verification | Official publisher *Journal Insights* / SCImagoJR | Latest *Time to First Decision*, *Review Time*, *Submission to Acceptance*, updated Hybrid/Gold APC, active Scopus check | Web search / fetch |

## 2. CLI Usage

```bash
# 1. Discover journals directly from a manuscript Markdown file
python3 scripts/scopus_journal_finder.py from-manuscript \
  --file /path/to/manuscript.md --limit 10 --format markdown

# 2. Search by topic/keywords with OA & APC filters
python3 scripts/scopus_journal_finder.py find \
  --query "reverse vending machine plastic bottle YOLO circular economy" \
  --oa any --limit 8 --format json

# 3. Look up a specific journal by ISSN or name
python3 scripts/scopus_journal_finder.py lookup \
  --issn 2772-9125 --format json
```

## 3. MCP Server Configuration (`mcp_config.json`)

The zero-dependency Stdio MCP server (`scripts/scopus_journal_finder_mcp.py`) runs on Python 3.9+ without third-party packages.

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

### Exposed MCP Tools
1. `find_target_journals(query, extra_queries?, limit?, oa_preference?, max_apc_usd?)`
2. `lookup_journal_metrics(name?, issn?)`
3. `extract_manuscript_profile(manuscript_text)`
4. `search_scopus_articles(query, count?, sort?)`

## 4. Security & Anti-Hallucination Guarantees
- **SSRF Host Pinning:** Only HTTPS requests to `api.openalex.org`, `api.elsevier.com`, `doaj.org`, and `api.crossref.org` are permitted.
- **No Secret Leakage:** API keys are read strictly from environment variables and never logged or committed.
- **Honest Verification Gaps:** Unverified fields emit explicit `verification_gaps` flags (`scopus_quartile`, `apc_official_fee`, `acceptance_duration`) so agents must confirm them against authoritative publisher/SCImago sources before reporting.
