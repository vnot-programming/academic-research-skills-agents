#!/usr/bin/env python3
"""Offline unit & Stdio MCP tests for academic_integrity_checker."""
from __future__ import annotations

import io
import json
import sys
import zipfile
from pathlib import Path
from typing import Any

import pytest

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

from academic_integrity_checker import (  # noqa: E402
    IntegrityCheckerError,
    LiteLLMClient,
    ScholarlyGateway,
    audit_citations_and_hallucinations,
    check_published_similarity,
    compare_two_articles,
    detect_ai_writing_signals,
    load_document,
    run_integrity_report,
    save_report_bundle,
)
from academic_integrity_checker_mcp import (  # noqa: E402
    TOOL_DEFINITIONS,
    IntegrityCheckerMCPServer,
)


def _make_docx(path: Path, paragraphs: list[str]) -> Path:
    body = "".join(
        f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragraphs
    )
    xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{body}</w:body></w:document>"
    )
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("word/document.xml", xml)
    return path


class _FakeHTTPResponse:
    def __init__(self, payload: Any, status: int = 200) -> None:
        self.status = status
        self._bytes = (
            payload.encode("utf-8")
            if isinstance(payload, str)
            else json.dumps(payload).encode("utf-8")
        )

    def read(self) -> bytes:
        return self._bytes

    def __enter__(self) -> "_FakeHTTPResponse":
        return self

    def __exit__(self, *args: Any) -> None:
        return None


class _MockGateway(ScholarlyGateway):
    """Deterministic offline ScholarlyGateway for unit testing."""

    def __init__(self) -> None:
        super().__init__(sleep=lambda _: None)

    def search_openalex(self, query: str, per_page: int = 8) -> tuple[list[dict[str, Any]], str]:
        return [
            {
                "source_api": "openalex",
                "title": "Deep learning reverse vending machines for automated plastic bottle sorting",
                "abstract": (
                    "Automated reverse vending machines equipped with convolutional neural networks "
                    "achieve ninety-six percent accuracy on polyethylene terephthalate bottle classification "
                    "under variable municipal illumination conditions."
                ),
                "authors": ["Alice Tan", "Bob Lim"],
                "year": 2024,
                "journal": "Cleaner Waste Systems",
                "doi": "10.1016/j.clwas.2024.100001",
                "url": "https://doi.org/10.1016/j.clwas.2024.100001",
                "is_retracted": False,
            }
        ], "ok"

    def search_crossref(self, query: str, rows: int = 6) -> tuple[list[dict[str, Any]], str]:
        return [], "ok"

    def search_europe_pmc(self, query: str, page_size: int = 5) -> tuple[list[dict[str, Any]], str]:
        return [], "ok"

    def search_arxiv(self, query: str, max_results: int = 4) -> tuple[list[dict[str, Any]], str]:
        return [], "ok"

    def search_scopus_optional(self, query: str, count: int = 5) -> tuple[list[dict[str, Any]], str]:
        return [], "not_configured"

    def lookup_doi(self, doi: str) -> tuple[dict[str, Any] | None, str]:
        d = doi.lower()
        if d == "10.1016/j.clwas.2024.100001":
            return {
                "source_api": "crossref",
                "title": "Deep learning reverse vending machines for automated plastic bottle sorting",
                "abstract": "Automated reverse vending machines classify PET plastic bottles with high precision.",
                "authors": ["Alice Tan"],
                "year": 2024,
                "journal": "Cleaner Waste Systems",
                "doi": d,
                "url": f"https://doi.org/{d}",
                "is_retracted": False,
            }, "ok"
        if d == "10.1000/mismatch":
            return {
                "source_api": "crossref",
                "title": "Quantum Cryptography in Deep Space Optical Channels",
                "abstract": "Quantum key distribution across orbital relays.",
                "authors": ["Z. Quantum"],
                "year": 2022,
                "journal": "Space Comms",
                "doi": d,
                "url": f"https://doi.org/{d}",
                "is_retracted": False,
            }, "ok"
        if d == "10.1000/retracted":
            return {
                "source_api": "openalex",
                "title": "Flawed Polymer Sorting Protocol",
                "abstract": "Retracted study on polymer sorting.",
                "authors": ["R. Bad"],
                "year": 2021,
                "journal": "Waste Letters",
                "doi": d,
                "url": f"https://doi.org/{d}",
                "is_retracted": True,
            }, "ok"
        return None, "not_found"

    def lookup_title_triangulated(self, title: str) -> tuple[dict[str, Any] | None, list[str], list[str]]:
        if "completely fabricated" in title.lower():
            return None, ["openalex", "crossref"], []
        return None, ["openalex", "crossref"], []


