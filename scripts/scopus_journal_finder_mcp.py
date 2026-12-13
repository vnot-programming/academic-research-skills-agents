#!/usr/bin/env python3
"""Zero-dependency Stdio MCP Server for Scopus Target Journal Finder.

Implements the Model Context Protocol (JSON-RPC 2.0 over newline-delimited
stdio, compatible with MCP protocol versions 2024-11-05 and 2025-03-26) using
only the Python Standard Library.

Exposed MCP Tools:
  - `find_target_journals`: Discover Scopus/OpenAlex candidate target journals
    for a topic, abstract, or keywords with Publisher, Quartile (Scopus),
    Estimated APC, Acceptance Duration, and Official URL.
  - `lookup_journal_metrics`: Look up metadata, CiteScore/Quartile, APC,
    DOAJ publication turnaround, and homepage URL for a specific journal by
    ISSN or name.
  - `extract_manuscript_profile`: Parse title, abstract, keywords, article
    type, and search queries from raw manuscript Markdown/text.
  - `search_scopus_articles`: Query Elsevier Scopus Search API (requires
    `SCOPUS_API_KEY` or `ELSEVIER_API_KEY`) for Boolean article retrieval or
    DOI verification.

Environment Variables:
  - `SCOPUS_API_KEY` / `ELSEVIER_API_KEY` (optional): Elsevier API key for
    Scopus Serial Title API (CiteScore/Quartile) and Scopus Search API.
  - `SCOPUS_INSTTOKEN` (optional): Elsevier institutional token.
  - `SCOPUS_SJR_CSV` (optional): Local SCImagoJR / Scopus Source List CSV for
    offline ISSN -> Q1-Q4 quartile lookup.
  - `OPENALEX_MAILTO` (optional): Contact email for OpenAlex polite pool.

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

from scopus_client import ScopusClient, ScopusUnavailable  # noqa: E402
from scopus_journal_finder import (  # noqa: E402
    JournalFinderError,
    ScopusJournalFinder,
    extract_manuscript_profile,
)

SERVER_NAME = "academic-journal-finder"
SERVER_VERSION = "1.0.0"
SUPPORTED_PROTOCOL_VERSIONS = ("2025-03-26", "2024-11-05")

TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "find_target_journals",
        "description": (
            "Discover and evaluate candidate target journals for an academic "
            "manuscript topic, abstract, or keywords. Combines OpenAlex Works->Sources "
            "aggregation, DOAJ API (official OA APC and publication_time_weeks), "
            "optional Elsevier Scopus Serial Title API (CiteScore & Q1-Q4), and "
            "optional local SCImago SJR CSV. Returns structured JSON plus a 6-column "
            "Markdown table (Nama Jurnal, Penerbit, Kuartil (Scopus), Estimasi APC*, "
            "Durasi Accepting, URL) with explicit verification_gaps for any field "
            "requiring publisher-page confirmation."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Primary research topic, title, or keywords.",
                },
                "extra_queries": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional secondary queries (max 2) to broaden journal discovery.",
                },
                "limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 20,
                    "default": 8,
                    "description": "Maximum number of candidate journals to return (1-20).",
                },
                "oa_preference": {
                    "type": "string",
                    "enum": ["any", "oa_only", "no_apc", "hybrid"],
                    "default": "any",
                    "description": "Filter by Open Access / APC preference.",
                },
                "max_apc_usd": {
                    "type": "integer",
                    "minimum": 0,
                    "description": "Optional maximum APC cap in USD for Gold OA journals.",
                },
            },
            "required": ["query"],
            "additionalProperties": False,
        },
    },
    {
        "name": "lookup_journal_metrics",
        "description": (
            "Look up official metadata for a specific academic journal by ISSN "
            "or journal name across OpenAlex, DOAJ, optional Elsevier Scopus "
            "Serial Title API, and optional local SCImago CSV. Returns Nama Jurnal, "
            "Penerbit, ISSN, Kuartil (Scopus), Estimasi APC*, Durasi Accepting, "
            "homepage URL, and verification_gaps."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {
                    "type": "string",
                    "description": "Exact or partial journal title (e.g. 'Cleaner Waste Systems').",
                },
                "issn": {
                    "type": "string",
                    "description": "Print or electronic ISSN (e.g. '2772-9125').",
                },
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "extract_manuscript_profile",
        "description": (
            "Extract manuscript title, abstract, keywords, article type, declared "
            "target journal, and clean discovery queries from raw Markdown/text "
            "content prior to calling find_target_journals."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "manuscript_text": {
                    "type": "string",
                    "description": "Manuscript text or header/abstract Markdown excerpt.",
                },
            },
            "required": ["manuscript_text"],
            "additionalProperties": False,
        },
    },
    {
        "name": "search_scopus_articles",
        "description": (
            "Query the Elsevier Scopus Search API (requires SCOPUS_API_KEY or "
            "ELSEVIER_API_KEY in environment) using a Scopus Boolean query "
            "(e.g. TITLE-ABS-KEY(...)) or DOI cross-check."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Scopus Boolean query string (e.g. TITLE-ABS-KEY(...)).",
                },
                "count": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 25,
                    "default": 10,
                },
                "sort": {
                    "type": "string",
                    "description": "Optional Scopus sort expression (e.g. '-citedby-count', '-coverDate').",
                },
            },
            "required": ["query"],
            "additionalProperties": False,
        },
    },
]


def _validate_str(args: Mapping[str, Any], key: str, *, required: bool = False) -> str | None:
    val = args.get(key)
    if val is None:
        if required:
            raise ValueError(f"Missing required string parameter: {key}")
        return None
    if not isinstance(val, str):
        raise ValueError(f"Parameter '{key}' must be a string.")
    if required and not val.strip():
        raise ValueError(f"Parameter '{key}' must not be blank.")
    return val


def _validate_int(
    args: Mapping[str, Any],
    key: str,
    *,
    default: int | None = None,
    minimum: int | None = None,
    maximum: int | None = None,
) -> int | None:
    val = args.get(key)
    if val is None:
        return default
    if isinstance(val, bool) or not isinstance(val, int):
        raise ValueError(f"Parameter '{key}' must be an integer.")
    if minimum is not None and val < minimum:
        raise ValueError(f"Parameter '{key}' must be >= {minimum}.")
    if maximum is not None and val > maximum:
        raise ValueError(f"Parameter '{key}' must be <= {maximum}.")
    return val


class JournalFinderMCPServer:
    """Stateless JSON-RPC 2.0 dispatcher for the Academic Journal Finder MCP."""

    def __init__(
        self,
        finder: ScopusJournalFinder | None = None,
        scopus_client: ScopusClient | None = None,
    ) -> None:
        self._finder = finder or ScopusJournalFinder()
        self._scopus_client = scopus_client or ScopusClient()

    def _call_tool(self, name: str, arguments: Mapping[str, Any]) -> dict[str, Any]:
        if not isinstance(arguments, Mapping):
            raise ValueError("Tool arguments must be a JSON object.")

        if name == "find_target_journals":
            query = _validate_str(arguments, "query", required=True)
            assert query is not None
            extra = arguments.get("extra_queries")
            if extra is not None:
                if not isinstance(extra, list) or not all(isinstance(x, str) for x in extra):
                    raise ValueError("Parameter 'extra_queries' must be an array of strings.")
            limit = _validate_int(arguments, "limit", default=8, minimum=1, maximum=20)
            oa_pref = _validate_str(arguments, "oa_preference") or "any"
            if oa_pref not in {"any", "oa_only", "no_apc", "hybrid"}:
                raise ValueError("Parameter 'oa_preference' must be one of: any, oa_only, no_apc, hybrid.")
            max_apc = _validate_int(arguments, "max_apc_usd", default=None, minimum=0)
            return self._finder.find_target_journals(
                query=query,
                limit=limit or 8,
                oa_preference=oa_pref,
                max_apc_usd=max_apc,
                extra_queries=extra,
            )

        if name == "lookup_journal_metrics":
            jname = _validate_str(arguments, "name")
            issn = _validate_str(arguments, "issn")
            if not (jname and jname.strip()) and not (issn and issn.strip()):
                raise ValueError("Provide at least one of 'name' or 'issn'.")
            return self._finder.lookup_journal(name=jname, issn=issn)

        if name == "extract_manuscript_profile":
            text = _validate_str(arguments, "manuscript_text", required=True)
            assert text is not None
            return extract_manuscript_profile(text)

        if name == "search_scopus_articles":
            query = _validate_str(arguments, "query", required=True)
            assert query is not None
            count = _validate_int(arguments, "count", default=10, minimum=1, maximum=25)
            sort = _validate_str(arguments, "sort")
            return self._scopus_client.search_scopus(
                query=query,
                count=count or 10,
                sort=sort,
            )

        raise KeyError(f"Unknown tool: {name}")

    def handle_request(self, request: Mapping[str, Any]) -> dict[str, Any] | None:
        """Process a single JSON-RPC 2.0 request and return a response dict (or None for notifications)."""
        req_id = request.get("id")
        method = request.get("method")
        params = request.get("params") or {}

        # Notifications have no `id` and expect no response.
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
            except (ValueError, JournalFinderError, ScopusUnavailable) as exc:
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
        """Run the newline-delimited JSON-RPC 2.0 loop over stdio."""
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
    server = JournalFinderMCPServer()
    return server.serve_stdio()


if __name__ == "__main__":
    raise SystemExit(main())
