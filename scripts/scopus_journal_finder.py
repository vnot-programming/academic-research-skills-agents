#!/usr/bin/env python3
"""Scopus-focused Target Journal Finder (multi-source hybrid client).

Combines public scholarly metadata APIs with optional Elsevier Scopus Serial
Title API and local SCImago/Scopus CSV datasets to discover and evaluate target
journals for academic manuscripts:
  1. OpenAlex Works -> Sources aggregation (`https://api.openalex.org`) to find
     active journals publishing on the manuscript's exact topic, plus publisher,
     ISSN, homepage URL, Open Access status, and estimated APC.
  2. DOAJ Public API (`https://doaj.org/api/search/journals/...`) for Gold/Diamond
     OA official APC and publisher-declared `publication_time_weeks`.
  3. Elsevier Scopus Serial Title API (`https://api.elsevier.com/content/serial/title`)
     when `SCOPUS_API_KEY` (or `ELSEVIER_API_KEY`) is configured, for official
     Scopus indexing confirmation, CiteScore, percentile-derived Quartile (Q1-Q4),
     SJR, and SNIP.
  4. Optional local SCImago / Scopus CSV (`SCOPUS_SJR_CSV` or `--sjr-csv`) for
     offline ISSN-based Q1-Q4 quartile and SJR lookup.

Strict anti-hallucination and security guarantees:
  - HTTPS host allow-list only (`api.openalex.org`, `api.elsevier.com`,
    `doaj.org`, `api.crossref.org`).
  - Zero hardcoded credentials; API keys read strictly from environment vars.
  - Missing metrics (e.g., Scopus quartile without key/CSV, or acceptance
    duration for subscription journals) are explicitly flagged in
    `verification_gaps` rather than guessed.

Extended by vnot-programming (https://saweria.co/vnot01) under CC BY-NC 4.0
attribution to Cheng-I Wu / Imbad0202 (academic-research-skills).
"""
from __future__ import annotations

import argparse
import csv
import http.client
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Mapping, Sequence

_ALLOWED_HOSTS = frozenset({
    "api.openalex.org",
    "api.elsevier.com",
    "doaj.org",
    "api.crossref.org",
})

_OPENALEX_BASE = "https://api.openalex.org"
_ELSEVIER_BASE = "https://api.elsevier.com"
_DOAJ_BASE = "https://doaj.org"
_CROSSREF_BASE = "https://api.crossref.org"

_API_KEY_ENV = "SCOPUS_API_KEY"
_FALLBACK_API_KEY_ENV = "ELSEVIER_API_KEY"
_INST_TOKEN_ENV = "SCOPUS_INSTTOKEN"
_SJR_CSV_ENV = "SCOPUS_SJR_CSV"
_OPENALEX_MAILTO_ENV = "OPENALEX_MAILTO"

_USER_AGENT = "ARS-JournalFinder/1.0.0 (+https://github.com/vnot-programming/academic-research-skills-agents)"
_MAX_MANUSCRIPT_BYTES = 5 * 1024 * 1024  # 5 MiB safety cap
_MIN_INTERVAL = 0.15


class JournalFinderError(Exception):
    """Raised when an upstream API request or input validation fails."""


def _require_allowed_url(url: str) -> None:
    """Reject any non-HTTPS or non-allowlisted URL to prevent SSRF."""
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "https" or parsed.netloc not in _ALLOWED_HOSTS:
        redacted = urllib.parse.urlunsplit(
            (parsed.scheme, parsed.netloc, parsed.path, "", "")
        )
        raise JournalFinderError(f"Refused non-allowlisted URL: {redacted}")


def normalize_issn(issn: str | None) -> str:
    """Normalize an ISSN to canonical `XXXX-XXXX` uppercase form, or empty string."""
    if not issn:
        return ""
    cleaned = re.sub(r"[^0-9Xx]", "", str(issn)).upper()
    if len(cleaned) != 8:
        return ""
    return f"{cleaned[:4]}-{cleaned[4:]}"


def percentile_to_quartile(percentile: float | int | str | None) -> str | None:
    """Convert a Scopus CiteScore percentile (0-100) into Q1-Q4."""
    if percentile is None or percentile == "":
        return None
    try:
        val = float(percentile)
    except (ValueError, TypeError):
        return None
    if val < 0 or val > 100:
        return None
    if val >= 75.0:
        return "Q1"
    if val >= 50.0:
        return "Q2"
    if val >= 25.0:
        return "Q3"
    return "Q4"


def _safe_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(str(value).replace(",", ".").strip())
    except (ValueError, TypeError):
        return None


def _safe_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(float(str(value).strip()))
    except (ValueError, TypeError):
        return None