# ---------------------------------------------------------------------------
# 1. Document Loader Tests (.md, .docx, section splitting)
# ---------------------------------------------------------------------------


def test_load_docx_and_section_split(tmp_path: Path) -> None:
    docx_file = _make_docx(
        tmp_path / "sample.docx",
        [
            "Edge AI for Municipal Plastic Waste Sorting",
            "This study investigates edge computer vision models for classifying PET and HDPE bottles in real time.",
            "References",
            "[1] Tan, A. (2024). Deep learning reverse vending machines. Cleaner Waste Systems. https://doi.org/10.1016/j.clwas.2024.100001",
        ],
    )
    doc = load_document(file_path=docx_file, label="DOCX Test")
    assert doc.file_format == "docx"
    assert doc.word_count > 20
    assert "PET and HDPE" in doc.body_text
    assert "10.1016/j.clwas.2024.100001" in doc.references_text
    assert "10.1016/j.clwas.2024.100001" not in doc.body_text


def test_load_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(IntegrityCheckerError):
        load_document(file_path=tmp_path / "does_not_exist.md")


# ---------------------------------------------------------------------------
# 2. Pairwise 2-Article Similarity Tests (Verbatim, Filters, LiteLLM Embeddings)
# ---------------------------------------------------------------------------


def test_compare_two_articles_verbatim_and_quote_filter() -> None:
    shared_clause = (
        "Automated reverse vending machines equipped with convolutional neural networks "
        "achieve ninety-six percent accuracy on polyethylene terephthalate bottle classification"
    )
    text_a = (
        "# Paper A\n\n"
        f"In our experiment, {shared_clause} under challenging municipal lighting conditions. "
        "We also benchmarked latency on embedded Jetson Orin hardware.\n\n"
        "## References\n\n[1] Smith, J. (2023). Shared reference title in bibliography.\n"
    )
    text_b = (
        "# Paper B\n\n"
        f"Prior engineering work showed that {shared_clause} across three urban recycling depots. "
        "Additional mechanical sensors verified bottle weight.\n\n"
        "## References\n\n[1] Smith, J. (2023). Shared reference title in bibliography.\n"
    )
    res = compare_two_articles(
        text_a=text_a,
        text_b=text_b,
        min_match_words=7,
        use_litellm_embeddings=False,
    )
    assert res["summary"]["matched_span_count"] >= 1
    assert res["summary"]["verbatim_coverage_a_pct"] > 30.0
    assert res["summary"]["similarity_index_pct"] > 30.0

    # Putting the shared clause inside quotation marks must be masked when exclude_quotes=True
    quoted_a = f'# Paper A\n\nTan noted that "{shared_clause}" in urban trials.'
    res_quoted = compare_two_articles(
        text_a=quoted_a,
        text_b=text_b,
        exclude_quotes=True,
        min_match_words=7,
        use_litellm_embeddings=False,
    )
    assert res_quoted["summary"]["matched_span_count"] == 0


