# Scopus API Protocol (`scopus_client.py`)

> Extended by `vnot-programming` (<https://saweria.co/vnot01>) under CC BY-NC 4.0 attribution to Cheng-I Wu / Imbad0202 (`academic-research-skills`).

## 1. Purpose
Provides direct programmatic access to the **Elsevier Scopus Search API** (`https://api.elsevier.com/content/search/scopus`) for:
1. Systematic Boolean retrieval (`TITLE-ABS-KEY(...)`) with citation counts, DOIs, EIDs, publication dates, and venue names.
2. DOI existence verification with mandatory 0.70 normalized title similarity cross-checking (`DOI_MISMATCH` guard).
3. Exact-normalized title fallback lookup (`#431` exact-title-or-bust gate).

## 2. Authentication (Environment Variables Only)
Never hardcode API keys in source code or repository files. Configure credentials via environment variables:
- `SCOPUS_API_KEY` (or fallback `ELSEVIER_API_KEY`): Elsevier Developer API Key passed via `X-ELS-APIKey`.
- `SCOPUS_INSTTOKEN` (optional): Institutional token (`X-ELS-Insttoken`) if `COMPLETE` view / abstract retrieval is entitled.

## 3. CLI Usage
```bash
# Run a Boolean search (returns normalized JSON)
SCOPUS_API_KEY="<key>" python3 scripts/scopus_client.py search \
  --query 'TITLE-ABS-KEY(("YOLO" OR "YOLO11") AND ("SAM" OR "SAM2" OR "Segment Anything") AND ("waste" OR "plastic" OR "reverse vending"))' \
  --count 25 --sort "-citedby-count"

# Verify a DOI with title cross-check
SCOPUS_API_KEY="<key>" python3 scripts/scopus_client.py doi \
  --doi "10.1016/j.clwas.2025.100404" \
  --title "Reverse vending machines in the circular economy: A bibliometric analysis of an underexplored enabler (2003–2023)"
```

## 4. Degradation & Security Guarantees
- **Host Pinning:** Rejects any URL outside `https://api.elsevier.com`.
- **Rate Pacing:** Enforces minimum 0.25 s inter-request delay, exponential backoff on transient HTTP 429, and immediate fail-fast when `X-RateLimit-Remaining: 0`.
- **Graceful Degradation:** Missing keys, HTTP 401/403, or network errors raise `ScopusUnavailable` so downstream workflows degrade cleanly without aborting OpenAlex/Semantic Scholar/Crossref checks.