def load_sjr_csv(csv_path: str | Path) -> dict[str, dict[str, Any]]:
    """Load an optional local SCImago/Scopus CSV keyed by normalized ISSN.

    Supports standard SCImagoJR semicolon-delimited exports (`Issn`,
    `SJR Best Quartile`, `SJR`, `H index`, `Publisher`, `Title`, `Country`)
    as well as comma-delimited Scopus source lists.
    """
    raw_path = str(csv_path)
    if "\x00" in raw_path:
        raise JournalFinderError("Invalid CSV path containing null byte.")
    path = Path(raw_path).resolve()
    if not path.is_file():
        raise JournalFinderError(f"SJR/Scopus CSV file not found: {path}")
    if path.stat().st_size > 100 * 1024 * 1024:
        raise JournalFinderError("SJR/Scopus CSV exceeds 100 MiB safety limit.")

    index: dict[str, dict[str, Any]] = {}
    with path.open("r", encoding="utf-8-sig", errors="replace", newline="") as fh:
        sample = fh.read(4096)
        fh.seek(0)
        delimiter = ";" if sample.count(";") >= sample.count(",") else ","
        reader = csv.DictReader(fh, delimiter=delimiter)
        for row in reader:
            if not row:
                continue
            norm_row = {
                (k or "").strip().lower(): (v or "").strip()
                for k, v in row.items()
            }
            issn_blob = (
                norm_row.get("issn")
                or norm_row.get("print-issn")
                or norm_row.get("e-issn")
                or ""
            )
            eissn_blob = norm_row.get("e-issn") or norm_row.get("eissn") or ""
            raw_tokens = re.split(r"[,;\s/]+", f"{issn_blob} {eissn_blob}")
            issns = [normalize_issn(tok) for tok in raw_tokens]
            issns = [i for i in issns if i]
            if not issns:
                continue

            quartile_raw = (
                norm_row.get("sjr best quartile")
                or norm_row.get("quartile")
                or norm_row.get("scopus quartile")
                or ""
            ).upper()
            quartile = quartile_raw if quartile_raw in {"Q1", "Q2", "Q3", "Q4"} else None

            record = {
                "title": norm_row.get("title") or norm_row.get("source title") or "",
                "publisher": norm_row.get("publisher") or "",
                "quartile": quartile,
                "sjr": _safe_float(norm_row.get("sjr")),
                "h_index": _safe_int(norm_row.get("h index") or norm_row.get("h-index")),
                "citescore": _safe_float(norm_row.get("citescore")),
                "categories": norm_row.get("categories") or norm_row.get("areas") or "",
                "status": norm_row.get("active or inactive") or "Active",
                "source": "local_sjr_csv",
            }
            for issn in issns:
                index[issn] = record
    return index