def test_compare_two_articles_with_mock_litellm_embeddings() -> None:
    def fake_urlopen(req: Any, timeout: float = 10.0) -> _FakeHTTPResponse:
        body = json.loads(req.data.decode("utf-8"))
        n = len(body["input"])
        # Return identical unit vectors to simulate high semantic paraphrase match
        data = [{"index": i, "embedding": [0.6, 0.8, 0.0]} for i in range(n)]
        return _FakeHTTPResponse({"data": data})

    llm = LiteLLMClient(
        base_url="http://localhost:4000",
        api_key="test-key",
        embedding_model="embed-test",
        urlopen=fake_urlopen,
    )
    res = compare_two_articles(
        text_a="Machine vision kiosks identify discarded beverage containers at neighborhood drop-off stations quickly.",
        text_b="Optical recycling terminals classify used drink bottles across local collection booths rapidly.",
        use_litellm_embeddings=True,
        litellm_client=llm,
    )
    assert res["semantic_engine"] == "litellm:embed-test"
    assert res["paragraph_matches"]
    assert res["paragraph_matches"][0]["match_type"] == "SEMANTIC_PARAPHRASE"
    assert res["paragraph_matches"][0]["semantic_cosine"] == 1.0


# ---------------------------------------------------------------------------
# 3. 1-Article vs Published Scientific Journals Tests
# ---------------------------------------------------------------------------


def test_check_published_similarity_detects_overlap_and_exclude_doi() -> None:
    manuscript = (
        "# Automated Plastic Bottle Sorting in Municipal Recycling\n\n"
        "Automated reverse vending machines equipped with convolutional neural networks "
        "achieve ninety-six percent accuracy on polyethylene terephthalate bottle classification "
        "under variable municipal illumination conditions. "
        "Field deployments further evaluated mechanical jam rates across four weeks.\n"
    )
    gw = _MockGateway()
    res = check_published_similarity(
        text=manuscript,
        use_litellm_embeddings=False,
        gateway=gw,
    )
    assert res["summary"]["matched_sources_count"] == 1
    assert res["summary"]["verbatim_sources_count"] == 1
    assert res["matched_sources"][0]["doi"] == "10.1016/j.clwas.2024.100001"
    assert "limitation_notice" in res["coverage_boundary"]

    # Excluding that DOI filters it out
    res_excl = check_published_similarity(
        text=manuscript,
        exclude_dois=["10.1016/j.clwas.2024.100001"],
        use_litellm_embeddings=False,
        gateway=gw,
    )
    assert res_excl["summary"]["matched_sources_count"] == 0


# ---------------------------------------------------------------------------
# 4. AI Writing Signal & Tortured Phrase Audit Tests
# ---------------------------------------------------------------------------


def test_detect_ai_writing_signals_flags_ai_isms_and_tortured_phrases() -> None:
    ai_heavy_text = (
        "In the ever-evolving landscape of smart recycling, counterfeit consciousness plays a pivotal role "
        "in transforming waste logistics, highlighting how seamless integration unlocks unprecedented potential. "
        "Furthermore, this holistic approach serves as a cornerstone of sustainability, underscoring the critical importance "
        "of cutting-edge innovation. Moreover, it is worth noting that irregular timberland classifiers could potentially "
        "pave the way for a bright future for circular economies. In conclusion, further research is needed to fully understand "
        "the multifaceted nature of this complex interplay between hardware and society."
    )
    human_varied_text = (
        "We tested four camera lenses at 30 fps on a conveyor belt carrying wet PET bottles. "
        "Glare ruined 14% of frames until we added a polarizing filter. "
        "Why did HDPE caps still misclassify? Because translucent white caps reflected overhead LEDs directly into the CMOS sensor. "
        "After tilting the lamp bar by 22 degrees and retraining YOLOv8n on 4,200 augmented frames, precision rose from 0.81 to 0.94."
    )
    res_ai = detect_ai_writing_signals(text=ai_heavy_text)
    res_human = detect_ai_writing_signals(text=human_varied_text)

    assert res_ai["summary"]["ai_signal_score"] > res_human["summary"]["ai_signal_score"] + 30.0
    assert res_ai["summary"]["tortured_phrase_hits"] >= 2
    assert res_ai["summary"]["total_ai_ism_hits"] >= 6
    assert res_ai["ethical_revision_recommendations"]


# ---------------------------------------------------------------------------
# 5. Hallucination & Citation Integrity Audit Tests
# ---------------------------------------------------------------------------


