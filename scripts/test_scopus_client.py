#!/usr/bin/env python3
"""Tests for Elsevier Scopus client per academic-deep-research/references/scopus_api_protocol.md."""
from __future__ import annotations

import json
import urllib.error
from unittest.mock import MagicMock, patch

import pytest


def _mock_urlopen_payload(payload: dict):
    mock_response = MagicMock()
    mock_response.read.return_value = json.dumps(payload).encode("utf-8")
    mock_response.__enter__ = MagicMock(return_value=mock_response)
    mock_response.__exit__ = MagicMock(return_value=None)
    return mock_response


def test_missing_api_key_raises_unavailable(monkeypatch):
    from scopus_client import ScopusClient, ScopusUnavailable

    monkeypatch.delenv("SCOPUS_API_KEY", raising=False)
    monkeypatch.delenv("ELSEVIER_API_KEY", raising=False)
    client = ScopusClient()
    with pytest.raises(ScopusUnavailable, match="API key not configured"):
        client.search_scopus('TITLE-ABS-KEY("YOLO")')


def test_search_scopus_normalizes_entries():
    from scopus_client import ScopusClient

    payload = {
        "search-results": {
            "opensearch:totalResults": "1",
            "entry": [{
                "dc:identifier": "SCOPUS_ID:85123456789",
                "eid": "2-s2.0-85123456789",
                "dc:title": "Reverse vending machines in the circular economy",
                "dc:creator": "Fernandes M.E.",
                "prism:publicationName": "Cleaner Waste Systems",
                "prism:coverDate": "2025-12-01",
                "prism:doi": "10.1016/j.clwas.2025.100404",
                "citedby-count": "9",
                "subtypeDescription": "Article",
            }],
        }
    }
    with patch("urllib.request.urlopen", return_value=_mock_urlopen_payload(payload)):
        client = ScopusClient(api_key="test-key")
        res = client.search_scopus('TITLE-ABS-KEY("reverse vending machine")')

    assert res["total_results"] == 1
    assert len(res["entries"]) == 1
    entry = res["entries"][0]
    assert entry["publication_year"] == 2025
    assert entry["doi"] == "10.1016/j.clwas.2025.100404"
    assert entry["cited_by_count"] == 9


def test_search_scopus_handles_empty_result_sentinel():
    from scopus_client import ScopusClient

    payload = {
        "search-results": {
            "opensearch:totalResults": "0",
            "entry": [{"error": "Result set was empty"}],
        }
    }
    with patch("urllib.request.urlopen", return_value=_mock_urlopen_payload(payload)):
        client = ScopusClient(api_key="test-key")
        res = client.search_scopus('TITLE-ABS-KEY("nonexistent-token-xyz")')

    assert res["total_results"] == 0
    assert res["entries"] == []


def test_doi_lookup_matches_and_rejects_mismatch():
    from scopus_client import ScopusClient

    payload = {
        "search-results": {
            "opensearch:totalResults": "1",
            "entry": [{
                "dc:title": "SAM 2: Segment Anything in Images and Videos",
                "prism:coverDate": "2025-01-01",
                "prism:doi": "10.48550/arXiv.2408.00714",
            }],
        }
    }
    with patch("urllib.request.urlopen", return_value=_mock_urlopen_payload(payload)):
        client = ScopusClient(api_key="test-key")
        hit = client.doi_lookup_with_title_check(
            "10.48550/arXiv.2408.00714",
            "SAM 2: Segment Anything in Images and Videos",
        )
        miss = client.doi_lookup_with_title_check(
            "10.48550/arXiv.2408.00714",
            "Completely Different Unrelated Study",
        )

    assert hit is not None
    assert hit["publication_year"] == 2025
    assert miss is None


@pytest.mark.parametrize("title", [None, "", "   ", "---", "Introduction"])
def test_title_search_skips_blank_and_generic_titles(title):
    from scopus_client import ScopusClient

    client = ScopusClient(api_key="test-key")
    client._get = MagicMock()
    assert client.title_search(title) is None
    client._get.assert_not_called()


def test_title_search_exact_match_with_year_tiebreak():
    from scopus_client import ScopusClient

    payload = {
        "search-results": {
            "opensearch:totalResults": "2",
            "entry": [
                {"dc:title": "YOLO-Trash", "prism:coverDate": "2024-01-01", "eid": "old"},
                {"dc:title": "YOLO-Trash", "prism:coverDate": "2026-01-01", "eid": "new"},
            ],
        }
    }
    with patch("urllib.request.urlopen", return_value=_mock_urlopen_payload(payload)):
        client = ScopusClient(api_key="test-key")
        hit = client.title_search("YOLO-Trash", year=2026)

    assert hit is not None
    assert hit["eid"] == "new"


def test_http_401_raises_scopus_unavailable():
    from scopus_client import ScopusClient, ScopusUnavailable

    err = urllib.error.HTTPError(
        url="https://api.elsevier.com/content/search/scopus",
        code=401,
        msg="Unauthorized",
        hdrs={},
        fp=None,
    )
    with patch("urllib.request.urlopen", side_effect=err):
        client = ScopusClient(api_key="bad-key")
        with pytest.raises(ScopusUnavailable, match="401"):
            client.search_scopus('TITLE-ABS-KEY("PET")')


def test_http_429_quota_exhausted_fails_fast():
    from scopus_client import ScopusClient, ScopusUnavailable

    err = urllib.error.HTTPError(
        url="https://api.elsevier.com/content/search/scopus",
        code=429,
        msg="Too Many Requests",
        hdrs={"X-RateLimit-Remaining": "0"},
        fp=None,
    )
    with patch("urllib.request.urlopen", side_effect=err):
        client = ScopusClient(api_key="test-key")
        with pytest.raises(ScopusUnavailable, match="weekly quota exhausted"):
            client.search_scopus('TITLE-ABS-KEY("PET")')
