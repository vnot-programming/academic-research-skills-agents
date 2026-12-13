#!/usr/bin/env python3
"""Zero-dependency Stdio MCP Server for Academic Integrity Checker (Turnitin-style).

Implements the Model Context Protocol (JSON-RPC 2.0 over newline-delimited
stdio, compatible with MCP protocol versions 2024-11-05 and 2025-03-26) using
only the Python Standard Library.

Exposed MCP Tools:
  - `compare_two_articles`: Compare 2 articles (.md/.txt/.docx/.pdf or raw text)
    for verbatim spans, k-shingling/Winnowing overlap, mosaic/paraphrase TF-IDF,
    and optional LiteLLM semantic embeddings; saves a report bundle folder with
    copies of both originals + MD/JSON/HTML reports.
  - `check_published_similarity`: Compare 1 article against live published
    scientific journals (OpenAlex, Crossref, Europe PMC, arXiv, optional Scopus,
    optional LiteLLM embeddings) with explicit coverage-boundary disclosure.
  - `detect_ai_writing_signals`: Heuristic stylometry (burstiness, MATTR-50),
    academic AI-ism lexicon, tortured-phrase detection, and ethical academic
    revision recommendations (with optional LiteLLM advisory auditor).
  - `audit_citations_and_hallucinations`: Reconcile in-text vs References,
    verify DOIs & titles across Crossref + OpenAlex, flag DOI mismatches,
    suspected hallucinations, retractions, claim-vs-abstract drift, and uncited
    empirical assertions.
  - `run_integrity_report`: Full Turnitin-style end-to-end audit combining all
    pillars (and optional 2nd comparison article) and saving a dedicated new
    folder containing `originals/` + `integrity_report.md` + `.json` + `.html`.
  - `check_litellm_status`: Inspect OpenAI-compatible LiteLLM gateway
    connectivity (`LITELLM_BASE_URL`) and available models.

Environment Variables (never hardcoded):
  - `LITELLM_BASE_URL`: OpenAI-compatible LiteLLM base URL (e.g. `http://host:4000/v1`)
  - `LITELLM_API_KEY`: Optional Bearer API key for LiteLLM
  - `LITELLM_EMBEDDING_MODEL`: Optional model alias for `/v1/embeddings`
  - `LITELLM_CHAT_MODEL`: Optional model alias for `/v1/chat/completions`
  - `OPENALEX_MAILTO` / `CROSSREF_POLITE_EMAIL`: Optional polite-pool email
  - `SCOPUS_API_KEY` / `ELSEVIER_API_KEY`: Optional Elsevier Scopus Search key

Extended by vnot-programming (https://saweria.co/vnot01) under CC BY-NC 4.0
attribution to Cheng-I Wu / Imbad0202 (academic-research-skills).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Mapping, TextIO

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

from academic_integrity_checker import (  # noqa: E402
    ENGINE_VERSION,
    IntegrityCheckerError,
    LiteLLMClient,
    ScholarlyGateway,
    audit_citations_and_hallucinations,
    check_published_similarity,
    compare_two_articles,
    detect_ai_writing_signals,
    render_markdown_report,
    run_integrity_report,
    save_report_bundle,
)

SERVER_NAME = "academic-integrity-checker"
SERVER_VERSION = ENGINE_VERSION
SUPPORTED_PROTOCOL_VERSIONS = ("2025-03-26", "2024-11-05")

TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "compare_two_articles",
        "description": (
            "Compare 2 academic articles (.md, .txt, .docx, .pdf, or raw text) "
            "using Turnitin-style multi-layer similarity: contiguous verbatim spans, "
            "k-shingling/Winnowing, paragraph TF-IDF cosine (mosaic/paraphrase), and "
            "optional OpenAI-compatible LiteLLM embeddings. By default creates a new "
            "report bundle folder containing copies of both original files and "
            "integrity_report.md/.json/.html."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "file_a": {"type": "string", "description": "Absolute path to Article A (.md/.txt/.docx/.pdf)."},
                "text_a": {"type": "string", "description": "Raw text for Article A (if file_a is omitted)."},
                "file_b": {"type": "string", "description": "Absolute path to Article B (.md/.txt/.docx/.pdf)."},
                "text_b": {"type": "string", "description": "Raw text for Article B (if file_b is omitted)."},
                "exclude_quotes": {"type": "boolean", "default": True},
                "exclude_bibliography": {"type": "boolean", "default": True},
                "min_match_words": {"type": "integer", "minimum": 4, "maximum": 50, "default": 7},
                "use_litellm_embeddings": {"type": "boolean", "default": True},
                "create_bundle": {"type": "boolean", "default": True, "description": "Create a new folder containing copies of both originals + MD/JSON/HTML reports."},
                "output_dir": {"type": "string", "description": "Optional parent directory for the new report bundle folder."},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "check_published_similarity",
        "description": (
            "Compare 1 manuscript against live published scientific journals across "
            "OpenAlex (reconstructed abstracts), Crossref, Europe PMC, arXiv, optional "
            "Elsevier Scopus, and optional LiteLLM embeddings. Returns ranked matched "
            "published sources with DOI/URL, match type, verbatim spans, explicit "
            "coverage-boundary disclosure, and optionally saves a report bundle folder."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "file_path": {"type": "string", "description": "Absolute path to target manuscript (.md/.txt/.docx/.pdf)."},
                "text": {"type": "string", "description": "Raw manuscript text (if file_path is omitted)."},
                "max_probes": {"type": "integer", "minimum": 2, "maximum": 12, "default": 6},
                "min_match_words": {"type": "integer", "minimum": 4, "maximum": 30, "default": 6},
                "exclude_quotes": {"type": "boolean", "default": True},
                "exclude_bibliography": {"type": "boolean", "default": True},
                "exclude_dois": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional DOIs to exclude (e.g., author's own preprint).",
                },
                "use_litellm_embeddings": {"type": "boolean", "default": True},
                "create_bundle": {"type": "boolean", "default": True},
                "output_dir": {"type": "string", "description": "Optional parent directory for the new report bundle folder."},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "detect_ai_writing_signals",
        "description": (
            "Audit a manuscript for heuristic AI-writing signals: burstiness (sentence-length CV), "
            "MATTR-50 lexical diversity, multi-category academic AI-ism markers, tortured phrases "
            "(paraphrase-spinner artifacts), and actionable ethical academic revision advice. "
            "Explicitly reports transparent heuristic signals (never a proprietary Turnitin score)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "file_path": {"type": "string", "description": "Absolute path to target manuscript."},
                "text": {"type": "string", "description": "Raw manuscript text (if file_path is omitted)."},
                "exclude_bibliography": {"type": "boolean", "default": True},
                "use_litellm_judge": {"type": "boolean", "default": False, "description": "Optional advisory style review via LiteLLM chat model."},
                "create_bundle": {"type": "boolean", "default": False},
                "output_dir": {"type": "string"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "audit_citations_and_hallucinations",
        "description": (
            "Audit in-text citations and bibliography for orphan/uncited references, "
            "verify DOIs and titles online via Crossref & OpenAlex to catch suspected "
            "hallucinated references, DOI mismatches, metadata mismatches, and retracted "
            "papers, plus claim-vs-abstract grounding advisories and uncited empirical claims."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "file_path": {"type": "string", "description": "Absolute path to target manuscript."},
                "text": {"type": "string", "description": "Raw manuscript text (if file_path is omitted)."},
                "verify_online": {"type": "boolean", "default": True},
                "max_refs_to_verify": {"type": "integer", "minimum": 1, "maximum": 150, "default": 30},
                "create_bundle": {"type": "boolean", "default": False},
                "output_dir": {"type": "string"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "run_integrity_report",
        "description": (
            "Run the complete Turnitin-style Academic Integrity Suite on a manuscript "
            "(Published Journal Similarity + AI Writing Signal Audit + Hallucination & "
            "Citation Verification + optional 2nd comparison article) and automatically "
            "create a dedicated report bundle folder containing copies of the original "
            "file(s) in `originals/` plus `integrity_report.md`, `integrity_report.json`, "
            "and `integrity_report.html`."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "file_path": {"type": "string", "description": "Absolute path to primary manuscript (.md/.txt/.docx/.pdf)."},
                "text": {"type": "string", "description": "Raw manuscript text (if file_path is omitted)."},
                "compare_file_path": {"type": "string", "description": "Optional 2nd article path for pairwise comparison."},
                "compare_text": {"type": "string", "description": "Optional 2nd article raw text."},
                "output_dir": {"type": "string", "description": "Optional parent folder where the new timestamped report bundle folder will be created."},
                "create_bundle": {"type": "boolean", "default": True},
                "check_published": {"type": "boolean", "default": True},
                "verify_citations_online": {"type": "boolean", "default": True},
                "max_probes": {"type": "integer", "minimum": 2, "maximum": 12, "default": 5},
                "max_refs_to_verify": {"type": "integer", "minimum": 1, "maximum": 150, "default": 30},
                "exclude_quotes": {"type": "boolean", "default": True},
                "exclude_bibliography": {"type": "boolean", "default": True},
                "min_match_words": {"type": "integer", "minimum": 4, "maximum": 50, "default": 7},
                "exclude_dois": {"type": "array", "items": {"type": "string"}},
                "use_litellm_embeddings": {"type": "boolean", "default": True},
                "use_litellm_judge": {"type": "boolean", "default": False},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "check_litellm_status",
        "description": (
            "Check connectivity, configuration, and available OpenAI-compatible models "
            "on the configured LiteLLM gateway (`LITELLM_BASE_URL`)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    },
]


def _validate_str(args: Mapping[str, Any], key: str) -> str | None:
    val = args.get(key)
    if val is None:
        return None
    if not isinstance(val, str):
        raise ValueError(f"Field '{key}' must be a string.")
    s = val.strip()
    return s if s else None


def _validate_bool(args: Mapping[str, Any], key: str, default: bool) -> bool:
    val = args.get(key)
    if val is None:
        return default
    if not isinstance(val, bool):
        raise ValueError(f"Field '{key}' must be a boolean.")
    return val


def _validate_int(
    args: Mapping[str, Any],
    key: str,
    default: int,
    minimum: int,
    maximum: int,
) -> int:
    val = args.get(key)
    if val is None:
        return default
    if isinstance(val, bool) or not isinstance(val, int):
        raise ValueError(f"Field '{key}' must be an integer.")
    if val < minimum or val > maximum:
        raise ValueError(f"Field '{key}' must be between {minimum} and {maximum}.")
    return val


def _validate_str_list(args: Mapping[str, Any], key: str) -> list[str]:
    val = args.get(key)
    if val is None:
        return []
    if not isinstance(val, list) or not all(isinstance(x, str) for x in val):
        raise ValueError(f"Field '{key}' must be an array of strings.")
    return [x.strip() for x in val if x.strip()]


class IntegrityCheckerMCPServer:
    """Stateless JSON-RPC 2.0 Stdio MCP server wrapping academic_integrity_checker."""

    def __init__(
        self,
        *,
        gateway: ScholarlyGateway | None = None,
        litellm_client: LiteLLMClient | None = None,
    ) -> None:
        self._gateway = gateway or ScholarlyGateway()
        self._litellm = litellm_client or LiteLLMClient()

    def _call_tool(self, name: str, arguments: Mapping[str, Any]) -> dict[str, Any]:
        if not isinstance(arguments, Mapping):
            raise ValueError("Tool arguments must be a JSON object.")

        if name == "check_litellm_status":
            return self._litellm.check_status()

        if name == "compare_two_articles":
            file_a = _validate_str(arguments, "file_a")
            text_a = _validate_str(arguments, "text_a")
            file_b = _validate_str(arguments, "file_b")
            text_b = _validate_str(arguments, "text_b")
            res = compare_two_articles(
                file_a=file_a,
                text_a=text_a,
                file_b=file_b,
                text_b=text_b,
                exclude_quotes=_validate_bool(arguments, "exclude_quotes", True),
                exclude_bibliography=_validate_bool(arguments, "exclude_bibliography", True),
                min_match_words=_validate_int(arguments, "min_match_words", 7, 4, 50),
                use_litellm_embeddings=_validate_bool(arguments, "use_litellm_embeddings", True),
                litellm_client=self._litellm,
            )
            if _validate_bool(arguments, "create_bundle", True):
                res["bundle"] = save_report_bundle(
                    res,
                    original_files=[("article_a", file_a, text_a), ("article_b", file_b, text_b)],
                    output_dir=_validate_str(arguments, "output_dir"),
                    bundle_prefix="compare_report",
                )
                res["bundle_dir"] = res["bundle"]["bundle_dir"]
            res["markdown_summary"] = render_markdown_report(res)
            return res

        if name == "check_published_similarity":
            fp = _validate_str(arguments, "file_path")
            txt = _validate_str(arguments, "text")
            res = check_published_similarity(
                file_path=fp,
                text=txt,
                max_probes=_validate_int(arguments, "max_probes", 6, 2, 12),
                min_match_words=_validate_int(arguments, "min_match_words", 6, 4, 30),
                exclude_quotes=_validate_bool(arguments, "exclude_quotes", True),
                exclude_bibliography=_validate_bool(arguments, "exclude_bibliography", True),
                exclude_dois=_validate_str_list(arguments, "exclude_dois"),
                use_litellm_embeddings=_validate_bool(arguments, "use_litellm_embeddings", True),
                gateway=self._gateway,
                litellm_client=self._litellm,
            )
            if _validate_bool(arguments, "create_bundle", True):
                res["bundle"] = save_report_bundle(
                    res,
                    original_files=[("primary", fp, txt)],
                    output_dir=_validate_str(arguments, "output_dir"),
                    bundle_prefix="published_similarity",
                )
                res["bundle_dir"] = res["bundle"]["bundle_dir"]
            res["markdown_summary"] = render_markdown_report(res)
            return res

        if name == "detect_ai_writing_signals":
            fp = _validate_str(arguments, "file_path")
            txt = _validate_str(arguments, "text")
            res = detect_ai_writing_signals(
                file_path=fp,
                text=txt,
                exclude_bibliography=_validate_bool(arguments, "exclude_bibliography", True),
                use_litellm_judge=_validate_bool(arguments, "use_litellm_judge", False),
                litellm_client=self._litellm,
            )
            if _validate_bool(arguments, "create_bundle", False):
                res["bundle"] = save_report_bundle(
                    res,
                    original_files=[("primary", fp, txt)],
                    output_dir=_validate_str(arguments, "output_dir"),
                    bundle_prefix="ai_signal_report",
                )
                res["bundle_dir"] = res["bundle"]["bundle_dir"]
            res["markdown_summary"] = render_markdown_report(res)
            return res

        if name == "audit_citations_and_hallucinations":
            fp = _validate_str(arguments, "file_path")
            txt = _validate_str(arguments, "text")
            res = audit_citations_and_hallucinations(
                file_path=fp,
                text=txt,
                verify_online=_validate_bool(arguments, "verify_online", True),
                max_refs_to_verify=_validate_int(arguments, "max_refs_to_verify", 30, 1, 150),
                gateway=self._gateway,
            )
            if _validate_bool(arguments, "create_bundle", False):
                res["bundle"] = save_report_bundle(
                    res,
                    original_files=[("primary", fp, txt)],
                    output_dir=_validate_str(arguments, "output_dir"),
                    bundle_prefix="citation_audit",
                )
                res["bundle_dir"] = res["bundle"]["bundle_dir"]
            res["markdown_summary"] = render_markdown_report(res)
            return res

        if name == "run_integrity_report":
            res = run_integrity_report(
                file_path=_validate_str(arguments, "file_path"),
                text=_validate_str(arguments, "text"),
                compare_file_path=_validate_str(arguments, "compare_file_path"),
                compare_text=_validate_str(arguments, "compare_text"),
                output_dir=_validate_str(arguments, "output_dir"),
                create_bundle=_validate_bool(arguments, "create_bundle", True),
                check_published=_validate_bool(arguments, "check_published", True),
                verify_citations_online=_validate_bool(arguments, "verify_citations_online", True),
                max_probes=_validate_int(arguments, "max_probes", 5, 2, 12),
                max_refs_to_verify=_validate_int(arguments, "max_refs_to_verify", 30, 1, 150),
                exclude_quotes=_validate_bool(arguments, "exclude_quotes", True),
                exclude_bibliography=_validate_bool(arguments, "exclude_bibliography", True),
                min_match_words=_validate_int(arguments, "min_match_words", 7, 4, 50),
                exclude_dois=_validate_str_list(arguments, "exclude_dois"),
                use_litellm_embeddings=_validate_bool(arguments, "use_litellm_embeddings", True),
                use_litellm_judge=_validate_bool(arguments, "use_litellm_judge", False),
                gateway=self._gateway,
                litellm_client=self._litellm,
            )
            res["markdown_summary"] = render_markdown_report(res)
            return res

        raise KeyError(f"Unknown tool: {name}")

    def handle_request(self, request: Mapping[str, Any]) -> dict[str, Any] | None:
        req_id = request.get("id")
        method = request.get("method")
        params = request.get("params") or {}

        if req_id is None and isinstance(method, str) and method.startswith("notifications/"):
            return None

        if not isinstance(method, str):
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32600, "message": "Invalid JSON-RPC request: missing method."},
            }

        if method == "initialize":
            client_proto = str(params.get("protocolVersion") or "")
            negotiated = (
                client_proto
                if client_proto in SUPPORTED_PROTOCOL_VERSIONS
                else SUPPORTED_PROTOCOL_VERSIONS[0]
            )
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": negotiated,
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {
                        "name": SERVER_NAME,
                        "version": SERVER_VERSION,
                    },
                },
            }

        if method == "ping":
            return {"jsonrpc": "2.0", "id": req_id, "result": {}}

        if method == "tools/list":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"tools": TOOL_DEFINITIONS},
            }

        if method == "resources/list":
            return {"jsonrpc": "2.0", "id": req_id, "result": {"resources": []}}

        if method == "prompts/list":
            return {"jsonrpc": "2.0", "id": req_id, "result": {"prompts": []}}

        if method == "tools/call":
            if not isinstance(params, Mapping):
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32602, "message": "tools/call params must be an object."},
                }
            tool_name = params.get("name")
            arguments = params.get("arguments") or {}
            if not isinstance(tool_name, str):
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32602, "message": "tools/call requires string 'name'."},
                }
            try:
                payload = self._call_tool(tool_name, arguments)
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [
                            {
                                "type": "text",
                                "text": json.dumps(payload, indent=2, ensure_ascii=False),
                            }
                        ],
                        "isError": False,
                    },
                }
            except KeyError as exc:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32601, "message": str(exc)},
                }
            except (ValueError, IntegrityCheckerError) as exc:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [
                            {
                                "type": "text",
                                "text": json.dumps({"error": str(exc)}, ensure_ascii=False),
                            }
                        ],
                        "isError": True,
                    },
                }

        if req_id is None:
            return None
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }

    def serve_stdio(self, stdin: TextIO = sys.stdin, stdout: TextIO = sys.stdout) -> int:
        for raw_line in stdin:
            line = raw_line.strip()
            if not line:
                continue
            try:
                request = json.loads(line)
            except json.JSONDecodeError as exc:
                err_resp = {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32700, "message": f"Parse error: {exc}"},
                }
                stdout.write(json.dumps(err_resp, ensure_ascii=False) + "\n")
                stdout.flush()
                continue

            if not isinstance(request, dict):
                err_resp = {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32600, "message": "Request must be a JSON object."},
                }
                stdout.write(json.dumps(err_resp, ensure_ascii=False) + "\n")
                stdout.flush()
                continue

            response = self.handle_request(request)
            if response is not None:
                stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
                stdout.flush()
        return 0


def main() -> int:
    server = IntegrityCheckerMCPServer()
    return server.serve_stdio()


if __name__ == "__main__":
    raise SystemExit(main())