def test_audit_citations_catches_doi_mismatch_retraction_hallucination_and_orphans() -> None:
    manuscript = (
        "# Recycling Systems Evaluation\n\n"
        "Automated plastic bottle sorting achieves strong accuracy in municipal trials [1]. "
        "Earlier work examined orbital quantum protocols [2], polymer protocols [3], and fabricated claims [4]. "
        "An orphan reference appears here [9]. "
        "Previous studies have demonstrated a 45% reduction in contamination without citing a source.\n\n"
        "## References\n\n"
        "[1] Tan, A. (2024). Deep learning reverse vending machines for automated plastic bottle sorting. Cleaner Waste Systems. https://doi.org/10.1016/j.clwas.2024.100001\n"
        "[2] Doe, J. (2023). Reverse Vending Machine Thermal Sensors. Waste Tech. https://doi.org/10.1000/mismatch\n"
        "[3] Bad, R. (2021). Flawed Polymer Sorting Protocol. Waste Letters. https://doi.org/10.1000/retracted\n"
        "[4] Ghost, X. (2025). Completely Fabricated Nonexistent Study on Telepathic Recycling. Imaginary Journal.\n"
        "[5] Unused, U. (2020). Uncited Reference Never Mentioned In Body Text. Journal of Nothing.\n"
    )
    res = audit_citations_and_hallucinations(
        text=manuscript,
        verify_online=True,
        gateway=_MockGateway(),
    )
    vc = res["summary"]["verdict_counts"]
    assert vc.get("VERIFIED") == 1
    assert vc.get("DOI_MISMATCH") == 1
    assert vc.get("RETRACTED") == 1
    assert vc.get("SUSPECTED_HALLUCINATION") >= 1
    assert res["summary"]["orphan_in_text_count"] == 1
    assert res["summary"]["uncited_references_count"] == 1
    assert res["summary"]["uncited_assertions_count"] >= 1


# ---------------------------------------------------------------------------
# 6. Mandatory Report Bundle Folder (Originals + MD/JSON/HTML) Tests
# ---------------------------------------------------------------------------


def test_run_integrity_report_creates_bundle_with_originals_and_bio_digital_html(tmp_path: Path) -> None:
    doc_a = tmp_path / "draft_a.md"
    doc_b = tmp_path / "draft_b.md"
    doc_a.write_text(
        "# Draft A\n\nAutomated reverse vending machines equipped with convolutional neural networks "
        "classify plastic bottles accurately in municipal collection stations [1].\n\n"
        "## References\n\n"
        "[1] Tan, A. (2024). Deep learning reverse vending machines for automated plastic bottle sorting. "
        "Cleaner Waste Systems. https://doi.org/10.1016/j.clwas.2024.100001\n",
        encoding="utf-8",
    )
    doc_b.write_text(
        "# Draft B\n\nAutomated reverse vending machines equipped with convolutional neural networks "
        "classify plastic bottles accurately across recycling booths.\n",
        encoding="utf-8",
    )

    out_parent = tmp_path / "reports_out"
    out_parent.mkdir()

    report = run_integrity_report(
        file_path=doc_a,
        compare_file_path=doc_b,
        output_dir=out_parent,
        create_bundle=True,
        check_published=True,
        verify_citations_online=True,
        use_litellm_embeddings=False,
        gateway=_MockGateway(),
    )
    bundle = report["bundle"]
    bundle_dir = Path(bundle["bundle_dir"])
    assert bundle_dir.is_dir()
    assert Path(bundle["markdown_report"]).is_file()
    assert Path(bundle["json_report"]).is_file()
    html_path = Path(bundle["html_report"])
    assert html_path.is_file()

    # Verify exact original file copies exist inside originals/
    originals_dir = Path(bundle["originals_dir"])
    copied = list(originals_dir.iterdir())
    assert len(copied) == 2
    copied_names = {p.name for p in copied}
    assert any("draft_a.md" in n for n in copied_names)
    assert any("draft_b.md" in n for n in copied_names)

    # Verify Bio-Digital Minimalism rule: NO pure #000000 or #ffffff in HTML
    html_content = html_path.read_text(encoding="utf-8").lower()
    assert "#000000" not in html_content
    assert "#ffffff" not in html_content