def extract_manuscript_profile(text: str) -> dict[str, Any]:
    """Extract title, abstract, keywords, article type, and search queries from Markdown/text."""
    if not isinstance(text, str) or not text.strip():
        raise JournalFinderError("Manuscript text must not be empty.")

    lines = text.splitlines()
    title = ""
    for line in lines[:40]:
        stripped = line.strip()
        if stripped.startswith("# "):
            title = stripped[2:].strip()
            break
    if not title:
        for line in lines[:20]:
            stripped = line.strip()
            if stripped and not stripped.startswith("---"):
                title = re.sub(r"^#+\s*", "", stripped).strip()
                break

    # Extract optional declared target journal / article type metadata
    target_match = re.search(
        r"\*\*Target Journal:\*\*\s*([^\n]+)", text, flags=re.IGNORECASE
    )
    current_target = (
        re.sub(r"[*_`]", "", target_match.group(1)).strip()
        if target_match
        else ""
    )

    type_match = re.search(
        r"\*\*Article Type:\*\*\s*([^\n]+)", text, flags=re.IGNORECASE
    )
    article_type = (
        re.sub(r"[*_`]", "", type_match.group(1)).strip()
        if type_match
        else ""
    )
    if not article_type and re.search(
        r"\b(systematic review|bibliometric|literature review|review article)\b",
        f"{title}\n{text[:3000]}",
        flags=re.IGNORECASE,
    ):
        article_type = "Review Article"

    # Extract Abstract section
    abstract = ""
    abs_match = re.search(
        r"(?:^|\n)##+\s*Abstract\s*\n+(.*?)(?=\n+(?:\*\*Keywords|##+|\-\-\-))",
        text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if abs_match:
        abstract = re.sub(r"\s+", " ", abs_match.group(1)).strip()
    else:
        abs_inline = re.search(
            r"\*\*Abstract[:\*]*\s*(.*?)(?=\n\n|\*\*Keywords)",
            text,
            flags=re.IGNORECASE | re.DOTALL,
        )
        if abs_inline:
            abstract = re.sub(r"\s+", " ", abs_inline.group(1)).strip()

    # Extract Keywords
    keywords: list[str] = []
    kw_match = re.search(
        r"(?:\*\*Keywords:?\*\*|Keywords:)\s*([^\n]+)",
        text,
        flags=re.IGNORECASE,
    )
    if kw_match:
        raw_kw = re.sub(r"[*_`]", "", kw_match.group(1))
        keywords = [
            k.strip().rstrip(".")
            for k in re.split(r"[;,\u2022|]+", raw_kw)
            if k.strip()
        ]

    # Build clean topic queries for OpenAlex Works->Sources matching
    stop_title = re.sub(
        r"\b(a|an|the|for|of|in|on|and|to|with|from|via|using|systematic|bibliometric|architectural|review|study|analysis)\b",
        " ",
        title,
        flags=re.IGNORECASE,
    )
    clean_title_terms = re.sub(r"[^A-Za-z0-9\-\s]+", " ", stop_title)
    clean_title_terms = re.sub(r"\s+", " ", clean_title_terms).strip()

    queries: list[str] = []
    if keywords:
        queries.append(" ".join(keywords[:6]))
    if clean_title_terms:
        queries.append(clean_title_terms)
    if keywords and len(keywords) >= 2:
        # Broader domain query (first + last keywords often capture application + field)
        broad = " ".join(dict.fromkeys([keywords[0], keywords[1], keywords[-1]]))
        if broad not in queries:
            queries.append(broad)

    return {
        "title": title,
        "abstract": abstract[:1500],
        "keywords": keywords,
        "article_type": article_type or "Research Article",
        "current_target_journal": current_target,
        "suggested_queries": queries or [title[:160]],
    }


def extract_manuscript_profile_from_file(
    file_path: str | Path,
    allowed_root: str | Path | None = None,
) -> dict[str, Any]:
    """Safely read a manuscript markdown/text file and extract its profile."""
    raw = str(file_path)
    if "\x00" in raw:
        raise JournalFinderError("Invalid manuscript path containing null byte.")
    path = Path(raw).resolve()
    if allowed_root is not None:
        root = Path(str(allowed_root)).resolve()
        root_prefix = str(root) + os.sep
        if str(path) != str(root) and not str(path).startswith(root_prefix):
            raise JournalFinderError("Manuscript path lies outside allowed directory.")
    if not path.is_file():
        raise JournalFinderError(f"Manuscript file not found: {path}")
    if path.stat().st_size > _MAX_MANUSCRIPT_BYTES:
        raise JournalFinderError("Manuscript file exceeds 5 MiB safety limit.")
    content = path.read_text(encoding="utf-8", errors="replace")
    profile = extract_manuscript_profile(content)
    profile["source_file"] = str(path)
    return profile


class ScopusJournalFinder:
    """Multi-source target journal finder and metrics enricher."""

    def __init__(
        self,
        scopus_api_key: str | None = None,
        scopus_inst_token: str | None = None,
        sjr_csv_path: str | Path | None = None,
        openalex_mailto: str | None = None,
        timeout: int = 20,
    ) -> None:
        self._scopus_api_key = (
            scopus_api_key
            or os.environ.get(_API_KEY_ENV)
            or os.environ.get(_FALLBACK_API_KEY_ENV)
            or ""
        ).strip()
        self._scopus_inst_token = (
            scopus_inst_token or os.environ.get(_INST_TOKEN_ENV) or ""
        ).strip()
        self._openalex_mailto = (
            openalex_mailto or os.environ.get(_OPENALEX_MAILTO_ENV) or ""
        ).strip()
        self._timeout = max(5, min(int(timeout), 60))
        self._last_request_at: float | None = None

        csv_env = sjr_csv_path or os.environ.get(_SJR_CSV_ENV)
        self._sjr_index: dict[str, dict[str, Any]] = {}
        if csv_env:
            self._sjr_index = load_sjr_csv(csv_env)

    def _throttle(self) -> None:
        if self._last_request_at is not None:
            elapsed = time.monotonic() - self._last_request_at
            if elapsed < _MIN_INTERVAL:
                time.sleep(_MIN_INTERVAL - elapsed)
        self._last_request_at = time.monotonic()

    def _http_get_json(
        self,
        url: str,
        headers: Mapping[str, str] | None = None,
    ) -> dict[str, Any]:
        _require_allowed_url(url)
        req_headers = {
            "Accept": "application/json",
            "User-Agent": _USER_AGENT,
        }
        if headers:
            req_headers.update(headers)
        req = urllib.request.Request(url, headers=req_headers)
        self._throttle()
        try:
            with urllib.request.urlopen(req, timeout=self._timeout) as resp:  # nosec B310
                raw = resp.read().decode("utf-8", errors="replace")
                data = json.loads(raw)
                return data if isinstance(data, dict) else {}
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return {}
            raise JournalFinderError(
                f"Upstream HTTP {exc.code} from {urllib.parse.urlsplit(url).netloc}"
            ) from exc
        except (OSError, http.client.HTTPException, json.JSONDecodeError) as exc:
            raise JournalFinderError(
                f"Network/parse failure contacting {urllib.parse.urlsplit(url).netloc}: {exc}"
            ) from exc

    # ---- Upstream Source Clients ----

    def _openalex_group_works_by_source(
        self,
        query: str,
        limit: int = 15,
    ) -> list[tuple[str, int]]:
        """Discover journals publishing the most articles matching `query`."""
        params: dict[str, str] = {
            "search": query.strip()[:500],
            "filter": "primary_location.source.type:journal,type:article|review",
            "group_by": "primary_location.source.id",
            "per-page": str(max(1, min(limit * 2, 50))),
        }
        if self._openalex_mailto:
            params["mailto"] = self._openalex_mailto
        url = f"{_OPENALEX_BASE}/works?{urllib.parse.urlencode(params)}"
        data = self._http_get_json(url)
        groups = data.get("group_by") or []
        results: list[tuple[str, int]] = []
        for item in groups:
            if not isinstance(item, dict):
                continue
            key = str(item.get("key") or "")
            count = _safe_int(item.get("count")) or 0
            if not key or count <= 0:
                continue
            short_id = key.rsplit("/", 1)[-1]
            if short_id.startswith("S"):
                results.append((short_id, count))
            if len(results) >= limit:
                break
        return results

    def _openalex_fetch_sources_by_ids(
        self,
        source_ids: Sequence[str],
    ) -> list[dict[str, Any]]:
        clean_ids = [s for s in source_ids if re.fullmatch(r"S\d+", s)]
        if not clean_ids:
            return []
        params: dict[str, str] = {
            "filter": f"openalex:{'|'.join(clean_ids[:25])}",
            "per-page": str(min(len(clean_ids), 25)),
        }
        if self._openalex_mailto:
            params["mailto"] = self._openalex_mailto
        url = f"{_OPENALEX_BASE}/sources?{urllib.parse.urlencode(params)}"
        data = self._http_get_json(url)
        return [r for r in (data.get("results") or []) if isinstance(r, dict)]

    def _openalex_search_sources(
        self,
        query: str,
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        params: dict[str, str] = {
            "search": query.strip()[:300],
            "filter": "type:journal",
            "sort": "cited_by_count:desc",
            "per-page": str(max(1, min(limit, 25))),
        }
        if self._openalex_mailto:
            params["mailto"] = self._openalex_mailto
        url = f"{_OPENALEX_BASE}/sources?{urllib.parse.urlencode(params)}"
        data = self._http_get_json(url)
        return [r for r in (data.get("results") or []) if isinstance(r, dict)]

    def _openalex_lookup_source_by_issn(self, issn: str) -> dict[str, Any]:
        norm = normalize_issn(issn)
        if not norm:
            return {}
        params: dict[str, str] = {"filter": f"issn:{norm}", "per-page": "1"}
        if self._openalex_mailto:
            params["mailto"] = self._openalex_mailto
        url = f"{_OPENALEX_BASE}/sources?{urllib.parse.urlencode(params)}"
        data = self._http_get_json(url)
        results = data.get("results") or []
        return results[0] if results and isinstance(results[0], dict) else {}

    def _doaj_lookup_by_issn(self, issn: str) -> dict[str, Any]:
        """Query DOAJ Public API for official OA APC and publication_time_weeks."""
        norm = normalize_issn(issn)
        if not norm:
            return {}
        quoted = urllib.parse.quote(f"issn:{norm}", safe="")
        url = f"{_DOAJ_BASE}/api/search/journals/{quoted}"
        try:
            data = self._http_get_json(url)
        except JournalFinderError:
            return {}
        results = data.get("results") or []
        if not results or not isinstance(results[0], dict):
            return {}
        bib = results[0].get("bibjson")
        if not isinstance(bib, dict):
            return {}

        apc_info = bib.get("apc") if isinstance(bib.get("apc"), dict) else {}
        has_apc = apc_info.get("has_apc")
        apc_max = apc_info.get("max") if isinstance(apc_info.get("max"), list) else []
        apc_price = None
        apc_currency = None
        if apc_max and isinstance(apc_max[0], dict):
            apc_price = _safe_float(apc_max[0].get("price"))
            apc_currency = str(apc_max[0].get("currency") or "").upper() or None

        pub_weeks = _safe_int(bib.get("publication_time_weeks"))
        ref_links = bib.get("ref") if isinstance(bib.get("ref"), dict) else {}
        editorial = bib.get("editorial") if isinstance(bib.get("editorial"), dict) else {}
        publisher = bib.get("publisher") if isinstance(bib.get("publisher"), dict) else {}

        return {
            "in_doaj": True,
            "has_apc": has_apc,
            "apc_price": apc_price,
            "apc_currency": apc_currency,
            "publication_time_weeks": pub_weeks,
            "review_process": editorial.get("review_process") or [],
            "journal_url": ref_links.get("journal") or "",
            "publisher_name": publisher.get("name") or "",
        }

    def _elsevier_serial_lookup(self, issn: str) -> dict[str, Any]:
        """Query Elsevier Scopus Serial Title API if SCOPUS_API_KEY is configured."""
        if not self._scopus_api_key:
            return {}
        norm = normalize_issn(issn)
        if not norm:
            return {}
        params = {"issn": norm, "view": "CITESCORE"}
        url = f"{_ELSEVIER_BASE}/content/serial/title?{urllib.parse.urlencode(params)}"
        headers = {"X-ELS-APIKey": self._scopus_api_key}
        if self._scopus_inst_token:
            headers["X-ELS-Insttoken"] = self._scopus_inst_token
        try:
            data = self._http_get_json(url, headers=headers)
        except JournalFinderError:
            return {}

        resp = data.get("serial-metadata-response")
        if not isinstance(resp, dict):
            return {}
        entries = resp.get("entry")
        if not isinstance(entries, list) or not entries:
            return {}
        entry = entries[0]
        if not isinstance(entry, dict) or entry.get("error"):
            return {}

        # Extract CiteScore & highest subject-area percentile -> Scopus Quartile
        cs_info = entry.get("citeScoreYearInfoList") or {}
        citescore = _safe_float(cs_info.get("citeScoreCurrentMetric"))
        cs_year = cs_info.get("citeScoreCurrentMetricYear")
        best_percentile: float | None = None

        year_infos = cs_info.get("citeScoreYearInfo") or []
        if isinstance(year_infos, dict):
            year_infos = [year_infos]
        for yi in year_infos:
            if not isinstance(yi, dict):
                continue
            info_list = yi.get("citeScoreInformationList") or []
            if isinstance(info_list, dict):
                info_list = [info_list]
            for info_block in info_list:
                cs_items = (info_block or {}).get("citeScoreInfo") or []
                if isinstance(cs_items, dict):
                    cs_items = [cs_items]
                for item in cs_items:
                    if citescore is None:
                        citescore = _safe_float((item or {}).get("citeScore"))
                    ranks = (item or {}).get("citeScoreSubjectRank") or []
                    if isinstance(ranks, dict):
                        ranks = [ranks]
                    for rank in ranks:
                        pct = _safe_float((rank or {}).get("percentile"))
                        if pct is not None and (
                            best_percentile is None or pct > best_percentile
                        ):
                            best_percentile = pct

        sjr_list = (entry.get("SJRList") or {}).get("SJR") or []
        sjr_val = _safe_float(sjr_list[0].get("$")) if sjr_list and isinstance(sjr_list[0], dict) else None
        snip_list = (entry.get("SNIPList") or {}).get("SNIP") or []
        snip_val = _safe_float(snip_list[0].get("$")) if snip_list and isinstance(snip_list[0], dict) else None

        scopus_url = ""
        for link in entry.get("link") or []:
            if isinstance(link, dict) and link.get("@ref") == "scopus-source":
                scopus_url = str(link.get("@href") or "")
                break

        return {
            "scopus_indexed": True,
            "source_id": str(entry.get("source-id") or ""),
            "title": str(entry.get("dc:title") or ""),
            "publisher": str(entry.get("dc:publisher") or ""),
            "citescore": citescore,
            "citescore_year": cs_year,
            "best_percentile": best_percentile,
            "quartile": percentile_to_quartile(best_percentile),
            "sjr": sjr_val,
            "snip": snip_val,
            "scopus_url": scopus_url,
        }

    # ---- Normalization & Enrichment ----

    def _enrich_openalex_source(
        self,
        oa_source: Mapping[str, Any],
        matched_works_count: int = 0,
    ) -> dict[str, Any]:
        raw_issns: list[str] = []
        if oa_source.get("issn_l"):
            raw_issns.append(str(oa_source["issn_l"]))
        for i in oa_source.get("issn") or []:
            raw_issns.append(str(i))
        issns = list(dict.fromkeys(filter(None, (normalize_issn(i) for i in raw_issns))))
        primary_issn = issns[0] if issns else ""

        name = str(oa_source.get("display_name") or "").strip()
        publisher = str(oa_source.get("host_organization_name") or "").strip()
        homepage_url = str(oa_source.get("homepage_url") or "").strip()
        is_oa = bool(oa_source.get("is_oa"))
        is_in_doaj = bool(oa_source.get("is_in_doaj"))
        oa_apc_usd = _safe_int(oa_source.get("apc_usd"))
        summary_stats = oa_source.get("summary_stats") or {}
        two_yr_citedness = _safe_float(summary_stats.get("2yr_mean_citedness"))
        h_index = _safe_int(summary_stats.get("h_index"))

        # Check local SJR CSV first (instant, zero network cost)
        sjr_record: dict[str, Any] = {}
        for issn in issns:
            if issn in self._sjr_index:
                sjr_record = self._sjr_index[issn]
                break

        # Check Elsevier Serial Title API if key configured
        elsevier_record: dict[str, Any] = {}
        if self._scopus_api_key and issns:
            for issn in issns[:2]:
                elsevier_record = self._elsevier_serial_lookup(issn)
                if elsevier_record:
                    break

        # Check DOAJ Public API if journal is OA or in DOAJ
        doaj_record: dict[str, Any] = {}
        if (is_in_doaj or is_oa) and issns:
            for issn in issns[:2]:
                doaj_record = self._doaj_lookup_by_issn(issn)
                if doaj_record:
                    break

        if not publisher:
            publisher = (
                elsevier_record.get("publisher")
                or sjr_record.get("publisher")
                or doaj_record.get("publisher_name")
                or "Tidak tersedia"
            )
        if not homepage_url:
            homepage_url = (
                doaj_record.get("journal_url")
                or elsevier_record.get("scopus_url")
                or str(oa_source.get("id") or "")
            )

        # Resolve Scopus Quartile with strict provenance
        quartile: str | None = None
        quartile_display = "Perlu verifikasi SJR/Scopus"
        quartile_source = "unverified"
        if elsevier_record.get("quartile"):
            quartile = elsevier_record["quartile"]
            cs = elsevier_record.get("citescore")
            pct = elsevier_record.get("best_percentile")
            details = []
            if cs is not None:
                details.append(f"CiteScore {cs:.1f}")
            if pct is not None:
                details.append(f"P{int(round(pct))}")
            suffix = f" ({', '.join(details)})" if details else " (Scopus API)"
            quartile_display = f"{quartile}{suffix}"
            quartile_source = "elsevier_serial_title_api"
        elif sjr_record.get("quartile"):
            quartile = sjr_record["quartile"]
            sjr_score = sjr_record.get("sjr")
            suffix = f" (SJR {sjr_score:.2f})" if sjr_score is not None else " (SJR CSV)"
            quartile_display = f"{quartile}{suffix}"
            quartile_source = "local_sjr_csv"
        elif elsevier_record.get("scopus_indexed"):
            cs = elsevier_record.get("citescore")
            quartile_display = (
                f"Terindeks Scopus (CiteScore {cs:.1f}; cek kuartil)"
                if cs is not None
                else "Terindeks Scopus (cek kuartil)"
            )
            quartile_source = "elsevier_serial_title_api"

        # Resolve APC estimate with model distinction (Diamond / Gold OA / Hybrid)
        apc_usd: int | None = oa_apc_usd
        apc_display = "Perlu verifikasi halaman jurnal"
        apc_source = "unverified"
        if doaj_record.get("in_doaj"):
            if doaj_record.get("has_apc") is False:
                apc_usd = 0
                apc_display = "USD 0 (Diamond OA — DOAJ)"
                apc_source = "doaj_api"
            elif doaj_record.get("apc_price") is not None:
                curr = doaj_record.get("apc_currency") or "USD"
                price = int(round(doaj_record["apc_price"]))
                if curr == "USD":
                    apc_usd = price
                apc_display = f"{curr} {price:,} (Gold OA — DOAJ)"
                apc_source = "doaj_api"
        if apc_source == "unverified" and oa_apc_usd is not None:
            if is_oa and oa_apc_usd == 0:
                apc_display = "USD 0 (Diamond OA — OpenAlex)"
            elif is_oa:
                apc_display = f"~USD {oa_apc_usd:,} (Gold OA — OpenAlex)"
            else:
                apc_display = f"USD 0 (Subscription) / ~USD {oa_apc_usd:,} (Hybrid OA — OpenAlex)"
            apc_source = "openalex_api"
        elif apc_source == "unverified" and not is_oa:
            apc_display = "USD 0 (Subscription; cek opsi Hybrid OA)"
            apc_source = "openalex_oa_flag"

        # Resolve acceptance / publication duration
        pub_weeks = doaj_record.get("publication_time_weeks")
        if pub_weeks is not None and pub_weeks > 0:
            duration_display = f"~{pub_weeks} minggu (DOAJ: submit→publish)"
            duration_source = "doaj_api"
        else:
            duration_display = "Perlu verifikasi halaman jurnal"
            duration_source = "unverified"

        verification_gaps: list[str] = []
        if quartile_source == "unverified":
            verification_gaps.append("scopus_quartile")
        if apc_source in {"unverified", "openalex_oa_flag"}:
            verification_gaps.append("apc_official_fee")
        if duration_source == "unverified":
            verification_gaps.append("acceptance_duration")

        topics = [
            str(t.get("display_name"))
            for t in (oa_source.get("topics") or [])[:5]
            if isinstance(t, dict) and t.get("display_name")
        ]

        return {
            "nama_jurnal": name,
            "penerbit": publisher,
            "issn": primary_issn,
            "all_issns": issns,
            "kuartil_scopus": quartile_display,
            "quartile_code": quartile,
            "scopus_indexed": bool(
                elsevier_record.get("scopus_indexed") or sjr_record
            )
            if (elsevier_record or sjr_record)
            else None,
            "citescore": elsevier_record.get("citescore") or sjr_record.get("citescore"),
            "sjr": elsevier_record.get("sjr") or sjr_record.get("sjr"),
            "openalex_2yr_citedness": (
                round(two_yr_citedness, 2) if two_yr_citedness is not None else None
            ),
            "h_index": sjr_record.get("h_index") or h_index,
            "is_oa": is_oa,
            "is_in_doaj": is_in_doaj or bool(doaj_record.get("in_doaj")),
            "estimasi_apc": apc_display,
            "apc_usd": apc_usd,
            "durasi_accepting": duration_display,
            "publication_time_weeks": pub_weeks,
            "url": homepage_url,
            "matched_topic_works": matched_works_count,
            "topics": topics,
            "provenance": {
                "metadata": "openalex_api",
                "quartile": quartile_source,
                "apc": apc_source,
                "duration": duration_source,
            },
            "verification_gaps": verification_gaps,
        }

    # ---- Public Workflows ----

    def find_target_journals(
        self,
        query: str,
        limit: int = 8,
        oa_preference: str = "any",
        max_apc_usd: int | None = None,
        extra_queries: Sequence[str] | None = None,
    ) -> dict[str, Any]:
        """Discover and enrich candidate target journals for a research topic."""
        if not query or not query.strip():
            raise JournalFinderError("Search query must not be empty.")
        safe_limit = max(1, min(int(limit), 20))
        oa_pref = (oa_preference or "any").strip().lower()
        if oa_pref not in {"any", "oa_only", "no_apc", "hybrid"}:
            raise JournalFinderError(
                "oa_preference must be one of: any, oa_only, no_apc, hybrid"
            )

        all_queries = [query.strip()]
        if extra_queries:
            for q in extra_queries:
                if q and q.strip() and q.strip() not in all_queries:
                    all_queries.append(q.strip())

        # Aggregate OpenAlex Works -> Source counts across queries
        source_counts: dict[str, int] = {}
        for idx, q in enumerate(all_queries[:3]):
            weight = 2 if idx == 0 else 1
            hits = self._openalex_group_works_by_source(q, limit=safe_limit * 2)
            for sid, cnt in hits:
                source_counts[sid] = source_counts.get(sid, 0) + (cnt * weight)

        ranked_ids = [
            sid
            for sid, _ in sorted(
                source_counts.items(), key=lambda kv: (-kv[1], kv[0])
            )
        ]

        raw_sources: list[dict[str, Any]] = []
        if ranked_ids:
            fetched = self._openalex_fetch_sources_by_ids(ranked_ids[:25])
            by_id = {
                str(s.get("id") or "").rsplit("/", 1)[-1]: s for s in fetched
            }
            for sid in ranked_ids:
                if sid in by_id:
                    raw_sources.append(by_id[sid])

        # Fallback to direct source search if works aggregation returned too few
        if len(raw_sources) < safe_limit:
            existing_ids = {str(s.get("id") or "") for s in raw_sources}
            for s in self._openalex_search_sources(query, limit=safe_limit):
                if str(s.get("id") or "") not in existing_ids:
                    raw_sources.append(s)
                    existing_ids.add(str(s.get("id") or ""))

        enriched: list[dict[str, Any]] = []
        for s in raw_sources:
            if len(enriched) >= safe_limit:
                break
            sid = str(s.get("id") or "").rsplit("/", 1)[-1]
            rec = self._enrich_openalex_source(s, matched_works_count=source_counts.get(sid, 0))

            # Apply OA / APC filters
            if oa_pref == "oa_only" and not rec["is_oa"]:
                continue
            if oa_pref == "hybrid" and rec["is_oa"]:
                continue
            if oa_pref == "no_apc":
                # Accept Subscription (0 APC) or Diamond OA (0 APC)
                if rec["is_oa"] and (rec["apc_usd"] is None or rec["apc_usd"] > 0):
                    continue
            if max_apc_usd is not None and rec["apc_usd"] is not None:
                if rec["is_oa"] and rec["apc_usd"] > max_apc_usd:
                    continue

            enriched.append(rec)

        return {
            "query": query.strip(),
            "queries_executed": all_queries[:3],
            "scopus_api_configured": bool(self._scopus_api_key),
            "sjr_csv_loaded": bool(self._sjr_index),
            "total_candidates": len(enriched),
            "journals": enriched,
            "markdown_table": format_target_journal_table(enriched),
        }

    def lookup_journal(
        self,
        name: str | None = None,
        issn: str | None = None,
    ) -> dict[str, Any]:
        """Look up detailed metrics for a specific journal by ISSN or exact name."""
        if not (name and name.strip()) and not (issn and issn.strip()):
            raise JournalFinderError("Provide at least one of `name` or `issn`.")

        oa_source: dict[str, Any] = {}
        if issn and issn.strip():
            oa_source = self._openalex_lookup_source_by_issn(issn.strip())
        if not oa_source and name and name.strip():
            matches = self._openalex_search_sources(name.strip(), limit=5)
            target_lower = name.strip().lower()
            for cand in matches:
                if str(cand.get("display_name") or "").strip().lower() == target_lower:
                    oa_source = cand
                    break
            if not oa_source and matches:
                oa_source = matches[0]

        if not oa_source:
            return {
                "found": False,
                "query": {"name": name, "issn": issn},
                "journal": None,
            }

        enriched = self._enrich_openalex_source(oa_source)
        return {
            "found": True,
            "scopus_api_configured": bool(self._scopus_api_key),
            "sjr_csv_loaded": bool(self._sjr_index),
            "journal": enriched,
            "markdown_table": format_target_journal_table([enriched]),
        }


def _escape_md_cell(value: Any) -> str:
    text = str(value if value is not None else "").replace("\n", " ").strip()
    return text.replace("|", "\\|")


def format_target_journal_table(journals: Sequence[Mapping[str, Any]]) -> str:
    """Format journal candidates into the required 6-column Markdown table."""
    lines = [
        "| Nama Jurnal | Penerbit | Kuartil (Scopus) | Estimasi APC* | Durasi Accepting | URL |",
        "| :--- | :--- | :--- | :--- | :--- | :--- |",
    ]
    for j in journals:
        url = str(j.get("url") or "").strip()
        url_cell = f"[{url}]({url})" if url.startswith("https://") or url.startswith("http://") else _escape_md_cell(url or "-")
        lines.append(
            f"| {_escape_md_cell(j.get('nama_jurnal') or '-')} "
            f"| {_escape_md_cell(j.get('penerbit') or '-')} "
            f"| {_escape_md_cell(j.get('kuartil_scopus') or 'Perlu verifikasi SJR/Scopus')} "
            f"| {_escape_md_cell(j.get('estimasi_apc') or 'Perlu verifikasi halaman jurnal')} "
            f"| {_escape_md_cell(j.get('durasi_accepting') or 'Perlu verifikasi halaman jurnal')} "
            f"| {url_cell} |"
        )
    lines.append("")
    lines.append(
        "*Catatan APC: Jurnal bertipe Subscription/Hybrid umumnya **USD 0** untuk publikasi "
        "jalur langganan (non-OA), sedangkan nominal APC berlaku jika penulis memilih jalur Open Access. "
        "Kolom bertanda `Perlu verifikasi...` wajib dikonfirmasi pada halaman resmi jurnal/SCImago sebelum submission."
    )
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Discover and evaluate Scopus-indexed target journals."
    )
    parser.add_argument(
        "--sjr-csv",
        default=None,
        help="Optional local SCImagoJR / Scopus Source List CSV for offline Q1-Q4 lookup.",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_find = sub.add_parser("find", help="Find target journals by topic/keywords")
    p_find.add_argument("--query", required=True, help="Research topic or keywords")
    p_find.add_argument("--limit", type=int, default=8, help="Max journals (1-20)")
    p_find.add_argument(
        "--oa",
        default="any",
        choices=["any", "oa_only", "no_apc", "hybrid"],
        help="Open Access / APC preference",
    )
    p_find.add_argument("--max-apc", type=int, default=None, help="Max APC in USD (for OA)")
    p_find.add_argument("--format", default="json", choices=["json", "markdown"])

    p_lookup = sub.add_parser("lookup", help="Look up a single journal by name or ISSN")
    p_lookup.add_argument("--name", default=None, help="Journal name")
    p_lookup.add_argument("--issn", default=None, help="Journal ISSN (e.g. 2772-9125)")
    p_lookup.add_argument("--format", default="json", choices=["json", "markdown"])

    p_ms = sub.add_parser(
        "from-manuscript",
        help="Extract profile from a manuscript file and find matching journals",
    )
    p_ms.add_argument("--file", required=True, help="Path to Markdown/text manuscript")
    p_ms.add_argument("--limit", type=int, default=8, help="Max journals (1-20)")
    p_ms.add_argument(
        "--oa",
        default="any",
        choices=["any", "oa_only", "no_apc", "hybrid"],
    )
    p_ms.add_argument("--max-apc", type=int, default=None)
    p_ms.add_argument("--format", default="json", choices=["json", "markdown"])

    args = parser.parse_args(argv)
    try:
        finder = ScopusJournalFinder(sjr_csv_path=args.sjr_csv)
        if args.cmd == "find":
            out = finder.find_target_journals(
                args.query,
                limit=args.limit,
                oa_preference=args.oa,
                max_apc_usd=args.max_apc,
            )
            if args.format == "markdown":
                print(out["markdown_table"])
            else:
                print(json.dumps(out, indent=2, ensure_ascii=False))
        elif args.cmd == "lookup":
            out = finder.lookup_journal(name=args.name, issn=args.issn)
            if args.format == "markdown":
                print(out.get("markdown_table") or "Journal not found.")
            else:
                print(json.dumps(out, indent=2, ensure_ascii=False))
        else:
            profile = extract_manuscript_profile_from_file(args.file)
            queries = profile["suggested_queries"]
            res = finder.find_target_journals(
                queries[0],
                limit=args.limit,
                oa_preference=args.oa,
                max_apc_usd=args.max_apc,
                extra_queries=queries[1:],
            )
            res["manuscript_profile"] = profile
            if args.format == "markdown":
                print(res["markdown_table"])
            else:
                print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0
    except JournalFinderError as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
