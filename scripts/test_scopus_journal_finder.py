#!/usr/bin/env python3
"""Offline unit tests for scopus_journal_finder.py and scopus_journal_finder_mcp.py."""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path
from unittest import mock

import pytest

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

import scopus_journal_finder as sjf  # noqa: E402
import scopus_journal_finder_mcp as sjf_mcp  # noqa: E402


def _mock_response(payload: dict) -> mock.MagicMock:
    cm = mock.MagicMock()
    resp = mock.MagicMock()
    resp.read.return_value = json.dumps(payload).encode("utf-8")
    cm.__enter__.return_value = resp
    cm.__exit__.return_value = False
    return cm


def test_require_allowed_url_blocks_ssrf() -> None:
    sjf._require_allowed_url("https://api.openalex.org/sources?search=waste")
    sjf._require_allowed_url("https://api.elsevier.com/content/serial/title?issn=2772-9125")
    sjf._require_allowed_url("https://doaj.org/api/search/journals/issn:2772-9125")

    with pytest.raises(sjf.JournalFinderError):
        sjf._require_allowed_url("http://api.openalex.org/sources")
    with pytest.raises(sjf.JournalFinderError):
        sjf._require_allowed_url("https://169.254.169.254/latest/meta-data/")
    with pytest.raises(sjf.JournalFinderError):
        sjf._require_allowed_url("https://evil.example.com/api")


def test_normalize_issn_and_percentile_to_quartile() -> None:
    assert sjf.normalize_issn("27729125") == "2772-9125"
    assert sjf.normalize_issn("2772-912x") == "2772-912X"
    assert sjf.normalize_issn("bad") == ""

    assert sjf.percentile_to_quartile(92) == "Q1"
    assert sjf.percentile_to_quartile(75.0) == "Q1"
    assert sjf.percentile_to_quartile(60) == "Q2"
    assert sjf.percentile_to_quartile(30) == "Q3"
    assert sjf.percentile_to_quartile(10) == "Q4"
    assert sjf.percentile_to_quartile(-1) is None
    assert sjf.percentile_to_quartile(105) is None


def test_load_sjr_csv_semicolon_and_lookup(tmp_path: Path) -> None:
    csv_file = tmp_path / "scimagojr.csv"
    csv_file.write_text(
        "Rank;Sourceid;Title;Type;Issn;SJR;SJR Best Quartile;H index;Publisher\n"
        "1;21101100;Cleaner Waste Systems;journal;27729125;1,05;Q1;24;Elsevier Ltd\n",
        encoding="utf-8",
    )
    index = sjf.load_sjr_csv(csv_file)
    assert "2772-9125" in index
    rec = index["2772-9125"]
    assert rec["quartile"] == "Q1"
    assert rec["sjr"] == pytest.approx(1.05)
    assert rec["h_index"] == 24


def test_extract_manuscript_profile_and_path_boundary(tmp_path: Path) -> None:
    sample_md = """# Integrating YOLO11 Nano and SAM 2-Tiny for Plastic Bottle RVMs

**Target Journal:** *Cleaner Waste Systems* (Elsevier, Open Access)
**Article Type:** Review Article

## Abstract

Post-consumer PET bottle waste represents a bottleneck in circular-economy recycling systems.

**Keywords:** Reverse Vending Machine; Plastic bottle recycling; YOLO11 Nano; SAM 2-Tiny; Circular economy

## 1. Introduction
Body text here.
"""
    profile = sjf.extract_manuscript_profile(sample_md)
    assert "YOLO11 Nano" in profile["title"]
    assert profile["article_type"] == "Review Article"
    assert profile["current_target_journal"] == "Cleaner Waste Systems (Elsevier, Open Access)"
    assert "Reverse Vending Machine" in profile["keywords"]
    assert len(profile["suggested_queries"]) >= 2

    ms_file = tmp_path / "draft.md"
    ms_file.write_text(sample_md, encoding="utf-8")
    file_profile = sjf.extract_manuscript_profile_from_file(ms_file, allowed_root=tmp_path)
    assert file_profile["source_file"] == str(ms_file.resolve())

    # Boundary check prevents reading outside allowed_root
    other_dir = tmp_path.parent / f"{tmp_path.name}_other"
    other_dir.mkdir(exist_ok=True)
    outside = other_dir / "secret.md"
    outside.write_text("# Secret", encoding="utf-8")
    with pytest.raises(sjf.JournalFinderError):
        sjf.extract_manuscript_profile_from_file(outside, allowed_root=tmp_path)