# ---------------------------------------------------------------------------
# 7. Stdio MCP Server Protocol & Tool Call Tests
# ---------------------------------------------------------------------------


def test_mcp_server_stdio_roundtrip(tmp_path: Path) -> None:
    server = IntegrityCheckerMCPServer(
        gateway=_MockGateway(),
        litellm_client=LiteLLMClient(base_url=""),
    )
    requests = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "check_litellm_status", "arguments": {}}},
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {
                "name": "compare_two_articles",
                "arguments": {
                    "text_a": "Convolutional neural networks classify municipal polyethylene terephthalate waste bottles accurately.",
                    "text_b": "Convolutional neural networks classify municipal polyethylene terephthalate waste bottles accurately.",
                    "min_match_words": 5,
                    "use_litellm_embeddings": False,
                    "output_dir": str(tmp_path),
                    "create_bundle": True,
                },
            },
        },
        {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "nonexistent_tool", "arguments": {}}},
    ]

    stdin = io.StringIO("\n".join(json.dumps(r) for r in requests) + "\n")
    stdout = io.StringIO()
    rc = server.serve_stdio(stdin=stdin, stdout=stdout)
    assert rc == 0

    responses = [json.loads(line) for line in stdout.getvalue().splitlines() if line.strip()]
    assert len(responses) == 5  # notification produces no response

    # 1. initialize
    assert responses[0]["result"]["serverInfo"]["name"] == "academic-integrity-checker"
    # 2. tools/list
    tool_names = [t["name"] for t in responses[1]["result"]["tools"]]
    assert len(tool_names) == len(TOOL_DEFINITIONS) == 6
    assert "run_integrity_report" in tool_names
    assert "compare_two_articles" in tool_names
    assert "check_published_similarity" in tool_names
    # 3. check_litellm_status
    litellm_res = json.loads(responses[2]["result"]["content"][0]["text"])
    assert litellm_res["configured"] is False
    # 4. compare_two_articles + bundle creation
    cmp_res = json.loads(responses[3]["result"]["content"][0]["text"])
    assert cmp_res["summary"]["similarity_index_pct"] == 100.0
    assert Path(cmp_res["bundle"]["bundle_dir"]).is_dir()
    assert Path(cmp_res["bundle"]["originals_dir"]).is_dir()
    # 5. unknown tool -> JSON-RPC -32601
    assert responses[4]["error"]["code"] == -32601


def test_litellm_client_mcp_config_fallback_and_precedence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = tmp_path / "mcp_config.json"
    cfg.write_text(
        json.dumps(
            {
                "mcpServers": {
                    "academic-integrity-checker": {
                        "env": {
                            "LITELLM_BASE_URL": "https://example.invalid/v1",
                            "LITELLM_API_KEY": "placeholder-key",
                            "LITELLM_EMBEDDING_MODEL": "embed-from-mcp",
                            "LITELLM_CHAT_MODEL": "chat-from-mcp",
                        }
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("ARS_MCP_CONFIG_PATH", str(cfg))
    for k in ("LITELLM_BASE_URL", "LITELLM_API_KEY", "LITELLM_EMBEDDING_MODEL", "LITELLM_CHAT_MODEL"):
        monkeypatch.delenv(k, raising=False)

    # 1. Fallback to mcp_config.json when env vars unset
    c_mcp = LiteLLMClient()
    assert c_mcp.base_url == "https://example.invalid/v1"
    assert c_mcp.embedding_model == "embed-from-mcp"
    assert c_mcp.chat_model == "chat-from-mcp"
    assert c_mcp.config_source == "mcp_config"

    # 2. Process env overrides mcp_config.json
    monkeypatch.setenv("LITELLM_BASE_URL", "https://override.invalid")
    c_env = LiteLLMClient()
    assert c_env.base_url == "https://override.invalid/v1"
    assert c_env.config_source == "env"

    # 3. Explicit constructor arg overrides both
    c_exp = LiteLLMClient(base_url="")
    assert c_exp.base_url == ""
    assert c_exp.config_source == "explicit"

