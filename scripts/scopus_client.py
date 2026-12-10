#!/usr/bin/env python3
"""Minimal Elsevier Scopus Search API client wrapper.

Implements the lookup and systematic search contract documented at
`academic-deep-research/references/scopus_api_protocol.md`. Supports:
  - DOI-first lookup with mandatory 0.70 title similarity cross-check
    (DOI_MISMATCH pattern),
  - exact-normalized title search fallback (#431 exact-title-or-bust gate),
  - Boolean Scopus Search (`TITLE-ABS-KEY(...)`) for systematic reviews,
  - rate-limit pacing, 429 quota/burst handling, and 5xx graceful degradation.

Extended by vnot-programming (https://saweria.co/vnot01) under CC BY-NC 4.0
attribution to Cheng-I Wu / Imbad0202 (academic-research-skills).
"""
from __future__ import annotations

import argparse
import http.client
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Mapping

try:
    from _text_similarity import (
        _BACKOFF_SECONDS,
        _MAX_RETRIES,
        _TITLE_SIMILARITY_THRESHOLD,
        _normalize_title,
        _similarity,
        exact_normalized_title,
        generic_title,
    )
except ImportError:
    from scripts._text_similarity import (
        _BACKOFF_SECONDS,
        _MAX_RETRIES,
        _TITLE_SIMILARITY_THRESHOLD,
        _normalize_title,
        _similarity,
        exact_normalized_title,
        generic_title,
    )


_API_BASE = "https://api.elsevier.com"
_API_HOST = "api.elsevier.com"
_SEARCH_PATH = "/content/search/scopus"
_API_KEY_ENV = "SCOPUS_API_KEY"
_FALLBACK_API_KEY_ENV = "ELSEVIER_API_KEY"
_INST_TOKEN_ENV = "SCOPUS_INSTTOKEN"

# Elsevier standard quota pacing (~9 req/s max; 0.25s keeps generous headroom).
_MIN_INTERVAL = 0.25


def _require_api_url(url: str) -> None:
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "https" or parsed.netloc != _API_HOST:
        redacted = urllib.parse.urlunsplit(
            (parsed.scheme, parsed.netloc, parsed.path, "", "")
        )
        raise ScopusUnavailable(f"Refusing non-Elsevier Scopus URL: {redacted}")


def _quota_exhausted(headers: Any) -> bool:
    if headers is None:
        return False
    value = headers.get("X-RateLimit-Remaining")
    if value is None:
        return False
    try:
        return int(value) == 0
    except (ValueError, TypeError):
        return False


def _extract_year(cover_date: str | None) -> int | None:
    if not cover_date or len(cover_date) < 4:
        return None
    prefix = cover_date[:4]
    return int(prefix) if prefix.isdigit() else None


def _normalize_entry(raw: Mapping[str, Any]) -> dict[str, Any]:
    """Normalize a Scopus Search API entry to an ARS-friendly record."""
    cited_raw = raw.get("citedby-count")
    try:
        cited_by = int(cited_raw) if cited_raw is not None else 0
    except (ValueError, TypeError):
        cited_by = 0

    return {
        "scopus_id": raw.get("dc:identifier") or "",
        "eid": raw.get("eid") or "",
        "title": raw.get("dc:title") or "",
        "creator": raw.get("dc:creator") or "",
        "publication_name": raw.get("prism:publicationName") or "",
        "publication_year": _extract_year(raw.get("prism:coverDate")),
        "cover_date": raw.get("prism:coverDate") or "",
        "doi": raw.get("prism:doi") or "",
        "volume": raw.get("prism:volume") or "",
        "issue": raw.get("prism:issueIdentifier") or "",
        "page_range": raw.get("prism:pageRange") or "",
        "cited_by_count": cited_by,
        "subtype_description": raw.get("subtypeDescription") or "",
        "openaccess": raw.get("openaccessFlag"),
        "raw": dict(raw),
    }


class ScopusUnavailable(Exception):
    """Scopus API degraded or unauthenticated — caller degrades gracefully."""