def test_find_target_journals_enriches_openalex_doaj_and_elsevier() -> None:
    works_group_payload = {
        "group_by": [
            {"key": "https://openalex.org/S4387283211", "count": 42},
        ]
    }
    sources_payload = {
        "results": [
            {
                "id": "https://openalex.org/S4387283211",
                "display_name": "Cleaner Waste Systems",
                "host_organization_name": "Elsevier BV",
                "issn_l": "2772-9125",
                "issn": ["2772-9125"],
                "homepage_url": "https://www.sciencedirect.com/journal/cleaner-waste-systems",
                "is_oa": True,
                "is_in_doaj": True,
                "apc_usd": 2000,
                "summary_stats": {"2yr_mean_citedness": 5.4, "h_index": 24},
                "topics": [{"display_name": "Waste Management and Disposal"}],
            }
        ]
    }
    elsevier_payload = {
        "serial-metadata-response": {
            "entry": [
                {
                    "source-id": "21101100",
                    "dc:title": "Cleaner Waste Systems",
                    "dc:publisher": "Elsevier Ltd",
                    "citeScoreYearInfoList": {
                        "citeScoreCurrentMetric": "6.8",
                        "citeScoreCurrentMetricYear": "2025",
                        "citeScoreYearInfo": [
                            {
                                "citeScoreInformationList": [
                                    {
                                        "citeScoreInfo": [
                                            {
                                                "citeScore": "6.8",
                                                "citeScoreSubjectRank": [
                                                    {"percentile": "86"}
                                                ],
                                            }
                                        ]
                                    }
                                ]
                            }
                        ],
                    },
                    "SJRList": {"SJR": [{"$": "1.05"}]},
                    "SNIPList": {"SNIP": [{"$": "1.42"}]},
                }
            ]
        }
    }
    doaj_payload = {
        "results": [
            {
                "bibjson": {
                    "apc": {
                        "has_apc": True,
                        "max": [{"price": 2100, "currency": "USD"}],
                    },
                    "publication_time_weeks": 11,
                    "ref": {"journal": "https://www.sciencedirect.com/journal/cleaner-waste-systems"},
                    "publisher": {"name": "Elsevier"},
                }
            }
        ]
    }

    def fake_urlopen(req, timeout=20):
        url = req.full_url
        if "api.openalex.org/works" in url:
            return _mock_response(works_group_payload)
        if "api.openalex.org/sources" in url:
            return _mock_response(sources_payload)
        if "api.elsevier.com/content/serial/title" in url:
            return _mock_response(elsevier_payload)
        if "doaj.org/api/search/journals" in url:
            return _mock_response(doaj_payload)
        raise AssertionError(f"Unexpected URL: {url}")

    finder = sjf.ScopusJournalFinder(scopus_api_key="test-key")
    with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
        res = finder.find_target_journals("plastic bottle reverse vending machine", limit=5)

    assert res["total_candidates"] == 1
    assert res["scopus_api_configured"] is True
    j = res["journals"][0]
    assert j["nama_jurnal"] == "Cleaner Waste Systems"
    assert j["quartile_code"] == "Q1"
    assert "Q1 (CiteScore 6.8, P86)" == j["kuartil_scopus"]
    assert "USD 2,100 (Gold OA — DOAJ)" == j["estimasi_apc"]
    assert "~11 minggu (DOAJ: submit→publish)" == j["durasi_accepting"]
    assert j["verification_gaps"] == []
    assert "| Nama Jurnal | Penerbit | Kuartil (Scopus) | Estimasi APC* | Durasi Accepting | URL |" in res["markdown_table"]


def test_mcp_server_initialize_list_and_call() -> None:
    fake_finder = mock.MagicMock(spec=sjf.ScopusJournalFinder)
    fake_finder.find_target_journals.return_value = {
        "query": "waste sorting",
        "total_candidates": 1,
        "journals": [{"nama_jurnal": "Waste Management"}],
        "markdown_table": "| Nama Jurnal | ...",
    }
    server = sjf_mcp.JournalFinderMCPServer(finder=fake_finder)

    init_resp = server.handle_request({
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {"protocolVersion": "2025-03-26"},
    })
    assert init_resp is not None
    assert init_resp["result"]["serverInfo"]["name"] == "academic-journal-finder"

    # Notification produces no response
    assert server.handle_request({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None

    list_resp = server.handle_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    assert list_resp is not None
    tool_names = {t["name"] for t in list_resp["result"]["tools"]}
    assert {
        "find_target_journals",
        "lookup_journal_metrics",
        "extract_manuscript_profile",
        "search_scopus_articles",
    } <= tool_names

    call_resp = server.handle_request({
        "jsonrpc": "2.0",
        "id": 3,
        "method": "tools/call",
        "params": {
            "name": "find_target_journals",
            "arguments": {"query": "waste sorting", "limit": 5, "oa_preference": "any"},
        },
    })
    assert call_resp is not None
    assert call_resp["result"]["isError"] is False
    parsed = json.loads(call_resp["result"]["content"][0]["text"])
    assert parsed["total_candidates"] == 1

    # Invalid oa_preference returns MCP tool error instead of crashing
    bad_resp = server.handle_request({
        "jsonrpc": "2.0",
        "id": 4,
        "method": "tools/call",
        "params": {
            "name": "find_target_journals",
            "arguments": {"query": "waste sorting", "oa_preference": "invalid_mode"},
        },
    })
    assert bad_resp is not None
    assert bad_resp["result"]["isError"] is True

    # Stdio transport smoke test
    stdin = io.StringIO(json.dumps({"jsonrpc": "2.0", "id": 9, "method": "ping"}) + "\n")
    stdout = io.StringIO()
    assert server.serve_stdio(stdin=stdin, stdout=stdout) == 0
    ping_out = json.loads(stdout.getvalue().strip())
    assert ping_out == {"jsonrpc": "2.0", "id": 9, "result": {}}