class ScopusClient:
    """Production Scopus Search + DOI/title verification client.

    Credentials are read from `api_key` argument or environment variables
    `SCOPUS_API_KEY` / `ELSEVIER_API_KEY` (never hardcoded).
    """

    def __init__(
        self,
        api_key: str | None = None,
        inst_token: str | None = None,
    ):
        self._api_key = (
            api_key
            or os.environ.get(_API_KEY_ENV)
            or os.environ.get(_FALLBACK_API_KEY_ENV)
        )
        self._inst_token = inst_token or os.environ.get(_INST_TOKEN_ENV)
        self._min_interval = _MIN_INTERVAL
        self._last_request_at: float | None = None

    def _throttle(self) -> None:
        if self._last_request_at is None:
            return
        elapsed = time.monotonic() - self._last_request_at
        if elapsed < self._min_interval:
            time.sleep(self._min_interval - elapsed)

    def _get(self, path: str, query: Mapping[str, str]) -> dict[str, Any]:
        if not self._api_key:
            raise ScopusUnavailable(
                "Scopus API key not configured (set SCOPUS_API_KEY or ELSEVIER_API_KEY)"
            )

        url = f"{_API_BASE}{path}?{urllib.parse.urlencode(dict(query))}"
        _require_api_url(url)

        headers = {
            "X-ELS-APIKey": self._api_key,
            "Accept": "application/json",
            "User-Agent": "ARS-v3.9.2-Scopus",
        }
        if self._inst_token:
            headers["X-ELS-Insttoken"] = self._inst_token

        req = urllib.request.Request(url, headers=headers)
        self._throttle()
        self._last_request_at = time.monotonic()

        for attempt in range(_MAX_RETRIES + 1):
            try:
                with urllib.request.urlopen(req, timeout=30) as resp:  # nosec B310
                    try:
                        body = resp.read()
                        data = json.loads(body.decode("utf-8"))
                    except (
                        OSError,
                        http.client.HTTPException,
                        UnicodeDecodeError,
                        json.JSONDecodeError,
                    ) as e:
                        raise ScopusUnavailable(
                            f"Scopus response read/parse failed: {e}"
                        ) from e
                    if not isinstance(data, dict) or not data:
                        kind = (
                            "an empty JSON object"
                            if data == {}
                            else f"a JSON {type(data).__name__}"
                        )
                        raise ScopusUnavailable(
                            f"Scopus response is {kind}, not a usable object"
                        )
                    return data
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    return {}
                if e.code in (401, 403):
                    raise ScopusUnavailable(
                        f"Scopus authentication/entitlement error HTTP {e.code}: {e.reason}"
                    ) from e
                if e.code == 429:
                    if _quota_exhausted(e.headers):
                        raise ScopusUnavailable(
                            "Scopus API weekly quota exhausted (X-RateLimit-Remaining: 0)"
                        ) from e
                    if attempt < _MAX_RETRIES:
                        time.sleep(_BACKOFF_SECONDS * (2 ** attempt))
                        self._last_request_at = time.monotonic()
                        continue
                raise ScopusUnavailable(f"Scopus HTTP {e.code}: {e.reason}") from e
            except (OSError, http.client.HTTPException) as e:
                raise ScopusUnavailable(f"Scopus network error: {e}") from e

        raise ScopusUnavailable("Scopus rate limit exhausted after retries")

    def _extract_entries(self, data: Mapping[str, Any]) -> tuple[int, list[dict[str, Any]]]:
        if not data:
            return 0, []
        sr = data.get("search-results")
        if not isinstance(sr, dict):
            raise ScopusUnavailable("Scopus response missing search-results object")
        total_raw = sr.get("opensearch:totalResults", "0")
        try:
            total = int(total_raw)
        except (ValueError, TypeError):
            total = 0
        raw_entries = sr.get("entry")
        if raw_entries is None:
            return total, []
        if not isinstance(raw_entries, list):
            raise ScopusUnavailable("Scopus search-results entry field is not a list")
        cleaned: list[dict[str, Any]] = []
        for item in raw_entries:
            if not isinstance(item, dict):
                raise ScopusUnavailable("Scopus search-results holds a non-object entry")
            # Scopus returns [{"error": "Result set was empty"}] when 0 hits.
            if item.get("error") == "Result set was empty":
                continue
            cleaned.append(_normalize_entry(item))
        return total, cleaned

    def search_scopus(
        self,
        query: str,
        count: int = 25,
        start: int = 0,
        sort: str | None = None,
        view: str = "STANDARD",
    ) -> dict[str, Any]:
        """Execute a Scopus Boolean query (e.g., TITLE-ABS-KEY(...))."""
        if not query or not query.strip():
            return {"total_results": 0, "entries": []}
        params: dict[str, str] = {
            "query": query.strip(),
            "count": str(max(1, min(count, 25))),
            "start": str(max(0, start)),
            "view": view,
        }
        if sort:
            params["sort"] = sort
        data = self._get(_SEARCH_PATH, params)
        total, entries = self._extract_entries(data)
        return {"total_results": total, "entries": entries}

    def doi_lookup_with_title_check(
        self, doi: str, expected_title: str | None,
    ) -> dict[str, Any] | None:
        """DOI lookup in Scopus with mandatory 0.70 title similarity cross-check."""
        if not doi or not doi.strip():
            return None
        clean_doi = doi.strip().replace('"', "")
        reference_title = expected_title or ""
        if not _normalize_title(reference_title):
            return None
        res = self.search_scopus(f'DOI("{clean_doi}")', count=3)
        for cand in res["entries"]:
            cand_title = cand.get("title") or ""
            if not _normalize_title(cand_title):
                continue
            if _similarity(cand_title, reference_title) >= _TITLE_SIMILARITY_THRESHOLD:
                return cand
        return None

    def title_search(
        self, title: str | None, year: int | None = None,
    ) -> dict[str, Any] | None:
        """Title search under the #431 exact-title-or-bust gate."""
        if title is None or not _normalize_title(title):
            return None
        if generic_title(title):
            return None
        safe_title = title.strip().replace('"', " ")
        res = self.search_scopus(f'TITLE("{safe_title}")', count=5)
        scored: list[tuple[dict[str, Any], float]] = []
        for cand in res["entries"]:
            cand_title = cand.get("title") or ""
            sim = _similarity(cand_title, title)
            if sim < _TITLE_SIMILARITY_THRESHOLD:
                continue
            if not exact_normalized_title(title, cand_title):
                continue
            year_match = year is not None and cand.get("publication_year") == year
            score = sim + (0.05 if year_match else 0.0)
            scored.append((cand, score))
        if not scored:
            return None
        scored.sort(key=lambda pair: (-pair[1],))
        return scored[0][0]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Query Elsevier Scopus Search API.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_search = sub.add_parser("search", help="Run a Scopus Boolean query")
    p_search.add_argument("--query", required=True, help="Scopus query string")
    p_search.add_argument("--count", type=int, default=25, help="Results per page (max 25)")
    p_search.add_argument("--start", type=int, default=0, help="Start offset")
    p_search.add_argument("--sort", default=None, help="Scopus sort expression (e.g. -citedby-count)")

    p_doi = sub.add_parser("doi", help="Verify a DOI with title cross-check")
    p_doi.add_argument("--doi", required=True, help="DOI string")
    p_doi.add_argument("--title", required=True, help="Expected article title")

    p_title = sub.add_parser("title", help="Exact-normalized title lookup")
    p_title.add_argument("--title", required=True, help="Article title")
    p_title.add_argument("--year", type=int, default=None, help="Optional publication year tie-breaker")

    args = parser.parse_args(argv)
    client = ScopusClient()
    try:
        if args.cmd == "search":
            out = client.search_scopus(args.query, count=args.count, start=args.start, sort=args.sort)
        elif args.cmd == "doi":
            out = client.doi_lookup_with_title_check(args.doi, args.title)
        else:
            out = client.title_search(args.title, year=args.year)
        print(json.dumps(out, indent=2, ensure_ascii=False))
        return 0
    except ScopusUnavailable as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
