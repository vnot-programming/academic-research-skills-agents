#!/usr/bin/env python3
"""Academic Integrity Checker — Turnitin-like Similarity, AI-Signal & Citation Audit.

Provides deterministic, transparent, evidence-based academic integrity auditing
across four pillars and two comparison workflows:

  1. Pairwise 2-Article Similarity & Plagiarism Detection (`compare_two_articles`):
     - Contiguous passage alignment (Turnitin-style matched spans with offsets)
     - Word k-shingling (Jaccard, Containment A->B, Containment B->A) & Winnowing
     - Turnitin-style filters: exclude_quotes, exclude_bibliography, min_match_words
     - Paragraph-level TF-IDF cosine similarity (mosaic/paraphrase detection)
     - Optional OpenAI-compatible LiteLLM `/v1/embeddings` semantic similarity

  2. 1-Article vs Published Scientific Journals (`check_published_similarity`):
     - Extracts distinctive prose probes from the manuscript
     - Queries OpenAlex (abstract inverted-index reconstruction), Crossref,
       Europe PMC, Semantic Scholar, arXiv, and optional Elsevier Scopus
     - Matches manuscript sentences/passages against retrieved titles & abstracts
       with explicit coverage-boundary disclosure (open metadata & OA abstracts)

  3. AI Writing Signal Detection (`detect_ai_writing_signals`):
     - Explainable stylometry: burstiness (sentence-length CV), MATTR-50 lexical
       diversity, transition monotony, n-gram repetition
     - Curated multi-category academic AI-ism lexicon + tortured-phrase detector
     - Optional LiteLLM `/v1/chat/completions` advisory second opinion
     - Ethical academic revision recommendations (audit & improve, not bypass)

  4. Hallucination & Citation Integrity Audit (`audit_citations_and_hallucinations`):
     - Parses Author-Year & Numeric in-text citations and References entries
     - Detects orphan in-text citations & uncited reference list entries
     - Triangulates DOI & title across Crossref, OpenAlex, Semantic Scholar,
       and optional Scopus to detect SUSPECTED_HALLUCINATION, DOI_MISMATCH,
       METADATA_MISMATCH, and RETRACTED papers
     - Performs claim-vs-abstract grounding advisory & uncited factual claim scan

  5. Self-Contained Report Bundle (`save_report_bundle`):
     - Automatically creates a dedicated timestamped folder containing:
       * `originals/` — exact copy of original source article(s)
       * `integrity_report.md` — Turnitin-style Markdown report
       * `integrity_report.json` — structured machine-readable JSON + SHA-256
       * `integrity_report.html` — accessible visual HTML report (Bio-Digital tokens)

Supports `.md`, `.markdown`, `.txt`, `.docx` (native ZIP/OOXML stdlib parser),
and `.pdf` (`pypdf` with `pdftotext` fallback). Zero required external packages.

Extended by vnot-programming (https://saweria.co/vnot01) under CC BY-NC 4.0
attribution to Cheng-I Wu / Imbad0202 (academic-research-skills).
"""
from __future__ import annotations

import argparse
import collections
import dataclasses
import datetime as dt
import hashlib
import html
import json
import math
import os
import re
import shutil
import statistics
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

try:
    from _text_similarity import _normalize_title, _similarity
except ImportError:
    from scripts._text_similarity import _normalize_title, _similarity

try:
    from scopus_client import ScopusClient, ScopusUnavailable
except ImportError:
    try:
        from scripts.scopus_client import ScopusClient, ScopusUnavailable
    except ImportError:
        ScopusClient = None  # type: ignore[assignment]
        ScopusUnavailable = Exception  # type: ignore[assignment,misc]


ENGINE_VERSION = "1.0.0"
USER_AGENT = "AcademicIntegrityChecker/1.0 (+https://github.com/vnot-programming/academic-research-skills-agents)"

# Limits to keep parsing safe against oversized files / ZIP bombs.
MAX_FILE_BYTES = 25 * 1024 * 1024
MAX_DOCX_XML_BYTES = 20 * 1024 * 1024

ALLOWED_SCHOLARLY_HOSTS = frozenset(
    {
        "api.openalex.org",
        "api.crossref.org",
        "www.ebi.ac.uk",
        "api.semanticscholar.org",
        "export.arxiv.org",
        "api.elsevier.com",
    }
)

STOPWORDS = frozenset(
    {
        "a", "about", "above", "after", "again", "against", "all", "also", "am", "an",
        "and", "any", "are", "as", "at", "be", "because", "been", "before", "being",
        "below", "between", "both", "but", "by", "can", "could", "did", "do", "does",
        "doing", "down", "during", "each", "few", "for", "from", "further", "had",
        "has", "have", "having", "he", "her", "here", "hers", "herself", "him",
        "himself", "his", "how", "however", "i", "if", "in", "into", "is", "it",
        "its", "itself", "just", "may", "me", "might", "more", "most", "must", "my",
        "myself", "no", "nor", "not", "now", "of", "off", "on", "once", "only", "or",
        "other", "our", "ours", "ourselves", "out", "over", "own", "same", "shall",
        "she", "should", "so", "some", "such", "than", "that", "the", "their",
        "theirs", "them", "themselves", "then", "there", "these", "they", "this",
        "those", "through", "to", "too", "under", "until", "up", "very", "was", "we",
        "were", "what", "when", "where", "which", "while", "who", "whom", "why",
        "will", "with", "would", "you", "your", "yours", "yourself", "yourselves",
        # Common Indonesian stopwords for bilingual manuscripts
        "yang", "dan", "di", "ke", "dari", "pada", "untuk", "dengan", "adalah",
        "ini", "itu", "atau", "sebagai", "dalam", "oleh", "tersebut", "akan", "telah",
        "dapat", "juga", "tidak", "karena", "namun", "tetapi", "bahwa", "serta",
    }
)

# Reference-section heading detection (Markdown or plain text)
_REF_HEADING_RE = re.compile(
    r"(?im)^(?:#{1,6}\s*|\*{0,2})?(?:\d+(?:\.\d+)*\.?\s+)?"
    r"(?:references|bibliography|works\s+cited|literature\s+cited|daftar\s+pustaka)\s*\*{0,2}\s*$"
)
_QUOTE_RE = re.compile(r'("[^"\n]{12,}"|\u201c[^\u201d\n]{12,}\u201d)')
_BLOCKQUOTE_RE = re.compile(r"(?m)^>\s+.*$")
_DOI_RE = re.compile(r"\b(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)\b")
_URL_RE = re.compile(r"https?://[^\s\)\]>]+")
_YEAR_RE = re.compile(r"\b(19\d{2}|20[0-3]\d)\b")
_WORD_RE = re.compile(r"[A-Za-z0-9]+(?:['’-][A-Za-z0-9]+)*")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"“\[(])")


class IntegrityCheckerError(Exception):
    """Raised on invalid input files, formats, or unrecoverable local errors."""


# ---------------------------------------------------------------------------
# Curated AI-ism & Tortured Phrase Catalogs (Audit & Ethical Revision)
# ---------------------------------------------------------------------------

AI_ISM_PATTERNS: tuple[dict[str, Any], ...] = (
    # Significance Inflation / Promotional Clichés
    {
        "category": "significance_inflation",
        "label": "Significance inflation cliché",
        "weight": 2.4,
        "regex": re.compile(
            r"\b(?:pivotal\s+role|testament\s+to|delve(?:s|d|ing)?\s+into|tapestry\s+of|"
            r"ever-evolving\s+landscape|rapidly\s+evolving\s+landscape|game[- ]changer|"
            r"paradigm\s+shift|underscores?\s+the\s+(?:critical\s+)?importance|"
            r"holistic\s+approach|myriad\s+of|seamless\s+integration|cutting[- ]edge|"
            r"foster(?:s|ing)?\s+innovation|spearhead(?:s|ing)?|unprecedented\s+potential|"
            r"navigat(?:e|ing)\s+the\s+complexit(?:y|ies)|realm\s+of|beacon\s+of|"
            r"transformative\s+potential|revolutionary\s+impact|cornerstone\s+of|"
            r"pave(?:s|d)?\s+the\s+way\s+for|unlock(?:s|ing)?\s+the\s+full\s+potential)\b",
            re.IGNORECASE,
        ),
        "advice": "Replace promotional or inflated phrasing with concrete, quantitative, or mechanism-specific academic claims backed by evidence.",
    },
    # Formulaic Transitions & Signposting
    {
        "category": "formulaic_transitions",
        "label": "Formulaic AI transition / signpost",
        "weight": 1.4,
        "regex": re.compile(
            r"(?:^|[.!?]\s+)(?:Furthermore|Moreover|Additionally|In\s+addition|"
            r"In\s+conclusion|In\s+summary|To\s+summarize|Collectively,\s+these\s+findings|"
            r"Taken\s+together|Notably|Importantly|Crucially|Significantly|"
            r"It\s+is\s+(?:worth|important)\s+noting\s+that|"
            r"It\s+is\s+crucial\s+to\s+(?:note|understand)\s+that)\b",
            re.IGNORECASE,
        ),
        "advice": "Vary logical connectors and let the scientific argument transition naturally via topic links rather than repetitive discourse adverbs.",
    },
    # Copula & Verb Avoidance / Hedging Inflation
    {
        "category": "copula_and_hedging",
        "label": "Copula avoidance or stacked hedging",
        "weight": 1.6,
        "regex": re.compile(
            r"\b(?:serves?\s+as\s+a\s+(?:vital|crucial|key|essential|foundational)?|"
            r"stands?\s+as\s+a|plays?\s+a\s+(?:crucial|vital|pivotal|key)\s+role\s+in|"
            r"could\s+potentially|may\s+potentially|might\s+potentially|"
            r"it\s+can\s+be\s+argued\s+that|arguably\s+could|"
            r"boasts?\s+a\s+(?:wide\s+)?range\s+of)\b",
            re.IGNORECASE,
        ),
        "advice": "Use direct, precise verbs (e.g., 'reduces', 'mediates', 'acts as') and keep epistemic hedging calibrated to a single modifier.",
    },
    # Participial "-ing" Clause Pile-Ups
    {
        "category": "participial_pileup",
        "label": "Trailing participial '-ing' appendage",
        "weight": 1.5,
        "regex": re.compile(
            r",\s+(?:highlighting|underscoring|demonstrating|showcasing|emphasizing|"
            r"illuminating|fostering|enabling|ensuring|reflecting|illustrating|"
            r"paving\s+the\s+way\s+for|contributing\s+to\s+a\s+deeper)\s+",
            re.IGNORECASE,
        ),
        "advice": "Split tacked-on participial clauses into distinct analytical statements with explicit causal or empirical links.",
    },
    # Generic AI Wrap-Up / "Future Looks Bright" Conclusions
    {
        "category": "generic_wrapup",
        "label": "Generic formulaic wrap-up statement",
        "weight": 2.0,
        "regex": re.compile(
            r"\b(?:further\s+research\s+is\s+needed\s+to\s+fully\s+understand|"
            r"holds?\s+immense\s+promise|bright\s+future\s+for|"
            r"despite\s+these\s+challenges,\s+the\s+future|"
            r"multifaceted\s+nature\s+of|complex\s+interplay\s+between|"
            r"comprehensive\s+understanding\s+of|nuanced\s+understanding\s+of|"
            r"bridg(?:e|ing)\s+the\s+gap\s+between)\b",
            re.IGNORECASE,
        ),
        "advice": "Specify the exact methodological gap, boundary condition, or testable next experiment instead of generic closing formulas.",
    },
)

# High-precision tortured phrases (paraphrase-spinner / word-substitution markers)
TORTURED_PHRASES: tuple[tuple[str, str], ...] = (
    ("counterfeit consciousness", "artificial intelligence"),
    ("counterfeit neural", "artificial neural"),
    ("profound neural", "deep neural"),
    ("profound learning", "deep learning"),
    ("irregular timberland", "random forest"),
    ("arbitrary woodland", "random forest"),
    ("arbitrary timberland", "random forest"),
    ("bosom malignancy", "breast cancer"),
    ("bosom disease", "breast cancer"),
    ("flag to clamor", "signal to noise"),
    ("signal to clamor", "signal to noise"),
    ("huge information", "big data"),
    ("cloud processing", "cloud computing"),
    ("savvy urban areas", "smart cities"),
    ("squander administration", "waste management"),
    ("squander sorting", "waste sorting"),
    ("fluctuating backslide", "logistic regression"),
    ("bolster vector machine", "support vector machine"),
    ("backing vector machine", "support vector machine"),
    ("mean squared blunder", "mean squared error"),
    ("neural system", "neural network (check context)"),
    ("global temperature alteration", "global warming / climate change"),
    ("vitality utilization", "energy consumption"),
    ("sunlight based vitality", "solar energy"),
    ("informational index", "dataset"),
    ("k-closest neighbor", "k-nearest neighbor"),
    ("convolutional neural system", "convolutional neural network"),
)

# Uncited strong empirical/literature assertion heuristic patterns
_UNCITED_ASSERTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(?:previous\s+studies|prior\s+studies|several\s+studies|many\s+studies|"
        r"recent\s+studies|researchers\s+have\s+shown|studies\s+have\s+demonstrated|"
        r"according\s+to\s+(?:the\s+)?literature|it\s+is\s+well\s+established\s+that|"
        r"empirically\s+proven|penelitian\s+sebelumnya|beberapa\s+penelitian)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:\d+(?:\.\d+)?\s*%\s+(?:of|higher|lower|increase|decrease|reduction|improvement)|"
        r"p\s*[<≤=]\s*0\.\d+|million\s+tons|billion\s+tons|USD\s*\d+)\b",
        re.IGNORECASE,
    ),
)

_IN_TEXT_CITE_DETECT_RE = re.compile(
    r"(?:\([A-Z][A-Za-z\-]+(?:\s+(?:et\s+al\.|&\s+[A-Z][A-Za-z\-]+|and\s+[A-Z][A-Za-z\-]+))?,\s*(?:19|20)\d{2}[a-z]?(?:;\s*[^)]{3,120})?\)"
    r"|\[\s*\d+(?:\s*[-–,]\s*\d+)*\s*\]"
    r"|\b[A-Z][A-Za-z\-]+\s+(?:et\s+al\.\s+)?\((?:19|20)\d{2}[a-z]?\))"
)


# ---------------------------------------------------------------------------
# Data Containers
# ---------------------------------------------------------------------------


@dataclass
class LoadedDocument:
    label: str
    raw_text: str
    body_text: str
    references_text: str
    source_path: str | None = None
    filename: str = "input_document.md"
    file_format: str = "text"
    sha256: str = ""
    word_count: int = 0
    body_word_count: int = 0
    paragraph_count: int = 0
    sentence_count: int = 0
    title_guess: str = ""

    def to_metadata(self) -> dict[str, Any]:
        return {
            "label": self.label,
            "source_path": self.source_path,
            "filename": self.filename,
            "file_format": self.file_format,
            "sha256": self.sha256,
            "word_count": self.word_count,
            "body_word_count": self.body_word_count,
            "paragraph_count": self.paragraph_count,
            "sentence_count": self.sentence_count,
            "title_guess": self.title_guess,
            "has_references_section": bool(self.references_text.strip()),
        }


# ---------------------------------------------------------------------------
# Document Loading & Section Splitting (.md, .txt, .docx, .pdf)
# ---------------------------------------------------------------------------


def _extract_docx_text(path: Path) -> str:
    """Native zero-dependency OOXML .docx extractor with ZIP-bomb guards."""
    try:
        with zipfile.ZipFile(path, "r") as zf:
            if "word/document.xml" not in zf.namelist():
                raise IntegrityCheckerError(f"Invalid .docx (missing word/document.xml): {path}")
            info = zf.getinfo("word/document.xml")
            if info.file_size > MAX_DOCX_XML_BYTES:
                raise IntegrityCheckerError(
                    f"DOCX XML payload exceeds safety limit ({info.file_size} bytes): {path}"
                )
            xml_bytes = zf.read("word/document.xml")
    except zipfile.BadZipFile as exc:
        raise IntegrityCheckerError(f"Corrupted .docx archive: {path}") from exc

    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        raise IntegrityCheckerError(f"Malformed XML in .docx: {path}") from exc

    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    paragraphs: list[str] = []
    for p in root.findall(".//w:body/w:p", ns):
        runs = [t.text for t in p.findall(".//w:t", ns) if t.text]
        text = "".join(runs).strip()
        if text:
            paragraphs.append(text)
    if not paragraphs:
        # Fallback: collect all w:p anywhere (e.g. tables)
        for p in root.findall(".//w:p", ns):
            runs = [t.text for t in p.findall(".//w:t", ns) if t.text]
            text = "".join(runs).strip()
            if text:
                paragraphs.append(text)
    return "\n\n".join(paragraphs)


def _extract_pdf_text(path: Path) -> str:
    """Extract text from PDF via pypdf (if installed) or pdftotext fallback."""
    try:
        from pypdf import PdfReader  # type: ignore[import-not-found]

        reader = PdfReader(str(path))
        pages = []
        for page in reader.pages:
            txt = page.extract_text() or ""
            if txt.strip():
                pages.append(txt.strip())
        if pages:
            return "\n\n".join(pages)
    except ImportError:
        pass
    except Exception as exc:
        # Try pdftotext fallback before failing
        fallback_err = exc
    else:
        fallback_err = None

    pdftotext_bin = shutil.which("pdftotext")
    if pdftotext_bin:
        try:
            proc = subprocess.run(
                [pdftotext_bin, str(path), "-"],
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                return proc.stdout
        except Exception:
            pass

    if fallback_err is not None:
        raise IntegrityCheckerError(f"Failed to extract text from PDF {path}: {fallback_err}") from fallback_err
    raise IntegrityCheckerError(
        f"Could not extract text from PDF {path}. Ensure pypdf or pdftotext is installed and the PDF contains selectable text."
    )


def split_manuscript_sections(raw_text: str) -> tuple[str, str]:
    """Split manuscript text into (body_text, references_text)."""
    matches = list(_REF_HEADING_RE.finditer(raw_text))
    if not matches:
        return raw_text, ""
    # Take the last matching references heading (avoids ToC or mid-paper mentions)
    last_match = matches[-1]
    body = raw_text[: last_match.start()].rstrip()
    refs = raw_text[last_match.end() :].strip()
    # If appendix follows references, stop references at Appendix heading
    app_match = re.search(r"(?im)^(?:#{1,6}\s*|\*{0,2})?(?:appendix|supplementary)\b", refs)
    if app_match:
        refs = refs[: app_match.start()].strip()
    return body, refs


def _guess_title(text: str, fallback: str) -> str:
    for line in text.splitlines()[:40]:
        cleaned = line.strip()
        if not cleaned or cleaned.startswith("---"):
            continue
        if cleaned.startswith("#"):
            title = re.sub(r"^#+\s*", "", cleaned).strip("*_ ")
            if len(title) >= 12:
                return title[:220]
        elif len(cleaned) >= 18 and not cleaned.lower().startswith(("abstract", "author", "keyword")):
            return cleaned[:220]
    return fallback


def split_paragraphs(text: str) -> list[str]:
    """Split text into clean non-trivial prose paragraphs (skipping markdown tables/fences)."""
    cleaned = re.sub(r"```[\s\S]*?```", "\n", text)
    raw_paras = re.split(r"\n\s*\n+", cleaned)
    result: list[str] = []
    for p in raw_paras:
        lines = [
            ln.strip()
            for ln in p.splitlines()
            if ln.strip() and not ln.strip().startswith(("|", "---", "===", "!["))
        ]
        joined = " ".join(lines).strip()
        # Strip leading markdown heading markers but keep heading out of prose paragraphs
        if not joined or joined.startswith("#"):
            continue
        joined = re.sub(r"\s+", " ", joined)
        if len(tokenize_words(joined)) >= 8:
            result.append(joined)
    return result


def split_sentences(text: str) -> list[str]:
    """Split prose text into sentences while respecting common academic abbreviations.

    Strips fenced code blocks, Markdown headings, and Markdown table rows so
    stylometry and assertion scans measure prose sentences rather than markup.
    """
    cleaned = re.sub(r"```[\s\S]*?```", "\n", text)
    prose_lines = [
        ln
        for ln in cleaned.splitlines()
        if not ln.strip().startswith(("#", "|", "---", "===", "!["))
    ]
    prose = "\n".join(prose_lines)
    protected = re.sub(
        r"\b(et al|Fig|Figs|Eq|Eqs|Ref|Refs|Tab|Table|Vol|No|Dr|Prof|Mr|Ms|Inc|Ltd|vs|e\.g|i\.e)\.",
        r"\1<DOT>",
        prose,
        flags=re.IGNORECASE,
    )
    parts = _SENTENCE_SPLIT_RE.split(protected.strip())
    sentences: list[str] = []
    for part in parts:
        restored = part.replace("<DOT>", ".").strip()
        restored = re.sub(r"\s+", " ", restored)
        if len(tokenize_words(restored)) >= 4:
            sentences.append(restored)
    return sentences


def tokenize_words(text: str, lower: bool = True) -> list[str]:
    tokens = _WORD_RE.findall(text)
    return [t.lower() for t in tokens] if lower else tokens


def apply_turnitin_filters(
    text: str,
    *,
    exclude_quotes: bool = True,
) -> str:
    """Optionally mask direct quotations & blockquotes for similarity scoring."""
    if not exclude_quotes:
        return text
    masked = _BLOCKQUOTE_RE.sub(" ", text)
    masked = _QUOTE_RE.sub(" ", masked)
    return masked


def load_document(
    *,
    file_path: str | Path | None = None,
    text: str | None = None,
    label: str = "Article",
) -> LoadedDocument:
    """Load an article from a file path (.md/.txt/.docx/.pdf) or raw text string."""
    if not file_path and not (text and text.strip()):
        raise IntegrityCheckerError(f"Either file_path or non-empty text is required for {label}.")

    source_path_str: str | None = None
    filename = f"{re.sub(r'[^a-z0-9_-]+', '_', label.lower()).strip('_') or 'article'}.md"
    file_format = "text"

    if file_path:
        p = Path(file_path).expanduser().resolve()
        if not p.exists() or not p.is_file():
            raise IntegrityCheckerError(f"File not found: {p}")
        size = p.stat().st_size
        if size > MAX_FILE_BYTES:
            raise IntegrityCheckerError(f"File exceeds {MAX_FILE_BYTES} byte limit: {p}")
        raw_bytes = p.read_bytes()
        sha256 = hashlib.sha256(raw_bytes).hexdigest()
        ext = p.suffix.lower()
        source_path_str = str(p)
        filename = p.name
        if ext in (".md", ".markdown", ".txt", ".tex", ".rst"):
            raw_text = raw_bytes.decode("utf-8", errors="replace")
            file_format = ext.lstrip(".")
        elif ext == ".docx":
            raw_text = _extract_docx_text(p)
            file_format = "docx"
        elif ext == ".pdf":
            raw_text = _extract_pdf_text(p)
            file_format = "pdf"
        else:
            # Attempt UTF-8 plain-text fallback for unknown text-like extensions
            raw_text = raw_bytes.decode("utf-8", errors="replace")
            file_format = ext.lstrip(".") or "text"
    else:
        raw_text = str(text)
        sha256 = hashlib.sha256(raw_text.encode("utf-8")).hexdigest()

    body_text, references_text = split_manuscript_sections(raw_text)
    all_words = tokenize_words(raw_text)
    body_words = tokenize_words(body_text)
    paras = split_paragraphs(body_text)
    sents = split_sentences(body_text)
    title_guess = _guess_title(body_text or raw_text, filename)

    return LoadedDocument(
        label=label,
        raw_text=raw_text,
        body_text=body_text,
        references_text=references_text,
        source_path=source_path_str,
        filename=filename,
        file_format=file_format,
        sha256=sha256,
        word_count=len(all_words),
        body_word_count=len(body_words),
        paragraph_count=len(paras),
        sentence_count=len(sents),
        title_guess=title_guess,
    )


# ---------------------------------------------------------------------------
# OpenAI-Compatible LiteLLM Client (Embeddings + Optional Advisory Chat)
# ---------------------------------------------------------------------------


def _load_mcp_config_env(server_name: str = "academic-integrity-checker") -> dict[str, str]:
    """Read optional fallback `env` block from local Antigravity `mcp_config.json`.

    Allows direct CLI runs (`academic_integrity_checker.py ...`) to inherit the
    user's local MCP `env` settings when shell environment variables are not
    exported. Explicit constructor arguments and process `os.environ` always
    take precedence. Never raises on missing/unreadable/malformed config files.
    """
    cfg_override = os.environ.get("ARS_MCP_CONFIG_PATH", "").strip()
    cfg_path = (
        Path(cfg_override).expanduser()
        if cfg_override
        else Path.home() / ".gemini" / "config" / "mcp_config.json"
    )
    if not cfg_path.is_file():
        return {}
    try:
        data = json.loads(cfg_path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    servers = data.get("mcpServers") if isinstance(data, dict) else None
    if not isinstance(servers, dict):
        return {}
    entry = servers.get(server_name)
    if not isinstance(entry, dict):
        return {}
    env_block = entry.get("env")
    if not isinstance(env_block, dict):
        return {}
    return {str(k): str(v) for k, v in env_block.items() if isinstance(v, str)}


class LiteLLMClient:
    """OpenAI-compatible client targeting a user-configured LiteLLM gateway.

    Precedence:
      1. Explicit constructor arguments
      2. Process environment variables (`LITELLM_BASE_URL`, `LITELLM_API_KEY`,
         `LITELLM_EMBEDDING_MODEL`, `LITELLM_CHAT_MODEL`)
      3. Local MCP config fallback (`~/.gemini/config/mcp_config.json` ->
         `mcpServers["academic-integrity-checker"]["env"]`, or `ARS_MCP_CONFIG_PATH`)
    """

    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        embedding_model: str | None = None,
        chat_model: str | None = None,
        timeout: float = 20.0,
        urlopen: Callable[..., Any] | None = None,
        use_mcp_config_fallback: bool = True,
    ) -> None:
        mcp_env = _load_mcp_config_env() if use_mcp_config_fallback else {}

        def _resolve(explicit: str | None, env_key: str) -> tuple[str, str]:
            if explicit is not None:
                return explicit.strip(), "explicit"
            env_val = os.environ.get(env_key, "").strip()
            if env_val:
                return env_val, "env"
            mcp_val = mcp_env.get(env_key, "").strip()
            if mcp_val:
                return mcp_val, "mcp_config"
            return "", "unset"

        raw_url, url_src = _resolve(base_url, "LITELLM_BASE_URL")
        resolved_key, _ = _resolve(api_key, "LITELLM_API_KEY")
        resolved_emb, _ = _resolve(embedding_model, "LITELLM_EMBEDDING_MODEL")
        resolved_chat, _ = _resolve(chat_model, "LITELLM_CHAT_MODEL")

        self.base_url = self._normalize_base_url(raw_url)
        self.api_key = resolved_key
        self.embedding_model = resolved_emb
        self.chat_model = resolved_chat
        self.config_source = url_src
        self.timeout = timeout
        self._urlopen = urlopen or urllib.request.urlopen

    @staticmethod
    def _normalize_base_url(url: str) -> str:
        if not url:
            return ""
        parsed = urllib.parse.urlsplit(url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            return ""
        clean = url.rstrip("/")
        if not clean.endswith("/v1"):
            clean = f"{clean}/v1"
        return clean

    @property
    def is_configured(self) -> bool:
        return bool(self.base_url)

    def _headers(self) -> dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
        }
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def check_status(self) -> dict[str, Any]:
        """Inspect LiteLLM reachability and discover configured models."""
        if not self.base_url:
            return {
                "configured": False,
                "reachable": False,
                "embedding_model": self.embedding_model or None,
                "chat_model": self.chat_model or None,
                "available_models": [],
                "note": "Set LITELLM_BASE_URL (and optionally LITELLM_API_KEY, LITELLM_EMBEDDING_MODEL, LITELLM_CHAT_MODEL) to enable semantic embeddings.",
            }
        root_url = self.base_url[:-3] if self.base_url.endswith("/v1") else self.base_url
        liveness_ok = False
        models: list[str] = []
        error_msg: str | None = None
        try:
            req = urllib.request.Request(f"{root_url}/health/liveliness", headers={"User-Agent": USER_AGENT})
            with self._urlopen(req, timeout=min(self.timeout, 6.0)) as resp:
                liveness_ok = getattr(resp, "status", 200) == 200
        except Exception as exc:
            error_msg = f"liveliness check failed: {type(exc).__name__}"

        try:
            req = urllib.request.Request(f"{self.base_url}/models", headers=self._headers())
            with self._urlopen(req, timeout=min(self.timeout, 8.0)) as resp:
                payload = json.loads(resp.read().decode("utf-8", errors="replace"))
                for item in payload.get("data", []):
                    mid = item.get("id")
                    if isinstance(mid, str):
                        models.append(mid)
                liveness_ok = True
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                error_msg = "LiteLLM reachable, but /v1/models requires valid LITELLM_API_KEY."
            elif not error_msg:
                error_msg = f"/v1/models returned HTTP {exc.code}"
        except Exception as exc:
            if not error_msg:
                error_msg = f"/v1/models check failed: {type(exc).__name__}"

        return {
            "configured": True,
            "config_source": self.config_source,
            "base_url": self.base_url,
            "api_key_set": bool(self.api_key),
            "reachable": liveness_ok,
            "embedding_model": self.embedding_model or None,
            "chat_model": self.chat_model or None,
            "available_models": models,
            "error": error_msg,
        }

    def embed_texts(self, texts: Sequence[str]) -> tuple[list[list[float]] | None, str]:
        """Request embeddings via OpenAI-compatible `/v1/embeddings`.

        Returns `(vectors, status_note)`. On missing config or error, returns `(None, reason)`
        so callers cleanly fall back to deterministic local TF-IDF.
        """
        if not self.base_url:
            return None, "litellm_not_configured"
        if not self.embedding_model:
            return None, "litellm_embedding_model_not_set"
        if not texts:
            return [], "ok"

        truncated = [t[:3000] for t in texts]
        body = json.dumps({"model": self.embedding_model, "input": truncated}).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base_url}/embeddings",
            data=body,
            headers=self._headers(),
            method="POST",
        )
        try:
            with self._urlopen(req, timeout=self.timeout) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
            items = data.get("data", [])
            items_sorted = sorted(items, key=lambda x: x.get("index", 0))
            vectors = [item["embedding"] for item in items_sorted if isinstance(item.get("embedding"), list)]
            if len(vectors) != len(truncated):
                return None, "litellm_embedding_count_mismatch"
            return vectors, f"litellm:{self.embedding_model}"
        except urllib.error.HTTPError as exc:
            return None, f"litellm_http_{exc.code}"
        except Exception as exc:
            return None, f"litellm_unavailable:{type(exc).__name__}"

    def chat_audit(self, system_prompt: str, user_prompt: str) -> tuple[str | None, str]:
        """Optional advisory LLM call via `/v1/chat/completions`."""
        if not self.base_url:
            return None, "litellm_not_configured"
        if not self.chat_model:
            return None, "litellm_chat_model_not_set"
        body = json.dumps(
            {
                "model": self.chat_model,
                "temperature": 0.1,
                "max_tokens": 600,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt[:6000]},
                ],
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=body,
            headers=self._headers(),
            method="POST",
        )
        try:
            with self._urlopen(req, timeout=self.timeout) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
            choices = data.get("choices") or []
            if choices:
                content = choices[0].get("message", {}).get("content", "")
                if content:
                    return str(content).strip(), f"litellm:{self.chat_model}"
            return None, "litellm_empty_chat_response"
        except urllib.error.HTTPError as exc:
            return None, f"litellm_http_{exc.code}"
        except Exception as exc:
            return None, f"litellm_unavailable:{type(exc).__name__}"


# ---------------------------------------------------------------------------
# Similarity Primitives (Shingling, Winnowing, Contiguous Spans, TF-IDF)
# ---------------------------------------------------------------------------


def _cosine_dense(v1: Sequence[float], v2: Sequence[float]) -> float:
    dot = sum(a * b for a, b in zip(v1, v2))
    n1 = math.sqrt(sum(a * a for a in v1))
    n2 = math.sqrt(sum(b * b for b in v2))
    if n1 == 0.0 or n2 == 0.0:
        return 0.0
    return max(0.0, min(1.0, dot / (n1 * n2)))


def _word_shingles(tokens: Sequence[str], k: int = 5) -> set[tuple[str, ...]]:
    if len(tokens) < k:
        return {tuple(tokens)} if tokens else set()
    return {tuple(tokens[i : i + k]) for i in range(len(tokens) - k + 1)}


def _winnow_fingerprints(tokens: Sequence[str], k: int = 5, window: int = 4) -> set[int]:
    """Schleimer et al. (2003) Winnowing document fingerprinting."""
    if len(tokens) < k:
        return set()
    hashes = [
        int(hashlib.blake2b(" ".join(tokens[i : i + k]).encode("utf-8"), digest_size=8).hexdigest(), 16)
        for i in range(len(tokens) - k + 1)
    ]
    if len(hashes) <= window:
        return {min(hashes)}
    fps: set[int] = set()
    for i in range(len(hashes) - window + 1):
        fps.add(min(hashes[i : i + window]))
    return fps


def _tfidf_vectors(docs: Sequence[str]) -> list[dict[str, float]]:
    tokenized = [
        [w for w in tokenize_words(doc) if len(w) > 2 and w not in STOPWORDS]
        for doc in docs
    ]
    n_docs = max(len(tokenized), 1)
    df: collections.Counter[str] = collections.Counter()
    for toks in tokenized:
        df.update(set(toks))

    vectors: list[dict[str, float]] = []
    for toks in tokenized:
        tf = collections.Counter(toks)
        total = max(len(toks), 1)
        vec: dict[str, float] = {}
        for term, count in tf.items():
            idf = math.log((1 + n_docs) / (1 + df[term])) + 1.0
            vec[term] = (count / total) * idf
        vectors.append(vec)
    return vectors


def _cosine_sparse(v1: Mapping[str, float], v2: Mapping[str, float]) -> float:
    if not v1 or not v2:
        return 0.0
    if len(v1) > len(v2):
        v1, v2 = v2, v1
    dot = sum(val * v2[k] for k, val in v1.items() if k in v2)
    if dot == 0.0:
        return 0.0
    n1 = math.sqrt(sum(val * val for val in v1.values()))
    n2 = math.sqrt(sum(val * val for val in v2.values()))
    if n1 == 0.0 or n2 == 0.0:
        return 0.0
    return max(0.0, min(1.0, dot / (n1 * n2)))


def find_matched_spans(
    text_a: str,
    text_b: str,
    *,
    min_match_words: int = 7,
    seed_k: int = 5,
    max_spans: int = 60,
) -> tuple[list[dict[str, Any]], float, float]:
    """Find contiguous verbatim matching word spans between text_a and text_b.

    Uses k-gram inverted index seeding + greedy maximal extension (O(N) typical)
    to locate exact shared passages >= `min_match_words`.

    Returns:
      - `spans`: list of matched span dicts (word_count, text, start_word_a, start_word_b, ...)
      - `coverage_a_pct`: % of words in text_a covered by matched spans
      - `coverage_b_pct`: % of words in text_b covered by matched spans
    """
    matches_a = list(_WORD_RE.finditer(text_a))
    matches_b = list(_WORD_RE.finditer(text_b))
    words_a = [m.group(0).lower() for m in matches_a]
    words_b = [m.group(0).lower() for m in matches_b]
    eff_k = min(seed_k, max(min_match_words, 2))
    if len(words_a) < min_match_words or len(words_b) < min_match_words:
        return [], 0.0, 0.0

    # Index k-grams in B -> list of start indices (cap per k-gram to avoid boilerplate blowup)
    index_b: dict[tuple[str, ...], list[int]] = collections.defaultdict(list)
    for j in range(len(words_b) - eff_k + 1):
        gram = tuple(words_b[j : j + eff_k])
        bucket = index_b[gram]
        if len(bucket) < 12:
            bucket.append(j)

    covered_a = [False] * len(words_a)
    covered_b = [False] * len(words_b)
    spans: list[dict[str, Any]] = []

    i = 0
    while i <= len(words_a) - eff_k:
        if covered_a[i]:
            i += 1
            continue
        gram = tuple(words_a[i : i + eff_k])
        candidates = index_b.get(gram)
        if not candidates:
            i += 1
            continue

        best_len = 0
        best_j = -1
        for j in candidates:
            length = eff_k
            while (
                i + length < len(words_a)
                and j + length < len(words_b)
                and words_a[i + length] == words_b[j + length]
            ):
                length += 1
            if length > best_len:
                best_len = length
                best_j = j

        if best_len >= min_match_words and best_j >= 0:
            for idx in range(i, i + best_len):
                covered_a[idx] = True
            for idx in range(best_j, best_j + best_len):
                covered_b[idx] = True
            char_start_a = matches_a[i].start()
            char_end_a = matches_a[i + best_len - 1].end()
            char_start_b = matches_b[best_j].start()
            char_end_b = matches_b[best_j + best_len - 1].end()
            line_a = text_a.count("\n", 0, char_start_a) + 1
            line_b = text_b.count("\n", 0, char_start_b) + 1
            snippet = re.sub(r"\s+", " ", text_a[char_start_a:char_end_a]).strip()
            spans.append(
                {
                    "word_count": best_len,
                    "start_word_a": i,
                    "end_word_a": i + best_len,
                    "line_a": line_a,
                    "start_word_b": best_j,
                    "end_word_b": best_j + best_len,
                    "line_b": line_b,
                    "matched_text": snippet[:500],
                }
            )
            i += best_len
        else:
            i += 1

    spans.sort(key=lambda s: s["word_count"], reverse=True)
    cov_a = round((sum(covered_a) / max(len(words_a), 1)) * 100.0, 2)
    cov_b = round((sum(covered_b) / max(len(words_b), 1)) * 100.0, 2)
    return spans[:max_spans], cov_a, cov_b


# ---------------------------------------------------------------------------
# PILLAR 1: Pairwise 2-Article Similarity & Plagiarism Comparison
# ---------------------------------------------------------------------------


def compare_two_articles(
    *,
    file_a: str | Path | None = None,
    text_a: str | None = None,
    file_b: str | Path | None = None,
    text_b: str | None = None,
    exclude_quotes: bool = True,
    exclude_bibliography: bool = True,
    min_match_words: int = 7,
    shingle_size: int = 5,
    use_litellm_embeddings: bool = True,
    litellm_client: LiteLLMClient | None = None,
) -> dict[str, Any]:
    """Compare Article A vs Article B using Turnitin-style multi-layer similarity."""
    doc_a = load_document(file_path=file_a, text=text_a, label="Article A")
    doc_b = load_document(file_path=file_b, text=text_b, label="Article B")

    src_a = doc_a.body_text if exclude_bibliography else doc_a.raw_text
    src_b = doc_b.body_text if exclude_bibliography else doc_b.raw_text
    filtered_a = apply_turnitin_filters(src_a, exclude_quotes=exclude_quotes)
    filtered_b = apply_turnitin_filters(src_b, exclude_quotes=exclude_quotes)

    tokens_a = tokenize_words(filtered_a)
    tokens_b = tokenize_words(filtered_b)

    # 1. Exact contiguous span alignment
    spans, cov_a_pct, cov_b_pct = find_matched_spans(
        filtered_a, filtered_b, min_match_words=max(4, min_match_words)
    )

    # 2. k-Shingling & Winnowing
    shingles_a = _word_shingles(tokens_a, k=shingle_size)
    shingles_b = _word_shingles(tokens_b, k=shingle_size)
    inter_s = len(shingles_a & shingles_b)
    union_s = len(shingles_a | shingles_b)
    jaccard_pct = round((inter_s / union_s) * 100.0, 2) if union_s else 0.0
    containment_a_in_b = round((inter_s / len(shingles_a)) * 100.0, 2) if shingles_a else 0.0
    containment_b_in_a = round((inter_s / len(shingles_b)) * 100.0, 2) if shingles_b else 0.0

    win_a = _winnow_fingerprints(tokens_a, k=shingle_size)
    win_b = _winnow_fingerprints(tokens_b, k=shingle_size)
    win_union = len(win_a | win_b)
    winnow_jaccard_pct = round((len(win_a & win_b) / win_union) * 100.0, 2) if win_union else 0.0

    # 3. Document-level & Paragraph-level TF-IDF cosine (mosaic/paraphrase)
    doc_vecs = _tfidf_vectors([filtered_a, filtered_b])
    tfidf_doc_pct = round(_cosine_sparse(doc_vecs[0], doc_vecs[1]) * 100.0, 2)

    paras_a = split_paragraphs(filtered_a)[:40]
    paras_b = split_paragraphs(filtered_b)[:40]
    paragraph_matches: list[dict[str, Any]] = []

    semantic_engine = "disabled"
    emb_a: list[list[float]] | None = None
    emb_b: list[list[float]] | None = None
    if use_litellm_embeddings and paras_a and paras_b:
        client = litellm_client or LiteLLMClient()
        combined_emb, status = client.embed_texts(paras_a + paras_b)
        if combined_emb is not None:
            emb_a = combined_emb[: len(paras_a)]
            emb_b = combined_emb[len(paras_a) :]
            semantic_engine = status
        else:
            semantic_engine = f"degraded_local_tfidf_only ({status})"

    if paras_a and paras_b:
        p_vecs = _tfidf_vectors(paras_a + paras_b)
        vecs_a = p_vecs[: len(paras_a)]
        vecs_b = p_vecs[len(paras_a) :]
        for idx_a, pa in enumerate(paras_a):
            best_score = 0.0
            best_idx_b = -1
            best_lex = 0.0
            best_sem: float | None = None
            for idx_b, pb in enumerate(paras_b):
                lex = _cosine_sparse(vecs_a[idx_a], vecs_b[idx_b])
                sem = _cosine_dense(emb_a[idx_a], emb_b[idx_b]) if (emb_a and emb_b) else None
                combined = max(lex, sem) if sem is not None else lex
                if combined > best_score:
                    best_score = combined
                    best_idx_b = idx_b
                    best_lex = lex
                    best_sem = sem
            if best_idx_b >= 0 and (best_lex >= 0.35 or (best_sem is not None and best_sem >= 0.70)):
                if best_lex >= 0.75:
                    mtype = "VERBATIM_OR_NEAR_EXACT"
                elif best_lex >= 0.45:
                    mtype = "MOSAIC_PATCHWRITING"
                elif best_sem is not None and best_sem >= 0.70:
                    mtype = "SEMANTIC_PARAPHRASE"
                else:
                    mtype = "MODERATE_LEXICAL_OVERLAP"
                paragraph_matches.append(
                    {
                        "paragraph_a_index": idx_a + 1,
                        "paragraph_b_index": best_idx_b + 1,
                        "match_type": mtype,
                        "tfidf_cosine": round(best_lex, 4),
                        "semantic_cosine": round(best_sem, 4) if best_sem is not None else None,
                        "snippet_a": pa[:260],
                        "snippet_b": paras_b[best_idx_b][:260],
                    }
                )

    paragraph_matches.sort(
        key=lambda x: max(x["tfidf_cosine"], x["semantic_cosine"] or 0.0), reverse=True
    )

    # Composite Turnitin-like Pairwise Similarity Index
    # Prioritizes verbatim span coverage, bounded upward by mosaic/paraphrase signals.
    paraphrase_ratio = (len(paragraph_matches) / max(len(paras_a), 1)) * 100.0 if paras_a else 0.0
    composite_index = round(
        min(
            100.0,
            max(
                cov_a_pct,
                containment_a_in_b,
                0.55 * cov_a_pct + 0.25 * tfidf_doc_pct + 0.20 * min(paraphrase_ratio, 100.0),
            ),
        ),
        2,
    )

    if composite_index >= 50.0 or cov_a_pct >= 30.0:
        severity = "HIGH_OVERLAP"
    elif composite_index >= 25.0 or cov_a_pct >= 12.0:
        severity = "MODERATE_OVERLAP"
    elif composite_index >= 10.0 or spans:
        severity = "LOW_TO_MODERATE_OVERLAP"
    else:
        severity = "MINIMAL_OVERLAP"

    recommendations: list[str] = []
    if spans:
        recommendations.append(
            f"Found {len(spans)} contiguous verbatim passage(s) >= {min_match_words} words covering {cov_a_pct}% of Article A. "
            "Either enclose exact wording in quotation marks with explicit attribution or re-synthesize the ideas in original analytical prose."
        )
    mosaic_count = sum(1 for m in paragraph_matches if m["match_type"] in ("MOSAIC_PATCHWRITING", "SEMANTIC_PARAPHRASE"))
    if mosaic_count:
        recommendations.append(
            f"Detected {mosaic_count} paragraph pair(s) with mosaic/paraphrase overlap. Verify conceptual originality, cite the primary source explicitly, and restructure the synthesis rather than substituting synonyms."
        )
    if not recommendations:
        recommendations.append("Pairwise overlap is minimal under the active Turnitin-style filter settings.")

    return {
        "mode": "compare_two_articles",
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "filters": {
            "exclude_quotes": exclude_quotes,
            "exclude_bibliography": exclude_bibliography,
            "min_match_words": min_match_words,
            "shingle_size": shingle_size,
        },
        "semantic_engine": semantic_engine,
        "article_a": doc_a.to_metadata(),
        "article_b": doc_b.to_metadata(),
        "summary": {
            "similarity_index_pct": composite_index,
            "severity": severity,
            "verbatim_coverage_a_pct": cov_a_pct,
            "verbatim_coverage_b_pct": cov_b_pct,
            "shingle_containment_a_in_b_pct": containment_a_in_b,
            "shingle_containment_b_in_a_pct": containment_b_in_a,
            "shingle_jaccard_pct": jaccard_pct,
            "winnowing_jaccard_pct": winnow_jaccard_pct,
            "tfidf_document_cosine_pct": tfidf_doc_pct,
            "max_semantic_cosine": round(
                max((m["semantic_cosine"] for m in paragraph_matches if m["semantic_cosine"] is not None), default=0.0),
                4,
            )
            if emb_a is not None
            else None,
            "matched_span_count": len(spans),
            "flagged_paragraph_pairs": len(paragraph_matches),
        },
        "matched_spans": spans,
        "paragraph_matches": paragraph_matches[:25],
        "recommendations": recommendations,
    }


# ---------------------------------------------------------------------------
# Scholarly Index Search & Retrieval Helpers (Published Journals & Citations)
# ---------------------------------------------------------------------------


def _reconstruct_openalex_abstract(inverted_index: Mapping[str, list[int]] | None) -> str:
    if not isinstance(inverted_index, Mapping) or not inverted_index:
        return ""
    max_pos = 0
    for positions in inverted_index.values():
        if positions:
            max_pos = max(max_pos, max(positions))
    if max_pos > 15000:
        return ""
    words = [""] * (max_pos + 1)
    for token, positions in inverted_index.items():
        for pos in positions:
            if 0 <= pos <= max_pos:
                words[pos] = token
    return " ".join(w for w in words if w).strip()


def _strip_xml_tags(raw: str | None) -> str:
    if not raw:
        return ""
    cleaned = re.sub(r"<[^>]+>", " ", raw)
    return re.sub(r"\s+", " ", html.unescape(cleaned)).strip()


def _normalize_doi(doi: str | None) -> str:
    if not doi:
        return ""
    s = doi.strip().lower()
    s = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", s)
    s = re.sub(r"^doi:\s*", "", s)
    return s.rstrip(".,;)")


class ScholarlyGateway:
    """Rate-limited, HTTPS-allowlisted multi-index scholarly search & lookup client.

    Queries OpenAlex, Crossref, Europe PMC, Semantic Scholar, arXiv, and optional
    Elsevier Scopus. Tracks every degraded/unavailable API transparently.
    """

    def __init__(
        self,
        *,
        timeout: float = 15.0,
        urlopen: Callable[..., Any] | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.timeout = timeout
        self._urlopen = urlopen or urllib.request.urlopen
        self._sleep = sleep
        self._last_call: dict[str, float] = {}
        self.mailto = (
            os.environ.get("OPENALEX_MAILTO")
            or os.environ.get("OPENALEX_POLITE_EMAIL")
            or os.environ.get("CROSSREF_POLITE_EMAIL")
            or ""
        ).strip()
        self.s2_api_key = os.environ.get("S2_API_KEY", "").strip()
        self.scopus_api_key = (
            os.environ.get("SCOPUS_API_KEY") or os.environ.get("ELSEVIER_API_KEY") or ""
        ).strip()

    def _pace(self, host: str, min_interval: float) -> None:
        now = time.monotonic()
        last = self._last_call.get(host)
        if last is not None and (now - last) < min_interval:
            self._sleep(min_interval - (now - last))
        self._last_call[host] = time.monotonic()

    def _get_json(self, url: str, headers: dict[str, str] | None = None, min_interval: float = 0.15) -> dict[str, Any]:
        parsed = urllib.parse.urlsplit(url)
        if parsed.scheme != "https" or parsed.netloc not in ALLOWED_SCHOLARLY_HOSTS:
            raise ValueError(f"Refusing non-allowlisted URL host: {parsed.netloc}")
        self._pace(parsed.netloc, min_interval)
        req_headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
        if self.mailto:
            req_headers["User-Agent"] = f"{USER_AGENT} (mailto:{self.mailto})"
        if headers:
            req_headers.update(headers)
        req = urllib.request.Request(url, headers=req_headers)
        with self._urlopen(req, timeout=self.timeout) as resp:
            return json.loads(resp.read().decode("utf-8", errors="replace"))

    def _get_text(self, url: str, min_interval: float = 0.5) -> str:
        parsed = urllib.parse.urlsplit(url)
        if parsed.scheme != "https" or parsed.netloc not in ALLOWED_SCHOLARLY_HOSTS:
            raise ValueError(f"Refusing non-allowlisted URL host: {parsed.netloc}")
        self._pace(parsed.netloc, min_interval)
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with self._urlopen(req, timeout=self.timeout) as resp:
            return resp.read().decode("utf-8", errors="replace")

    def search_openalex(self, query: str, per_page: int = 8) -> tuple[list[dict[str, Any]], str]:
        params = {
            "search": query[:240],
            "per-page": str(per_page),
            "select": "id,doi,title,publication_year,authorships,primary_location,abstract_inverted_index,is_retracted",
        }
        if self.mailto:
            params["mailto"] = self.mailto
        url = f"https://api.openalex.org/works?{urllib.parse.urlencode(params)}"
        try:
            data = self._get_json(url, min_interval=0.15)
            out: list[dict[str, Any]] = []
            for w in data.get("results") or []:
                title = (w.get("title") or "").strip()
                if not title:
                    continue
                authors = [
                    a.get("author", {}).get("display_name", "")
                    for a in (w.get("authorships") or [])[:5]
                    if a.get("author", {}).get("display_name")
                ]
                loc = w.get("primary_location") or {}
                src = (loc.get("source") or {}).get("display_name") or ""
                doi = _normalize_doi(w.get("doi"))
                out.append(
                    {
                        "source_api": "openalex",
                        "title": title,
                        "abstract": _reconstruct_openalex_abstract(w.get("abstract_inverted_index")),
                        "authors": authors,
                        "year": w.get("publication_year"),
                        "journal": src,
                        "doi": doi,
                        "url": f"https://doi.org/{doi}" if doi else (w.get("id") or ""),
                        "is_retracted": bool(w.get("is_retracted", False)),
                    }
                )
            return out, "ok"
        except Exception as exc:
            return [], f"degraded:{type(exc).__name__}"

    def search_crossref(self, query: str, rows: int = 6) -> tuple[list[dict[str, Any]], str]:
        params = {"query.bibliographic": query[:240], "rows": str(rows)}
        url = f"https://api.crossref.org/works?{urllib.parse.urlencode(params)}"
        try:
            data = self._get_json(url, min_interval=0.15)
            out: list[dict[str, Any]] = []
            for item in (data.get("message") or {}).get("items") or []:
                titles = item.get("title") or []
                title = (titles[0] or "").strip() if titles else ""
                if not title:
                    continue
                authors = []
                for a in (item.get("author") or [])[:5]:
                    full = " ".join(p for p in (a.get("given"), a.get("family")) if p).strip()
                    if full:
                        authors.append(full)
                year = None
                for ykey in ("issued", "published-print", "published-online"):
                    parts = ((item.get(ykey) or {}).get("date-parts") or [[]])[0]
                    if parts and isinstance(parts[0], int):
                        year = parts[0]
                        break
                containers = item.get("container-title") or []
                journal = containers[0] if containers else ""
                doi = _normalize_doi(item.get("DOI"))
                updates = item.get("update-to") or []
                is_retracted = any(
                    isinstance(u, dict) and "retract" in str(u.get("type", "")).lower()
                    for u in updates
                )
                out.append(
                    {
                        "source_api": "crossref",
                        "title": title,
                        "abstract": _strip_xml_tags(item.get("abstract")),
                        "authors": authors,
                        "year": year,
                        "journal": journal,
                        "doi": doi,
                        "url": f"https://doi.org/{doi}" if doi else (item.get("URL") or ""),
                        "is_retracted": is_retracted,
                    }
                )
            return out, "ok"
        except Exception as exc:
            return [], f"degraded:{type(exc).__name__}"

    def search_europe_pmc(self, query: str, page_size: int = 5) -> tuple[list[dict[str, Any]], str]:
        params = {
            "query": query[:200],
            "format": "json",
            "resultType": "core",
            "pageSize": str(page_size),
        }
        url = f"https://www.ebi.ac.uk/europepmc/webservices/rest/search?{urllib.parse.urlencode(params)}"
        try:
            data = self._get_json(url, min_interval=0.2)
            out: list[dict[str, Any]] = []
            for item in (data.get("resultList") or {}).get("result") or []:
                title = (item.get("title") or "").strip().rstrip(".")
                if not title:
                    continue
                doi = _normalize_doi(item.get("doi"))
                author_str = item.get("authorString") or ""
                authors = [a.strip() for a in author_str.split(",") if a.strip()][:5]
                year_raw = item.get("pubYear")
                year = int(year_raw) if isinstance(year_raw, str) and year_raw.isdigit() else None
                out.append(
                    {
                        "source_api": "europe_pmc",
                        "title": title,
                        "abstract": _strip_xml_tags(item.get("abstractText")),
                        "authors": authors,
                        "year": year,
                        "journal": item.get("journalTitle") or "",
                        "doi": doi,
                        "url": f"https://doi.org/{doi}" if doi else f"https://europepmc.org/article/{item.get('source', 'MED')}/{item.get('id', '')}",
                        "is_retracted": False,
                    }
                )
            return out, "ok"
        except Exception as exc:
            return [], f"degraded:{type(exc).__name__}"

    def search_arxiv(self, query: str, max_results: int = 4) -> tuple[list[dict[str, Any]], str]:
        # Clean punctuation for arXiv boolean search
        clean_terms = [w for w in tokenize_words(query) if len(w) > 3 and w not in STOPWORDS][:8]
        if not clean_terms:
            return [], "skipped_empty_query"
        search_q = " AND ".join(f"all:{t}" for t in clean_terms[:6])
        params = {"search_query": search_q, "start": "0", "max_results": str(max_results)}
        url = f"https://export.arxiv.org/api/query?{urllib.parse.urlencode(params)}"
        try:
            xml_text = self._get_text(url, min_interval=0.6)
            root = ET.fromstring(xml_text)
            ns = {"atom": "http://www.w3.org/2005/Atom"}
            out: list[dict[str, Any]] = []
            for entry in root.findall("atom:entry", ns):
                title = re.sub(r"\s+", " ", (entry.findtext("atom:title", "", ns) or "")).strip()
                summary = re.sub(r"\s+", " ", (entry.findtext("atom:summary", "", ns) or "")).strip()
                entry_id = (entry.findtext("atom:id", "", ns) or "").strip()
                published = (entry.findtext("atom:published", "", ns) or "")[:4]
                year = int(published) if published.isdigit() else None
                authors = [
                    (a.findtext("atom:name", "", ns) or "").strip()
                    for a in entry.findall("atom:author", ns)
                ][:5]
                if title:
                    out.append(
                        {
                            "source_api": "arxiv",
                            "title": title,
                            "abstract": summary,
                            "authors": [a for a in authors if a],
                            "year": year,
                            "journal": "arXiv",
                            "doi": "",
                            "url": entry_id,
                            "is_retracted": False,
                        }
                    )
            return out, "ok"
        except Exception as exc:
            return [], f"degraded:{type(exc).__name__}"

    def search_scopus_optional(self, query: str, count: int = 5) -> tuple[list[dict[str, Any]], str]:
        if not self.scopus_api_key or ScopusClient is None:
            return [], "not_configured"
        try:
            client = ScopusClient(api_key=self.scopus_api_key)
            clean_terms = [w for w in tokenize_words(query) if len(w) > 3 and w not in STOPWORDS][:6]
            if not clean_terms:
                return [], "skipped_empty_query"
            q = " AND ".join(f'TITLE-ABS-KEY("{t}")' for t in clean_terms[:4])
            resp = client.search(q, count=count)
            out: list[dict[str, Any]] = []
            for item in resp.get("entries") or []:
                doi = _normalize_doi(item.get("doi"))
                out.append(
                    {
                        "source_api": "scopus",
                        "title": item.get("title") or "",
                        "abstract": item.get("description") or "",
                        "authors": [item.get("creator")] if item.get("creator") else [],
                        "year": item.get("year"),
                        "journal": item.get("publication_name") or "",
                        "doi": doi,
                        "url": f"https://doi.org/{doi}" if doi else (item.get("url") or ""),
                        "is_retracted": False,
                    }
                )
            return out, "ok"
        except Exception as exc:
            return [], f"degraded:{type(exc).__name__}"

    def lookup_doi(self, doi: str) -> tuple[dict[str, Any] | None, str]:
        """DOI-first authoritative lookup across Crossref then OpenAlex."""
        norm = _normalize_doi(doi)
        if not norm:
            return None, "invalid_doi"
        # 1. Crossref /works/{doi}
        cr_url = f"https://api.crossref.org/works/{urllib.parse.quote(norm, safe='')}"
        cr_degraded = False
        try:
            data = self._get_json(cr_url, min_interval=0.12)
            item = data.get("message") or {}
            titles = item.get("title") or []
            title = (titles[0] or "").strip() if titles else ""
            year = None
            for ykey in ("issued", "published-print", "published-online"):
                parts = ((item.get(ykey) or {}).get("date-parts") or [[]])[0]
                if parts and isinstance(parts[0], int):
                    year = parts[0]
                    break
            authors = [
                " ".join(p for p in (a.get("given"), a.get("family")) if p).strip()
                for a in (item.get("author") or [])[:5]
            ]
            updates = item.get("update-to") or []
            is_retracted = any(
                isinstance(u, dict) and "retract" in str(u.get("type", "")).lower()
                for u in updates
            )
            record = {
                "source_api": "crossref",
                "title": title,
                "abstract": _strip_xml_tags(item.get("abstract")),
                "authors": [a for a in authors if a],
                "year": year,
                "journal": (item.get("container-title") or [""])[0],
                "doi": norm,
                "url": f"https://doi.org/{norm}",
                "is_retracted": is_retracted,
            }
            # Enrich retraction & abstract via OpenAlex if abstract missing
            oa_rec, _ = self._lookup_doi_openalex(norm)
            if oa_rec:
                if oa_rec.get("is_retracted"):
                    record["is_retracted"] = True
                if not record["abstract"] and oa_rec.get("abstract"):
                    record["abstract"] = oa_rec["abstract"]
            return record, "ok"
        except urllib.error.HTTPError as exc:
            if exc.code != 404:
                cr_degraded = True
        except Exception:
            cr_degraded = True

        # 2. Fallback to OpenAlex DOI endpoint
        oa_rec, oa_status = self._lookup_doi_openalex(norm)
        if oa_rec is not None:
            return oa_rec, "ok"
        if cr_degraded and oa_status != "not_found":
            return None, "degraded"
        return None, "not_found"

    def _lookup_doi_openalex(self, norm_doi: str) -> tuple[dict[str, Any] | None, str]:
        doi_url = f"https://doi.org/{norm_doi}"
        params = {
            "select": "id,doi,title,publication_year,authorships,primary_location,abstract_inverted_index,is_retracted"
        }
        if self.mailto:
            params["mailto"] = self.mailto
        url = f"https://api.openalex.org/works/{urllib.parse.quote(doi_url, safe='')}?{urllib.parse.urlencode(params)}"
        try:
            w = self._get_json(url, min_interval=0.12)
            title = (w.get("title") or "").strip()
            authors = [
                a.get("author", {}).get("display_name", "")
                for a in (w.get("authorships") or [])[:5]
                if a.get("author", {}).get("display_name")
            ]
            loc = w.get("primary_location") or {}
            src = (loc.get("source") or {}).get("display_name") or ""
            return {
                "source_api": "openalex",
                "title": title,
                "abstract": _reconstruct_openalex_abstract(w.get("abstract_inverted_index")),
                "authors": authors,
                "year": w.get("publication_year"),
                "journal": src,
                "doi": norm_doi,
                "url": f"https://doi.org/{norm_doi}",
                "is_retracted": bool(w.get("is_retracted", False)),
            }, "ok"
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return None, "not_found"
            return None, f"degraded:HTTP{exc.code}"
        except Exception as exc:
            return None, f"degraded:{type(exc).__name__}"

    def lookup_title_triangulated(self, title: str) -> tuple[dict[str, Any] | None, list[str], list[str]]:
        """Search title across OpenAlex & Crossref (and S2 if needed).

        Returns `(best_match_record, indexes_queried_ok, indexes_degraded)`.
        """
        if not title or len(title.strip()) < 10:
            return None, [], []
        ok_indexes: list[str] = []
        degraded_indexes: list[str] = []
        best: dict[str, Any] | None = None
        best_sim = 0.0

        for name, fn in (("openalex", self.search_openalex), ("crossref", self.search_crossref)):
            records, status = fn(title, 5)
            if status == "ok":
                ok_indexes.append(name)
                for rec in records:
                    sim = _similarity(title, rec.get("title") or "")
                    if sim > best_sim:
                        best_sim = sim
                        best = dict(rec)
                        best["title_similarity"] = round(sim, 4)
            else:
                degraded_indexes.append(f"{name}:{status}")
            if best_sim >= 0.90:
                break

        if best is not None and best_sim >= 0.72:
            return best, ok_indexes, degraded_indexes
        return None, ok_indexes, degraded_indexes


# ---------------------------------------------------------------------------
# PILLAR 2: 1-Article vs Published Scientific Journals Similarity Check
# ---------------------------------------------------------------------------


def _select_search_probes(doc: LoadedDocument, max_probes: int = 8) -> list[str]:
    """Select distinctive domain-rich sentences/queries from title + body."""
    probes: list[str] = []
    if doc.title_guess and len(tokenize_words(doc.title_guess)) >= 5:
        probes.append(doc.title_guess)

    sents = split_sentences(doc.body_text)
    scored: list[tuple[float, str]] = []
    for s in sents:
        words = tokenize_words(s)
        if not (14 <= len(words) <= 45):
            continue
        content_words = [w for w in words if len(w) > 4 and w not in STOPWORDS]
        if len(content_words) < 7:
            continue
        # Prefer diverse, domain-specific sentences
        uniqueness = len(set(content_words)) / max(len(content_words), 1)
        score = len(content_words) * uniqueness
        scored.append((score, s))

    scored.sort(key=lambda x: x[0], reverse=True)
    # Spread probes across distinct vocabulary so we query diverse sections
    seen_sets: list[set[str]] = []
    for _, s in scored:
        cset = {w for w in tokenize_words(s) if len(w) > 4 and w not in STOPWORDS}
        if any(len(cset & prev) / max(len(cset | prev), 1) > 0.45 for prev in seen_sets):
            continue
        seen_sets.append(cset)
        # Compact query to top 16 words for scholarly API search
        q_words = [w for w in tokenize_words(s) if w not in STOPWORDS][:14]
        probes.append(" ".join(q_words))
        if len(probes) >= max_probes:
            break
    return probes[:max_probes]


def check_published_similarity(
    *,
    file_path: str | Path | None = None,
    text: str | None = None,
    max_probes: int = 6,
    exclude_quotes: bool = True,
    exclude_bibliography: bool = True,
    min_match_words: int = 6,
    exclude_dois: Sequence[str] = (),
    use_litellm_embeddings: bool = True,
    gateway: ScholarlyGateway | None = None,
    litellm_client: LiteLLMClient | None = None,
) -> dict[str, Any]:
    """Compare 1 manuscript against live published scientific journal literature."""
    doc = load_document(file_path=file_path, text=text, label="Target Manuscript")
    src = doc.body_text if exclude_bibliography else doc.raw_text
    filtered = apply_turnitin_filters(src, exclude_quotes=exclude_quotes)
    sents = split_sentences(filtered)
    probes = _select_search_probes(doc, max_probes=max(2, min(max_probes, 12)))

    gw = gateway or ScholarlyGateway()
    excluded_norm_dois = {_normalize_doi(d) for d in exclude_dois if d}

    api_status: dict[str, str] = {}
    candidates_by_key: dict[str, dict[str, Any]] = {}

    def _add_records(records: Sequence[dict[str, Any]]) -> None:
        for rec in records:
            doi = _normalize_doi(rec.get("doi"))
            if doi and doi in excluded_norm_dois:
                continue
            key = doi or _normalize_title(rec.get("title") or "")
            if not key:
                continue
            existing = candidates_by_key.get(key)
            if existing is None:
                candidates_by_key[key] = dict(rec)
            else:
                # Keep richer abstract / retraction signal
                if len(rec.get("abstract") or "") > len(existing.get("abstract") or ""):
                    existing["abstract"] = rec["abstract"]
                if rec.get("is_retracted"):
                    existing["is_retracted"] = True

    # Query OpenAlex & Crossref for all probes; Europe PMC & arXiv & optional Scopus for top probes
    for idx, probe in enumerate(probes):
        oa_recs, oa_st = gw.search_openalex(probe, per_page=6)
        api_status["openalex"] = oa_st
        _add_records(oa_recs)

        cr_recs, cr_st = gw.search_crossref(probe, rows=4)
        api_status["crossref"] = cr_st
        _add_records(cr_recs)

        if idx < 3:
            epmc_recs, epmc_st = gw.search_europe_pmc(probe, page_size=4)
            api_status["europe_pmc"] = epmc_st
            _add_records(epmc_recs)

        if idx < 2:
            arx_recs, arx_st = gw.search_arxiv(probe, max_results=3)
            api_status["arxiv"] = arx_st
            _add_records(arx_recs)

            sc_recs, sc_st = gw.search_scopus_optional(probe, count=4)
            api_status["scopus"] = sc_st
            _add_records(sc_recs)

    candidates = list(candidates_by_key.values())
    # Filter to candidates with meaningful text (title + abstract)
    comparable = [
        c for c in candidates if len(tokenize_words(f"{c.get('title', '')} {c.get('abstract', '')}")) >= 12
    ]

    # Precompute manuscript paragraphs for TF-IDF & optional LiteLLM semantic similarity
    ms_paras = split_paragraphs(filtered)[:35]
    semantic_engine = "disabled"
    para_embs: list[list[float]] | None = None
    cand_embs: list[list[float]] | None = None
    top_for_semantic = comparable[:20]

    if use_litellm_embeddings and ms_paras and top_for_semantic:
        client = litellm_client or LiteLLMClient()
        cand_texts = [f"{c.get('title', '')}. {c.get('abstract', '')}".strip() for c in top_for_semantic]
        vecs, status = client.embed_texts(ms_paras + cand_texts)
        if vecs is not None:
            para_embs = vecs[: len(ms_paras)]
            cand_embs = vecs[len(ms_paras) :]
            semantic_engine = status
        else:
            semantic_engine = f"degraded_local_tfidf_only ({status})"

    matched_sources: list[dict[str, Any]] = []
    matched_word_indices: set[int] = set()
    ms_words = tokenize_words(filtered)

    # Pre-index TF-IDF across manuscript paragraphs + candidates
    all_texts_for_tfidf = ms_paras + [
        f"{c.get('title', '')}. {c.get('abstract', '')}".strip() for c in comparable
    ]
    all_tfidf = _tfidf_vectors(all_texts_for_tfidf) if all_texts_for_tfidf else []
    ms_para_tfidf = all_tfidf[: len(ms_paras)]
    cand_tfidf = all_tfidf[len(ms_paras) :]

    # Map candidate index to optional semantic embedding index
    sem_idx_map = {id(c): i for i, c in enumerate(top_for_semantic)}

    for c_idx, cand in enumerate(comparable):
        cand_blob = f"{cand.get('title', '')}. {cand.get('abstract', '')}".strip()
        spans, cov_a_pct, _ = find_matched_spans(filtered, cand_blob, min_match_words=min_match_words, max_spans=10)

        for sp in spans:
            for w_pos in range(sp["start_word_a"], sp["end_word_a"]):
                matched_word_indices.add(w_pos)

        # Best paragraph TF-IDF & optional semantic match against this published paper
        best_lex = 0.0
        best_sem: float | None = None
        best_para_idx = -1
        sem_i = sem_idx_map.get(id(cand))
        for p_idx, p_vec in enumerate(ms_para_tfidf):
            lex = _cosine_sparse(p_vec, cand_tfidf[c_idx])
            sem = (
                _cosine_dense(para_embs[p_idx], cand_embs[sem_i])
                if (para_embs is not None and cand_embs is not None and sem_i is not None)
                else None
            )
            if max(lex, sem or 0.0) > max(best_lex, best_sem or 0.0):
                best_lex = lex
                best_sem = sem
                best_para_idx = p_idx

        # Also check sentence-level overlap against candidate abstract sentences
        cand_sents = split_sentences(cand_blob)
        best_sent_pair: dict[str, Any] | None = None
        best_sent_sim = 0.0
        if cand_sents and sents:
            cand_s_shingles = [_word_shingles(tokenize_words(cs), k=3) for cs in cand_sents]
            for ms_s in sents[:80]:
                ms_sh = _word_shingles(tokenize_words(ms_s), k=3)
                if not ms_sh:
                    continue
                for cs, c_sh in zip(cand_sents, cand_s_shingles):
                    if not c_sh:
                        continue
                    ov = len(ms_sh & c_sh) / max(min(len(ms_sh), len(c_sh)), 1)
                    if ov > best_sent_sim:
                        best_sent_sim = ov
                        best_sent_pair = {
                            "manuscript_sentence": ms_s[:280],
                            "published_sentence": cs[:280],
                            "trigram_overlap_pct": round(ov * 100.0, 1),
                        }

        # Include candidate if it shows verbatim span, moderate lexical overlap, or high semantic similarity
        if spans or best_lex >= 0.28 or best_sent_sim >= 0.30 or (best_sem is not None and best_sem >= 0.70):
            if spans and any(sp["word_count"] >= 10 for sp in spans):
                match_type = "VERBATIM_PASSAGE"
            elif spans or best_sent_sim >= 0.45:
                match_type = "MOSAIC_OR_NEAR_VERBATIM"
            elif best_sem is not None and best_sem >= 0.70 and best_lex < 0.35:
                match_type = "SEMANTIC_PARAPHRASE"
            else:
                match_type = "TOPICAL_OR_LEXICAL_OVERLAP"

            # Check if candidate looks like author's own preprint/exact same title
            title_sim = _similarity(doc.title_guess, cand.get("title") or "")
            possible_self_preprint = title_sim >= 0.80

            source_match_score = round(
                min(100.0, max(cov_a_pct, best_lex * 100.0, best_sent_sim * 100.0)), 2
            )
            matched_sources.append(
                {
                    "title": cand.get("title") or "",
                    "authors": cand.get("authors") or [],
                    "year": cand.get("year"),
                    "journal": cand.get("journal") or "",
                    "doi": cand.get("doi") or "",
                    "url": cand.get("url") or "",
                    "source_api": cand.get("source_api") or "",
                    "is_retracted": bool(cand.get("is_retracted", False)),
                    "possible_self_preprint": possible_self_preprint,
                    "match_type": match_type,
                    "verbatim_coverage_pct": cov_a_pct,
                    "paragraph_tfidf_cosine": round(best_lex, 4),
                    "paragraph_semantic_cosine": round(best_sem, 4) if best_sem is not None else None,
                    "best_paragraph_index": best_para_idx + 1 if best_para_idx >= 0 else None,
                    "source_similarity_score_pct": source_match_score,
                    "matched_spans": spans[:5],
                    "closest_sentence_pair": best_sent_pair if best_sent_sim >= 0.25 else None,
                }
            )

    matched_sources.sort(
        key=lambda x: (
            x["match_type"] == "VERBATIM_PASSAGE",
            x["verbatim_coverage_pct"],
            x["source_similarity_score_pct"],
        ),
        reverse=True,
    )

    overall_verbatim_pct = round((len(matched_word_indices) / max(len(ms_words), 1)) * 100.0, 2)
    # Weighted published similarity estimate (excluding self-preprint if flagged separately)
    non_self = [m for m in matched_sources if not m["possible_self_preprint"]]
    max_source_lex = max((m["paragraph_tfidf_cosine"] * 100.0 for m in non_self), default=0.0)
    estimated_similarity_pct = round(
        min(100.0, max(overall_verbatim_pct, 0.7 * overall_verbatim_pct + 0.3 * max_source_lex)),
        2,
    )

    if overall_verbatim_pct >= 15.0 or any(m["match_type"] == "VERBATIM_PASSAGE" for m in non_self):
        risk_tier = "ELEVATED_REVIEW_REQUIRED"
    elif estimated_similarity_pct >= 12.0:
        risk_tier = "MODERATE_OVERLAP"
    else:
        risk_tier = "LOW_OVERLAP_IN_OPEN_INDEXES"

    recommendations: list[str] = []
    verbatim_sources = [m for m in non_self if m["match_type"] == "VERBATIM_PASSAGE"]
    if verbatim_sources:
        recommendations.append(
            f"Detected {len(verbatim_sources)} published source(s) with verbatim spans >= {min_match_words} words. "
            "Review matched passages, add proper quotation marks + citation, or rewrite in original prose."
        )
    if any(m["possible_self_preprint"] for m in matched_sources):
        recommendations.append(
            "One or more matched records share a >=80% title match with this manuscript (likely your own preprint/earlier publication). "
            "Pass its DOI in `exclude_dois` if excluding self-preprint overlap."
        )
    if not recommendations:
        recommendations.append(
            "No substantial verbatim overlap detected across queried open scholarly indexes. "
            "Note that closed-access full-text behind publisher paywalls is outside open API coverage."
        )

    return {
        "mode": "check_published_similarity",
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "manuscript": doc.to_metadata(),
        "filters": {
            "exclude_quotes": exclude_quotes,
            "exclude_bibliography": exclude_bibliography,
            "min_match_words": min_match_words,
            "exclude_dois": list(excluded_norm_dois),
        },
        "semantic_engine": semantic_engine,
        "coverage_boundary": {
            "api_status": api_status,
            "probes_executed": len(probes),
            "unique_published_records_retrieved": len(candidates),
            "records_with_comparable_abstract": len(comparable),
            "limitation_notice": (
                "Checks against open scholarly metadata, reconstructed OpenAlex abstracts, Crossref/Europe PMC/arXiv abstracts, "
                "and optional Scopus Search metadata. Closed-access publisher full-text PDFs and private institutional student "
                "repositories (such as Turnitin's proprietary database) are outside open API reach."
            ),
        },
        "summary": {
            "estimated_published_similarity_pct": estimated_similarity_pct,
            "verbatim_word_coverage_pct": overall_verbatim_pct,
            "risk_tier": risk_tier,
            "matched_sources_count": len(matched_sources),
            "verbatim_sources_count": len(verbatim_sources),
        },
        "matched_sources": matched_sources[:20],
        "recommendations": recommendations,
    }


# ---------------------------------------------------------------------------
# PILLAR 3: AI Writing Signal Detection & Ethical Academic Revision Advice
# ---------------------------------------------------------------------------


def _compute_mattr(tokens: Sequence[str], window: int = 50) -> float:
    """Moving-Average Type-Token Ratio (length-invariant lexical diversity)."""
    if not tokens:
        return 0.0
    if len(tokens) <= window:
        return len(set(tokens)) / len(tokens)
    ratios = []
    for i in range(len(tokens) - window + 1):
        seg = tokens[i : i + window]
        ratios.append(len(set(seg)) / window)
    return sum(ratios) / len(ratios)


def detect_ai_writing_signals(
    *,
    file_path: str | Path | None = None,
    text: str | None = None,
    exclude_bibliography: bool = True,
    use_litellm_judge: bool = False,
    litellm_client: LiteLLMClient | None = None,
) -> dict[str, Any]:
    """Audit manuscript for heuristic AI writing signals, AI-isms, & tortured phrases.

    Produces transparent, explainable stylometry + ethical academic revision
    recommendations. Explicitly labeled as a heuristic signal score (NOT a
    proprietary Turnitin neural classifier verdict).
    """
    doc = load_document(file_path=file_path, text=text, label="Target Manuscript")
    target_text = doc.body_text if exclude_bibliography else doc.raw_text
    paragraphs = split_paragraphs(target_text)
    sentences = split_sentences(target_text)
    tokens = tokenize_words(target_text)

    # 1. Burstiness / Sentence-length variance
    sent_lengths = [len(tokenize_words(s)) for s in sentences]
    mean_len = statistics.mean(sent_lengths) if sent_lengths else 0.0
    std_len = statistics.stdev(sent_lengths) if len(sent_lengths) >= 2 else 0.0
    burstiness_cv = (std_len / mean_len) if mean_len > 0 else 0.0

    # 2. Lexical diversity (MATTR-50)
    mattr_50 = _compute_mattr(tokens, window=50)

    # 3. Repeated 4-gram density & sentence opener monotony
    four_grams = [tuple(tokens[i : i + 4]) for i in range(max(0, len(tokens) - 3))]
    fg_counts = collections.Counter(four_grams)
    repeated_4grams = sum(c - 1 for c in fg_counts.values() if c > 1)
    rep_4gram_rate = (repeated_4grams / max(len(four_grams), 1)) * 100.0

    openers = [
        " ".join(tokenize_words(s)[:2]) for s in sentences if len(tokenize_words(s)) >= 2
    ]
    opener_counts = collections.Counter(openers)
    top_opener_ratio = (
        (opener_counts.most_common(1)[0][1] / max(len(openers), 1)) if opener_counts else 0.0
    )

    # 4. Scan AI-ism catalog & tortured phrases per paragraph
    category_counts: collections.Counter[str] = collections.Counter()
    flagged_sentences: list[dict[str, Any]] = []
    tortured_hits: list[dict[str, Any]] = []
    paragraph_scores: list[dict[str, Any]] = []

    lower_full = target_text.lower()
    for bad_phrase, standard_term in TORTURED_PHRASES:
        if bad_phrase in lower_full:
            tortured_hits.append(
                {
                    "tortured_phrase": bad_phrase,
                    "likely_standard_term": standard_term,
                    "severity": "HIGH",
                    "advice": f"Verify whether '{bad_phrase}' is an automated-paraphrase artifact for '{standard_term}' and restore accurate domain terminology.",
                }
            )

    total_weighted_hits = 0.0
    for p_idx, para in enumerate(paragraphs):
        p_sents = split_sentences(para)
        p_lens = [len(tokenize_words(s)) for s in p_sents]
        p_mean = statistics.mean(p_lens) if p_lens else 0.0
        p_std = statistics.stdev(p_lens) if len(p_lens) >= 2 else 0.0
        p_cv = (p_std / p_mean) if p_mean > 0 else 0.5
        p_words = max(len(tokenize_words(para)), 1)

        p_hits = 0.0
        p_cats: set[str] = set()
        for sent in p_sents:
            for pat in AI_ISM_PATTERNS:
                for m in pat["regex"].finditer(sent):
                    category_counts[pat["category"]] += 1
                    p_hits += pat["weight"]
                    total_weighted_hits += pat["weight"]
                    p_cats.add(pat["category"])
                    if len(flagged_sentences) < 60:
                        flagged_sentences.append(
                            {
                                "paragraph_index": p_idx + 1,
                                "category": pat["category"],
                                "label": pat["label"],
                                "matched_phrase": m.group(0).strip(),
                                "sentence": sent[:320],
                                "revision_advice": pat["advice"],
                            }
                        )

        # Paragraph-level heuristic risk score (0-100)
        density_per_100w = (p_hits / p_words) * 100.0
        uniformity_penalty = max(0.0, (0.38 - p_cv) * 65.0) if len(p_sents) >= 3 else 0.0
        p_score = round(min(100.0, density_per_100w * 14.0 + uniformity_penalty), 1)
        paragraph_scores.append(
            {
                "paragraph_index": p_idx + 1,
                "word_count": p_words,
                "sentence_count": len(p_sents),
                "burstiness_cv": round(p_cv, 3),
                "ai_signal_score": p_score,
                "flagged_categories": sorted(p_cats),
                "preview": para[:180],
            }
        )

    # Document-level composite heuristic AI-Writing Signal Score (0-100)
    word_basis = max(len(tokens), 1)
    ai_ism_density = (total_weighted_hits / word_basis) * 100.0  # weighted hits per 100 words
    score_ai_isms = min(55.0, ai_ism_density * 18.0)
    score_burstiness = min(22.0, max(0.0, (0.42 - burstiness_cv) * 75.0)) if len(sentences) >= 6 else 0.0
    score_lexical = min(13.0, max(0.0, (0.72 - mattr_50) * 55.0)) if len(tokens) >= 120 else 0.0
    score_monotony = min(10.0, max(0.0, (top_opener_ratio - 0.12) * 45.0) + max(0.0, (rep_4gram_rate - 1.5) * 2.5))
    score_tortured = min(20.0, len(tortured_hits) * 10.0)

    ai_signal_score = round(
        min(100.0, score_ai_isms + score_burstiness + score_lexical + score_monotony + score_tortured),
        1,
    )

    if ai_signal_score >= 60.0:
        risk_tier = "HIGH"
    elif ai_signal_score >= 38.0:
        risk_tier = "ELEVATED"
    elif ai_signal_score >= 20.0:
        risk_tier = "MODERATE"
    else:
        risk_tier = "LOW"

    # Optional LiteLLM advisory second opinion (strictly separated from deterministic score)
    advisory_llm: dict[str, Any] = {"status": "disabled"}
    if use_litellm_judge:
        client = litellm_client or LiteLLMClient()
        sample_prose = "\n\n".join(paragraphs[:6])
        ans, st = client.chat_audit(
            system_prompt=(
                "You are an academic copyeditor auditing scholarly prose for robotic AI-like phrasing, "
                "over-generalization, and weak specificity. Return a concise bulleted list of 3-5 ethical "
                "academic style improvements without inventing facts."
            ),
            user_prompt=sample_prose,
        )
        advisory_llm = {"status": st, "feedback": ans}

    # Build ethical academic revision recommendations
    recommendations: list[str] = []
    if category_counts["significance_inflation"]:
        recommendations.append(
            f"Replace {category_counts['significance_inflation']} instance(s) of significance-inflation phrasing "
            "(e.g., 'pivotal role', 'delve into', 'cutting-edge') with domain-specific mechanisms and empirical metrics."
        )
    if category_counts["formulaic_transitions"]:
        recommendations.append(
            f"Trim {category_counts['formulaic_transitions']} formulaic transitions ('Furthermore,', 'Moreover,', 'In conclusion,') "
            "and connect paragraphs via substantive conceptual bridges."
        )
    if category_counts["participial_pileup"]:
        recommendations.append(
            f"Refactor {category_counts['participial_pileup']} trailing participial '-ing' clause(s) into concise, direct analytical sentences."
        )
    if len(sentences) >= 6 and burstiness_cv < 0.35:
        recommendations.append(
            f"Sentence length cadence is unusually uniform (CV={burstiness_cv:.2f}). Vary sentence structure naturally by pairing concise claim sentences with detailed methodological explanations."
        )
    if tortured_hits:
        recommendations.append(
            f"CRITICAL: Detected {len(tortured_hits)} tortured phrase(s) indicative of automated synonym-spinning. Restore standard disciplinary terminology immediately."
        )
    if not recommendations:
        recommendations.append(
            "Stylometric indicators and phrase density are within typical academic prose ranges. Still verify substantive originality and proper AI-assistance disclosure per target journal policy."
        )

    high_risk_paragraphs = sorted(
        [p for p in paragraph_scores if p["ai_signal_score"] >= 25.0],
        key=lambda x: x["ai_signal_score"],
        reverse=True,
    )

    return {
        "mode": "detect_ai_writing_signals",
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "manuscript": doc.to_metadata(),
        "methodology_disclaimer": (
            "Heuristic stylometry + academic AI-ism & tortured-phrase audit. "
            "Provides transparent sentence-level signals for ethical scholarly revision; "
            "NOT a proprietary Turnitin neural classifier score and NEVER definitive proof of authorship."
        ),
        "summary": {
            "ai_signal_score": ai_signal_score,
            "risk_tier": risk_tier,
            "total_ai_ism_hits": sum(category_counts.values()),
            "tortured_phrase_hits": len(tortured_hits),
            "flagged_paragraphs_count": len(high_risk_paragraphs),
        },
        "stylometry": {
            "mean_sentence_words": round(mean_len, 2),
            "std_sentence_words": round(std_len, 2),
            "burstiness_cv": round(burstiness_cv, 3),
            "lexical_diversity_mattr50": round(mattr_50, 3),
            "repeated_4gram_rate_pct": round(rep_4gram_rate, 2),
            "top_sentence_opener_ratio": round(top_opener_ratio, 3),
        },
        "category_breakdown": dict(category_counts),
        "tortured_phrases": tortured_hits,
        "high_risk_paragraphs": high_risk_paragraphs[:15],
        "flagged_sentences": flagged_sentences[:35],
        "advisory_llm_audit": advisory_llm,
        "ethical_revision_recommendations": recommendations,
    }


# ---------------------------------------------------------------------------
# PILLAR 4: Hallucination & Citation Integrity Audit
# ---------------------------------------------------------------------------


def parse_reference_entries(references_text: str) -> list[dict[str, Any]]:
    """Parse numbered, bracketed, or hanging bibliography entries into structured records."""
    if not references_text.strip():
        return []

    raw_lines = [ln.rstrip() for ln in references_text.splitlines()]
    entries_raw: list[str] = []
    current: list[str] = []

    new_entry_re = re.compile(
        r"^(?:\[\d+\]|\d+\.\s+|[-*•]\s+|[A-Z][A-Za-zÀ-ÖØ-öø-ÿ\-']+,\s+[A-Z]\.)"
    )
    for ln in raw_lines:
        stripped = ln.strip()
        if not stripped:
            if current:
                entries_raw.append(" ".join(current).strip())
                current = []
            continue
        if new_entry_re.match(stripped) and current:
            entries_raw.append(" ".join(current).strip())
            current = [stripped]
        else:
            current.append(stripped)
    if current:
        entries_raw.append(" ".join(current).strip())

    parsed: list[dict[str, Any]] = []
    for idx, raw in enumerate(entries_raw, start=1):
        if len(raw) < 20:
            continue
        num_match = re.match(r"^(?:\[(\d+)\]|(\d+)\.)\s*", raw)
        ref_num = int(num_match.group(1) or num_match.group(2)) if num_match else idx
        body = raw[num_match.end() :].strip() if num_match else raw
        body = re.sub(r"^[-*•]\s*", "", body)

        doi_match = _DOI_RE.search(body)
        doi = _normalize_doi(doi_match.group(1)) if doi_match else ""

        url_match = _URL_RE.search(body)
        url = url_match.group(0).rstrip(".,;)") if url_match else ""

        year_match = _YEAR_RE.search(body)
        year = int(year_match.group(1)) if year_match else None

        # Heuristic author & title extraction (handles APA & IEEE/Vancouver patterns)
        first_author_surname = ""
        author_part = body.split("(")[0] if "(" in body[:160] else body.split(".")[0]
        surname_m = re.search(r"\b([A-Z][A-Za-zÀ-ÖØ-öø-ÿ\-']{2,})\b", author_part)
        if surname_m:
            first_author_surname = surname_m.group(1).lower()

        title = ""
        # 1. Quoted title (IEEE / MLA style)
        q_title = re.search(r'["\u201c]([^"\u201d]{15,300})["\u201d]', body)
        if q_title:
            title = q_title.group(1).strip().rstrip(".,")
        else:
            # 2. APA style: "(2023). Title here. Journal..."
            apa_m = re.search(r"\((?:19|20)\d{2}[a-z]?\)\.\s*([^.?!]{15,300})[.?!]", body)
            if apa_m:
                title = apa_m.group(1).strip()
            else:
                # 3. Fallback: longest dot-separated segment after author segment
                segments = [s.strip() for s in re.split(r"\.\s+", body) if len(s.strip()) >= 18]
                non_url_segs = [s for s in segments[1:] if not s.lower().startswith(("http", "doi", "available", "retrieved"))]
                if non_url_segs:
                    title = non_url_segs[0].strip()
                elif segments:
                    title = segments[0].strip()

        parsed.append(
            {
                "index": idx,
                "ref_number": ref_num,
                "raw": raw[:600],
                "first_author_surname": first_author_surname,
                "year": year,
                "title": title[:300],
                "doi": doi,
                "url": url,
            }
        )
    return parsed


def extract_in_text_citations(body_text: str) -> dict[str, Any]:
    """Extract numeric and author-year in-text citations with citing sentence context."""
    numeric_cited: set[int] = set()
    author_year_cited: list[dict[str, Any]] = []
    citing_sentences: list[dict[str, Any]] = []

    for sent in split_sentences(body_text):
        # Numeric citations like [1], [2, 5], [3-6]
        for m in re.finditer(r"\[\s*(\d+(?:\s*[-–,]\s*\d+)*)\s*\]", sent):
            nums: list[int] = []
            for part in re.split(r"\s*,\s*", m.group(1)):
                rng = re.split(r"\s*[-–]\s*", part.strip())
                if len(rng) == 2 and rng[0].isdigit() and rng[1].isdigit():
                    lo, hi = int(rng[0]), int(rng[1])
                    if 1 <= lo <= hi <= 500 and (hi - lo) <= 30:
                        nums.extend(range(lo, hi + 1))
                elif len(rng) == 1 and rng[0].isdigit():
                    val = int(rng[0])
                    if 1 <= val <= 500:
                        nums.append(val)
            for n in nums:
                numeric_cited.add(n)
                citing_sentences.append({"kind": "numeric", "ref_number": n, "sentence": sent})

        # Parenthetical author-year: (Smith et al., 2023; Doe & Roe, 2021)
        for paren in re.finditer(r"\(([^()]{5,180})\)", sent):
            inner = paren.group(1)
            for chunk in inner.split(";"):
                ay = re.search(
                    r"\b([A-Z][A-Za-zÀ-ÖØ-öø-ÿ\-']{2,})(?:\s+(?:et\s+al\.|&\s+[A-Z][A-Za-z\-']+|and\s+[A-Z][A-Za-z\-']+))?,?\s*((?:19|20)\d{2})[a-z]?\b",
                    chunk,
                )
                if ay:
                    rec = {"surname": ay.group(1).lower(), "year": int(ay.group(2))}
                    author_year_cited.append(rec)
                    citing_sentences.append({"kind": "author_year", **rec, "sentence": sent})

        # Narrative author-year: Smith et al. (2023)
        for nar in re.finditer(
            r"\b([A-Z][A-Za-zÀ-ÖØ-öø-ÿ\-']{2,})(?:\s+(?:et\s+al\.|&\s+[A-Z][A-Za-z\-']+|and\s+[A-Z][A-Za-z\-']+))?\s*\(((?:19|20)\d{2})[a-z]?\)",
            sent,
        ):
            rec = {"surname": nar.group(1).lower(), "year": int(nar.group(2))}
            author_year_cited.append(rec)
            citing_sentences.append({"kind": "author_year", **rec, "sentence": sent})

    # Deduplicate author-year pairs
    unique_ay = sorted({(r["surname"], r["year"]) for r in author_year_cited})
    return {
        "style_detected": (
            "numeric"
            if len(numeric_cited) > len(unique_ay)
            else ("author_year" if unique_ay else "none_detected")
        ),
        "numeric_citations": sorted(numeric_cited),
        "author_year_citations": [{"surname": s, "year": y} for s, y in unique_ay],
        "citing_sentences": citing_sentences,
    }


def _scan_uncited_assertions(body_text: str, max_items: int = 20) -> list[dict[str, Any]]:
    """Flag sentences making strong empirical or literature claims without any citation."""
    findings: list[dict[str, Any]] = []
    for s_idx, sent in enumerate(split_sentences(body_text), start=1):
        if _IN_TEXT_CITE_DETECT_RE.search(sent):
            continue
        # Skip methodology/our-own-result framing
        if re.search(r"\b(?:our\s+(?:study|results|model|experiments|findings)|this\s+(?:paper|study|work)|we\s+(?:found|observed|measured|propose|evaluate)|table\s+\d+|fig(?:ure)?\.?\s+\d+)\b", sent, re.IGNORECASE):
            continue
        for pat in _UNCITED_ASSERTION_PATTERNS:
            m = pat.search(sent)
            if m:
                findings.append(
                    {
                        "sentence_index": s_idx,
                        "trigger": m.group(0),
                        "sentence": sent[:300],
                        "advice": "Provide a verifiable primary citation for this empirical figure or literature assertion (or clarify if it is your own experimental result).",
                    }
                )
                break
        if len(findings) >= max_items:
            break
    return findings


def audit_citations_and_hallucinations(
    *,
    file_path: str | Path | None = None,
    text: str | None = None,
    verify_online: bool = True,
    max_refs_to_verify: int = 30,
    gateway: ScholarlyGateway | None = None,
) -> dict[str, Any]:
    """Audit citations for orphans, hallucinated papers, DOI mismatches, retractions, & claim drift."""
    doc = load_document(file_path=file_path, text=text, label="Target Manuscript")
    in_text = extract_in_text_citations(doc.body_text)
    references = parse_reference_entries(doc.references_text)

    # 1. Orphan & Uncited reconciliation
    orphan_in_text: list[dict[str, Any]] = []
    uncited_references: list[dict[str, Any]] = []

    # Non-author tokens commonly appearing before years inside parentheses
    non_author_tokens = frozenset(
        {
            "table", "figure", "fig", "section", "chapter", "wave", "phase", "stage",
            "version", "scopus", "prisma", "openalex", "crossref", "pubmed", "arxiv",
            "january", "february", "march", "april", "may", "june", "july", "august",
            "september", "october", "november", "december", "since", "from", "between",
            "through", "until", "before", "after", "around", "circa", "year", "years",
        }
    )

    if references:
        ref_nums = {r["ref_number"] for r in references}
        ref_ay = {(r["first_author_surname"], r["year"]) for r in references if r["first_author_surname"] and r["year"]}
        ref_surnames = {r["first_author_surname"] for r in references if r["first_author_surname"]}

        for n in in_text["numeric_citations"]:
            if n not in ref_nums:
                orphan_in_text.append({"kind": "numeric", "citation": f"[{n}]"})

        # Only audit author-year orphans when the manuscript actually uses author-year style
        # (avoids false positives on parenthetical dates/acronyms in numeric IEEE/Elsevier drafts)
        if in_text["style_detected"] == "author_year":
            for ay in in_text["author_year_citations"]:
                if ay["surname"] in non_author_tokens:
                    continue
                key = (ay["surname"], ay["year"])
                if key not in ref_ay and ay["surname"] not in ref_surnames:
                    orphan_in_text.append(
                        {"kind": "author_year", "citation": f"{ay['surname'].title()} ({ay['year']})"}
                    )

        cited_nums = set(in_text["numeric_citations"])
        cited_ay_surnames = {ay["surname"] for ay in in_text["author_year_citations"]}
        for ref in references:
            is_cited = (
                (ref["ref_number"] in cited_nums)
                or (ref["first_author_surname"] and ref["first_author_surname"] in cited_ay_surnames)
            )
            if not is_cited and (cited_nums or cited_ay_surnames):
                uncited_references.append(
                    {"ref_number": ref["ref_number"], "title": ref["title"], "year": ref["year"]}
                )

    # 2. Live multi-index verification (DOI-first + title triangulation)
    gw = gateway or ScholarlyGateway()
    verification_results: list[dict[str, Any]] = []
    claim_grounding_advisories: list[dict[str, Any]] = []
    status_counts: collections.Counter[str] = collections.Counter()

    # Map references to citing sentences for claim-vs-abstract grounding
    sents_by_refnum: dict[int, list[str]] = collections.defaultdict(list)
    sents_by_surname: dict[str, list[str]] = collections.defaultdict(list)
    for cs in in_text["citing_sentences"]:
        if cs["kind"] == "numeric":
            sents_by_refnum[cs["ref_number"]].append(cs["sentence"])
        else:
            sents_by_surname[cs["surname"]].append(cs["sentence"])

    refs_to_check = references[: max(0, min(max_refs_to_verify, 150))] if verify_online else []
    for ref in refs_to_check:
        doi = ref["doi"]
        title = ref["title"]
        verdict = "UNVERIFIED_API_DEGRADED"
        matched_record: dict[str, Any] | None = None
        notes: list[str] = []

        if doi:
            rec, st = gw.lookup_doi(doi)
            if rec is not None:
                matched_record = rec
                if rec.get("is_retracted"):
                    verdict = "RETRACTED"
                    notes.append("Authoritative index flags this DOI as RETRACTED.")
                elif title and rec.get("title"):
                    tsim = _similarity(title, rec["title"])
                    if tsim < 0.65:
                        verdict = "DOI_MISMATCH"
                        notes.append(
                            f"DOI resolves to a DIFFERENT paper ('{rec['title'][:120]}', title similarity={tsim:.2f}). Classic hallucination/copy error."
                        )
                    elif ref["year"] and rec.get("year") and abs(int(ref["year"]) - int(rec["year"])) > 1:
                        verdict = "METADATA_MISMATCH"
                        notes.append(
                            f"Year mismatch: manuscript cites {ref['year']} vs registry {rec['year']}."
                        )
                    else:
                        verdict = "VERIFIED"
                else:
                    verdict = "VERIFIED"
            elif st == "not_found":
                # DOI does not exist! Try title fallback to see if DOI is hallucinated
                t_rec, ok_idx, deg_idx = gw.lookup_title_triangulated(title)
                if t_rec is not None:
                    matched_record = t_rec
                    verdict = "DOI_MISMATCH"
                    notes.append(
                        f"Cited DOI '{doi}' returned 404, but title matches paper with DOI '{t_rec.get('doi') or 'none'}'."
                    )
                elif ok_idx:
                    verdict = "SUSPECTED_HALLUCINATION"
                    notes.append(
                        f"DOI '{doi}' returned 404 AND title was not found in {', '.join(ok_idx)}."
                    )
                else:
                    verdict = "UNVERIFIED_API_DEGRADED"
                    notes.append("All scholarly APIs degraded during lookup.")
            else:
                verdict = "UNVERIFIED_API_DEGRADED"
                notes.append("DOI lookup degraded.")
        else:
            t_rec, ok_idx, deg_idx = gw.lookup_title_triangulated(title)
            if t_rec is not None:
                matched_record = t_rec
                if t_rec.get("is_retracted"):
                    verdict = "RETRACTED"
                    notes.append("Authoritative index flags matched paper as RETRACTED.")
                elif ref["year"] and t_rec.get("year") and abs(int(ref["year"]) - int(t_rec["year"])) > 1:
                    verdict = "METADATA_MISMATCH"
                    notes.append(
                        f"Year mismatch: manuscript cites {ref['year']} vs registry {t_rec['year']}."
                    )
                else:
                    verdict = "VERIFIED"
            elif ok_idx:
                verdict = "SUSPECTED_HALLUCINATION"
                notes.append(f"Title not matched across queried index(es): {', '.join(ok_idx)}.")
            else:
                verdict = "UNVERIFIED_API_DEGRADED"
                notes.append(f"Lookup degraded ({', '.join(deg_idx) or 'no title extracted'}).")

        status_counts[verdict] += 1

        # Claim-vs-abstract grounding advisory for verified citations with abstracts
        if verdict == "VERIFIED" and matched_record and matched_record.get("abstract"):
            citing_list = (
                sents_by_refnum.get(ref["ref_number"], [])
                or sents_by_surname.get(ref["first_author_surname"], [])
            )
            if citing_list:
                abs_tokens = {
                    w for w in tokenize_words(f"{matched_record.get('title', '')} {matched_record['abstract']}")
                    if len(w) > 3 and w not in STOPWORDS
                }
                for c_sent in citing_list[:2]:
                    c_tokens = {w for w in tokenize_words(c_sent) if len(w) > 3 and w not in STOPWORDS}
                    if len(c_tokens) >= 6 and abs_tokens:
                        overlap = len(c_tokens & abs_tokens) / len(c_tokens)
                        if overlap < 0.10:
                            claim_grounding_advisories.append(
                                {
                                    "ref_number": ref["ref_number"],
                                    "cited_title": matched_record.get("title", "")[:160],
                                    "doi": matched_record.get("doi", ""),
                                    "citing_sentence": c_sent[:260],
                                    "keyword_overlap_ratio": round(overlap, 3),
                                    "advisory": (
                                        "Low lexical overlap between the citing sentence and the cited paper's abstract. "
                                        "Verify that the cited paper actually supports this specific claim (possible misattribution or context drift)."
                                    ),
                                }
                            )

        verification_results.append(
            {
                "ref_number": ref["ref_number"],
                "manuscript_title": title,
                "manuscript_year": ref["year"],
                "manuscript_doi": doi,
                "verdict": verdict,
                "notes": notes,
                "registry_match": (
                    {
                        "source_api": matched_record.get("source_api"),
                        "title": matched_record.get("title"),
                        "year": matched_record.get("year"),
                        "journal": matched_record.get("journal"),
                        "doi": matched_record.get("doi"),
                        "url": matched_record.get("url"),
                        "is_retracted": matched_record.get("is_retracted", False),
                    }
                    if matched_record
                    else None
                ),
            }
        )

    uncited_assertions = _scan_uncited_assertions(doc.body_text)

    # Citation Integrity Score (0-100)
    checked_clean = (
        status_counts["VERIFIED"]
        + status_counts["DOI_MISMATCH"]
        + status_counts["SUSPECTED_HALLUCINATION"]
        + status_counts["RETRACTED"]
        + status_counts["METADATA_MISMATCH"]
    )
    if checked_clean > 0:
        critical_bad = (
            status_counts["DOI_MISMATCH"]
            + status_counts["SUSPECTED_HALLUCINATION"]
            + status_counts["RETRACTED"]
        )
        minor_bad = status_counts["METADATA_MISMATCH"]
        base_score = 100.0 * (1.0 - (critical_bad * 1.0 + minor_bad * 0.35) / checked_clean)
        orphan_penalty = min(15.0, len(orphan_in_text) * 3.0)
        integrity_score = round(max(0.0, base_score - orphan_penalty), 1)
    else:
        integrity_score = None

    recommendations: list[str] = []
    if status_counts["RETRACTED"]:
        recommendations.append(
            f"CRITICAL: Remove or explicitly justify {status_counts['RETRACTED']} RETRACTED reference(s) immediately."
        )
    if status_counts["DOI_MISMATCH"] or status_counts["SUSPECTED_HALLUCINATION"]:
        recommendations.append(
            f"CRITICAL: Inspect {status_counts['DOI_MISMATCH']} DOI mismatch(es) and "
            f"{status_counts['SUSPECTED_HALLUCINATION']} unverified/suspected hallucinated reference(s) against publisher records."
        )
    if orphan_in_text:
        recommendations.append(
            f"Reconcile {len(orphan_in_text)} orphan in-text citation(s) missing from the References list."
        )
    if uncited_references:
        recommendations.append(
            f"Check {len(uncited_references)} reference entry(ies) listed in the bibliography but never cited in the body text."
        )
    if claim_grounding_advisories:
        recommendations.append(
            f"Review {len(claim_grounding_advisories)} claim-vs-abstract grounding advisory(ies) to ensure cited papers support the exact claim made."
        )
    if uncited_assertions:
        recommendations.append(
            f"Found {len(uncited_assertions)} potentially uncited empirical/literature assertion(s); attach primary references where appropriate."
        )
    if not recommendations:
        recommendations.append("All checked citations reconciled and verified cleanly across queried registries.")

    return {
        "mode": "audit_citations_and_hallucinations",
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "manuscript": doc.to_metadata(),
        "summary": {
            "citation_integrity_score": integrity_score,
            "citation_style_detected": in_text["style_detected"],
            "references_parsed": len(references),
            "references_verified_online": len(refs_to_check),
            "references_unverified_skipped": max(0, len(references) - len(refs_to_check)),
            "verdict_counts": dict(status_counts),
            "orphan_in_text_count": len(orphan_in_text),
            "uncited_references_count": len(uncited_references),
            "claim_grounding_advisories_count": len(claim_grounding_advisories),
            "uncited_assertions_count": len(uncited_assertions),
        },
        "orphan_in_text_citations": orphan_in_text,
        "uncited_references": uncited_references,
        "reference_verifications": verification_results,
        "claim_grounding_advisories": claim_grounding_advisories[:20],
        "uncited_assertions": uncited_assertions,
        "recommendations": recommendations,
    }


# ---------------------------------------------------------------------------
# Report Rendering (Markdown + Bio-Digital HTML) & Mandatory Bundle Saver
# ---------------------------------------------------------------------------


def render_markdown_report(report: Mapping[str, Any]) -> str:
    """Render any single-pillar or full Turnitin-like report to clean Markdown."""
    lines: list[str] = []
    mode = report.get("mode", "full_integrity_report")
    generated_at = report.get("generated_at", "")
    lines.append("# Academic Integrity & Turnitin-Style Audit Report")
    lines.append("")
    lines.append(f"- **Report Mode:** `{mode}`")
    lines.append(f"- **Generated At (UTC):** `{generated_at}`")
    lines.append(f"- **Engine Version:** `academic-integrity-checker v{ENGINE_VERSION}`")
    if report.get("bundle_dir"):
        lines.append(f"- **Bundle Folder:** `{report['bundle_dir']}`")
    lines.append("")

    # Executive Summary Table
    lines.append("## 1. Executive Summary")
    lines.append("")
    lines.append("| Audit Dimension | Score / Index | Status / Tier | Key Finding |")
    lines.append("| :--- | :--- | :--- | :--- |")

    pairwise = report.get("pairwise_comparison") or (report if mode == "compare_two_articles" else None)
    published = report.get("published_similarity") or (report if mode == "check_published_similarity" else None)
    ai_det = report.get("ai_detection") or (report if mode == "detect_ai_writing_signals" else None)
    cit_aud = report.get("citation_audit") or (report if mode == "audit_citations_and_hallucinations" else None)

    if pairwise:
        s = pairwise["summary"]
        lines.append(
            f"| **2-Article Similarity** | `{s['similarity_index_pct']}%` (Verbatim: `{s['verbatim_coverage_a_pct']}%`) "
            f"| `{s['severity']}` | {s['matched_span_count']} verbatim span(s), {s['flagged_paragraph_pairs']} flagged paragraph pair(s) |"
        )
    if published:
        s = published["summary"]
        lines.append(
            f"| **Published Journal Similarity** | `{s['estimated_published_similarity_pct']}%` (Verbatim: `{s['verbatim_word_coverage_pct']}%`) "
            f"| `{s['risk_tier']}` | {s['matched_sources_count']} matched source(s) ({s['verbatim_sources_count']} verbatim) |"
        )
    if ai_det:
        s = ai_det["summary"]
        lines.append(
            f"| **AI Writing Signal (Heuristic)** | `{s['ai_signal_score']} / 100` "
            f"| `{s['risk_tier']}` | {s['total_ai_ism_hits']} AI-ism hit(s), {s['tortured_phrase_hits']} tortured phrase(s) |"
        )
    if cit_aud:
        s = cit_aud["summary"]
        vc = s.get("verdict_counts", {})
        sc = f"`{s['citation_integrity_score']} / 100`" if s["citation_integrity_score"] is not None else "`N/A`"
        lines.append(
            f"| **Hallucination & Citation Audit** | {sc} "
            f"| `Verified: {vc.get('VERIFIED', 0)}/{s['references_verified_online']}` "
            f"| DOI mismatch: {vc.get('DOI_MISMATCH', 0)}, Suspected hallucination: {vc.get('SUSPECTED_HALLUCINATION', 0)}, Retracted: {vc.get('RETRACTED', 0)} |"
        )
    lines.append("")

    # Section: Pairwise Comparison
    if pairwise:
        s = pairwise["summary"]
        lines.append("## 2. Pairwise 2-Article Similarity Breakdown")
        lines.append("")
        lines.append(f"- **Article A:** `{pairwise['article_a']['filename']}` ({pairwise['article_a']['word_count']} words, SHA-256: `{pairwise['article_a']['sha256'][:12]}`)")
        lines.append(f"- **Article B:** `{pairwise['article_b']['filename']}` ({pairwise['article_b']['word_count']} words, SHA-256: `{pairwise['article_b']['sha256'][:12]}`)")
        lines.append(f"- **Semantic Engine:** `{pairwise['semantic_engine']}`")
        lines.append(
            f"- **Metrics:** Shingle Containment A→B `{s['shingle_containment_a_in_b_pct']}%` | "
            f"Containment B→A `{s['shingle_containment_b_in_a_pct']}%` | "
            f"Jaccard `{s['shingle_jaccard_pct']}%` | Winnowing `{s['winnowing_jaccard_pct']}%` | TF-IDF Cosine `{s['tfidf_document_cosine_pct']}%`"
        )
        lines.append("")
        if pairwise["matched_spans"]:
            lines.append("### Contiguous Matched Passages")
            lines.append("")
            lines.append("| # | Words | Line A | Line B | Matched Passage |")
            lines.append("| :--- | :--- | :--- | :--- | :--- |")
            for idx, sp in enumerate(pairwise["matched_spans"][:20], start=1):
                safe = sp["matched_text"].replace("|", "\\|").replace("\n", " ")
                lines.append(f"| {idx} | {sp['word_count']} | L{sp['line_a']} | L{sp['line_b']} | {safe[:220]} |")
            lines.append("")
        if pairwise["paragraph_matches"]:
            lines.append("### Flagged Paragraph Pairs (Mosaic / Paraphrase)")
            lines.append("")
            lines.append("| Para A | Para B | Match Type | TF-IDF | Semantic | Preview (A) |")
            lines.append("| :--- | :--- | :--- | :--- | :--- | :--- |")
            for pm in pairwise["paragraph_matches"][:15]:
                sem_str = f"{pm['semantic_cosine']:.2f}" if pm["semantic_cosine"] is not None else "—"
                prev = pm["snippet_a"].replace("|", "\\|")[:140]
                lines.append(
                    f"| P{pm['paragraph_a_index']} | P{pm['paragraph_b_index']} | `{pm['match_type']}` | {pm['tfidf_cosine']:.2f} | {sem_str} | {prev} |"
                )
            lines.append("")

    # Section: Published Similarity
    if published:
        lines.append("## 3. Published Scientific Journal Similarity")
        lines.append("")
        cb = published["coverage_boundary"]
        lines.append(f"> **Coverage Boundary:** {cb['limitation_notice']}")
        lines.append("")
        lines.append(
            f"- **API Status:** `{json.dumps(cb['api_status'])}` | **Probes:** {cb['probes_executed']} | "
            f"**Records Checked:** {cb['records_with_comparable_abstract']}/{cb['unique_published_records_retrieved']}"
        )
        lines.append(f"- **Semantic Engine:** `{published['semantic_engine']}`")
        lines.append("")
        if published["matched_sources"]:
            lines.append("| # | Source Title | Journal (Year) | Match Type | Score % | Verbatim % | URL / DOI |")
            lines.append("| :--- | :--- | :--- | :--- | :--- | :--- | :--- |")
            for idx, m in enumerate(published["matched_sources"][:15], start=1):
                t = m["title"].replace("|", "\\|")[:95]
                j = (m["journal"] or m["source_api"]).replace("|", "\\|")[:40]
                tag = " *(self-preprint?)*" if m.get("possible_self_preprint") else ""
                url = m["url"] or "—"
                lines.append(
                    f"| {idx} | {t}{tag} | {j} ({m['year'] or 'n.d.'}) | `{m['match_type']}` "
                    f"| {m['source_similarity_score_pct']}% | {m['verbatim_coverage_pct']}% | {url} |"
                )
            lines.append("")

    # Section: AI Detection
    if ai_det:
        st = ai_det["stylometry"]
        lines.append("## 4. AI Writing Signal Audit (Heuristic Stylometry)")
        lines.append("")
        lines.append(f"> **Disclaimer:** {ai_det['methodology_disclaimer']}")
        lines.append("")
        lines.append(
            f"- **Burstiness CV:** `{st['burstiness_cv']}` (Mean sentence: `{st['mean_sentence_words']}` ± `{st['std_sentence_words']}` words) | "
            f"**MATTR-50:** `{st['lexical_diversity_mattr50']}` | **4-gram Repetition:** `{st['repeated_4gram_rate_pct']}%`"
        )
        lines.append(f"- **AI-ism Categories:** `{json.dumps(ai_det['category_breakdown'])}`")
        lines.append("")
        if ai_det["tortured_phrases"]:
            lines.append("### Tortured Phrases Detected")
            lines.append("")
            for th in ai_det["tortured_phrases"]:
                lines.append(f"- **`{th['tortured_phrase']}`** → likely `{th['likely_standard_term']}`: {th['advice']}")
            lines.append("")
        if ai_det["flagged_sentences"]:
            lines.append("### Sample Flagged Sentences & Revision Advice")
            lines.append("")
            lines.append("| Para | Category | Matched Phrase | Sentence Excerpt | Revision Advice |")
            lines.append("| :--- | :--- | :--- | :--- | :--- |")
            for fs in ai_det["flagged_sentences"][:20]:
                ex = fs["sentence"].replace("|", "\\|")[:140]
                adv = fs["revision_advice"].replace("|", "\\|")[:120]
                lines.append(f"| P{fs['paragraph_index']} | `{fs['category']}` | `{fs['matched_phrase']}` | {ex} | {adv} |")
            lines.append("")

    # Section: Hallucination & Citation Audit
    if cit_aud:
        lines.append("## 5. Hallucination & Citation Integrity Audit")
        lines.append("")
        s = cit_aud["summary"]
        lines.append(
            f"- **Detected Style:** `{s['citation_style_detected']}` | **References Parsed:** `{s['references_parsed']}` | "
            f"**Online Verified:** `{s['references_verified_online']}` | **Orphan In-Text:** `{s['orphan_in_text_count']}` | "
            f"**Uncited References:** `{s['uncited_references_count']}`"
        )
        lines.append("")
        if cit_aud["reference_verifications"]:
            lines.append("| Ref # | Verdict | Manuscript Title | Year | Registry DOI / Notes |")
            lines.append("| :--- | :--- | :--- | :--- | :--- |")
            for rv in cit_aud["reference_verifications"]:
                mt = (rv["manuscript_title"] or "(no title parsed)").replace("|", "\\|")[:80]
                reg = rv.get("registry_match") or {}
                note = "; ".join(rv["notes"]) if rv["notes"] else (reg.get("url") or "Matched")
                note = note.replace("|", "\\|")[:120]
                lines.append(f"| [{rv['ref_number']}] | `{rv['verdict']}` | {mt} | {rv['manuscript_year'] or '—'} | {note} |")
            lines.append("")
        if cit_aud["claim_grounding_advisories"]:
            lines.append("### Claim-vs-Abstract Grounding Advisories")
            lines.append("")
            for cg in cit_aud["claim_grounding_advisories"][:10]:
                lines.append(
                    f"- **Ref [{cg['ref_number']}]** (`{cg['cited_title']}`): overlap `{cg['keyword_overlap_ratio']}` — \"{cg['citing_sentence'][:180]}\""
                )
            lines.append("")
        if cit_aud["uncited_assertions"]:
            lines.append("### Potentially Uncited Empirical / Literature Assertions")
            lines.append("")
            for ua in cit_aud["uncited_assertions"][:10]:
                lines.append(f"- **S{ua['sentence_index']}** (`{ua['trigger']}`): {ua['sentence'][:200]}")
            lines.append("")

    # Consolidated Recommendations
    recs: list[str] = []
    for block in (pairwise, published, ai_det, cit_aud):
        if block:
            recs.extend(block.get("recommendations") or block.get("ethical_revision_recommendations") or [])
    if recs:
        lines.append("## 6. Actionable Ethical Revision Checklist")
        lines.append("")
        for r in recs:
            lines.append(f"- [ ] {r}")
        lines.append("")

    return "\n".join(lines)


def render_html_report(report: Mapping[str, Any]) -> str:
    """Render a standalone, accessible Turnitin-style HTML report.

    Follows Bio-Digital Minimalism tokens (no pure #000000 or #ffffff, circadian
    light/dark support, >=4.5:1 contrast, multi-visual icon+border+text badges).
    """
    esc = html.escape
    mode = esc(str(report.get("mode", "full_integrity_report")))
    generated_at = esc(str(report.get("generated_at", "")))

    pairwise = report.get("pairwise_comparison") or (report if report.get("mode") == "compare_two_articles" else None)
    published = report.get("published_similarity") or (report if report.get("mode") == "check_published_similarity" else None)
    ai_det = report.get("ai_detection") or (report if report.get("mode") == "detect_ai_writing_signals" else None)
    cit_aud = report.get("citation_audit") or (report if report.get("mode") == "audit_citations_and_hallucinations" else None)

    cards_html: list[str] = []
    if pairwise:
        s = pairwise["summary"]
        cards_html.append(
            f"<div class='card'><div class='card-kicker'>2-Article Similarity</div>"
            f"<div class='card-value'>{s['similarity_index_pct']}%</div>"
            f"<div class='badge badge-warn'>&#9888; {esc(s['severity'])}</div>"
            f"<p class='card-sub'>Verbatim: {s['verbatim_coverage_a_pct']}% &middot; {s['matched_span_count']} spans</p></div>"
        )
    if published:
        s = published["summary"]
        cards_html.append(
            f"<div class='card'><div class='card-kicker'>Published Journal Similarity</div>"
            f"<div class='card-value'>{s['estimated_published_similarity_pct']}%</div>"
            f"<div class='badge badge-info'>&#128218; {esc(s['risk_tier'])}</div>"
            f"<p class='card-sub'>Verbatim: {s['verbatim_word_coverage_pct']}% &middot; {s['matched_sources_count']} sources</p></div>"
        )
    if ai_det:
        s = ai_det["summary"]
        badge_cls = "badge-danger" if s["risk_tier"] in ("HIGH", "ELEVATED") else "badge-ok"
        cards_html.append(
            f"<div class='card'><div class='card-kicker'>AI Signal (Heuristic)</div>"
            f"<div class='card-value'>{s['ai_signal_score']} / 100</div>"
            f"<div class='badge {badge_cls}'>&#9881; {esc(s['risk_tier'])}</div>"
            f"<p class='card-sub'>{s['total_ai_ism_hits']} AI-ism hits &middot; {s['tortured_phrase_hits']} tortured</p></div>"
        )
    if cit_aud:
        s = cit_aud["summary"]
        vc = s.get("verdict_counts", {})
        sc = f"{s['citation_integrity_score']} / 100" if s["citation_integrity_score"] is not None else "N/A"
        bad = vc.get("DOI_MISMATCH", 0) + vc.get("SUSPECTED_HALLUCINATION", 0) + vc.get("RETRACTED", 0)
        badge_cls = "badge-danger" if bad > 0 else "badge-ok"
        cards_html.append(
            f"<div class='card'><div class='card-kicker'>Citation Integrity</div>"
            f"<div class='card-value'>{esc(sc)}</div>"
            f"<div class='badge {badge_cls}'>&#10004; Verified {vc.get('VERIFIED', 0)}/{s['references_verified_online']}</div>"
            f"<p class='card-sub'>Flagged critical: {bad} &middot; Orphans: {s['orphan_in_text_count']}</p></div>"
        )

    sections_html: list[str] = []

    if pairwise and pairwise.get("matched_spans"):
        rows = "".join(
            f"<tr><td>{i}</td><td>{sp['word_count']}w</td><td>L{sp['line_a']} / L{sp['line_b']}</td>"
            f"<td><mark class='hl-match'>{esc(sp['matched_text'][:260])}</mark></td></tr>"
            for i, sp in enumerate(pairwise["matched_spans"][:20], start=1)
        )
        sections_html.append(
            "<section class='panel'><h2>Pairwise Matched Passages (Article A vs B)</h2>"
            "<table><thead><tr><th>#</th><th>Length</th><th>Lines</th><th>Matched Passage</th></tr></thead>"
            f"<tbody>{rows}</tbody></table></section>"
        )

    if published and published.get("matched_sources"):
        rows = "".join(
            f"<tr><td>{i}</td><td>{esc(m['title'][:110])}</td><td>{esc(m['journal'] or m['source_api'])} ({esc(str(m['year'] or 'n.d.'))})</td>"
            f"<td><span class='badge badge-info'>{esc(m['match_type'])}</span></td>"
            f"<td>{m['source_similarity_score_pct']}%</td>"
            f"<td><a href='{esc(m['url'])}' target='_blank' rel='noopener noreferrer'>Link</a></td></tr>"
            for i, m in enumerate(published["matched_sources"][:15], start=1)
        )
        sections_html.append(
            "<section class='panel'><h2>Published Journal Matches</h2>"
            f"<p class='note'>{esc(published['coverage_boundary']['limitation_notice'])}</p>"
            "<table><thead><tr><th>#</th><th>Title</th><th>Venue</th><th>Type</th><th>Score</th><th>Source</th></tr></thead>"
            f"<tbody>{rows}</tbody></table></section>"
        )

    if ai_det and ai_det.get("flagged_sentences"):
        rows = "".join(
            f"<tr><td>P{fs['paragraph_index']}</td><td><span class='badge badge-warn'>{esc(fs['category'])}</span></td>"
            f"<td><mark class='hl-ai'>{esc(fs['matched_phrase'])}</mark></td>"
            f"<td>{esc(fs['sentence'][:200])}</td><td>{esc(fs['revision_advice'][:160])}</td></tr>"
            for fs in ai_det["flagged_sentences"][:20]
        )
        sections_html.append(
            "<section class='panel'><h2>AI-Writing Signal Audit (Heuristic)</h2>"
            f"<p class='note'>{esc(ai_det['methodology_disclaimer'])}</p>"
            "<table><thead><tr><th>Para</th><th>Category</th><th>Signal</th><th>Sentence</th><th>Revision Advice</th></tr></thead>"
            f"<tbody>{rows}</tbody></table></section>"
        )

    if cit_aud and cit_aud.get("reference_verifications"):
        rows = "".join(
            f"<tr><td>[{rv['ref_number']}]</td>"
            f"<td><span class='badge {'badge-ok' if rv['verdict'] == 'VERIFIED' else 'badge-danger' if rv['verdict'] in ('DOI_MISMATCH', 'SUSPECTED_HALLUCINATION', 'RETRACTED') else 'badge-warn'}'>{esc(rv['verdict'])}</span></td>"
            f"<td>{esc((rv['manuscript_title'] or '—')[:100])}</td><td>{esc(str(rv['manuscript_year'] or '—'))}</td>"
            f"<td>{esc('; '.join(rv['notes']) if rv['notes'] else ((rv.get('registry_match') or {}).get('url') or 'Matched'))}</td></tr>"
            for rv in cit_aud["reference_verifications"]
        )
        sections_html.append(
            "<section class='panel'><h2>Citation &amp; Hallucination Verification</h2>"
            "<table><thead><tr><th>Ref</th><th>Verdict</th><th>Title</th><th>Year</th><th>Evidence / Notes</th></tr></thead>"
            f"<tbody>{rows}</tbody></table></section>"
        )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>Academic Integrity Report — {mode}</title>
<style>
  :root {{
    --bg-canvas: hsl(210, 22%, 97%);
    --bg-surface: hsl(210, 20%, 94%);
    --bg-card: hsl(210, 25%, 98%);
    --text-primary: hsl(215, 28%, 16%);
    --text-muted: hsl(215, 16%, 40%);
    --border-subtle: hsl(214, 18%, 84%);
    --accent-teal: hsl(174, 58%, 32%);
    --ok-bg: hsl(152, 46%, 90%);
    --ok-fg: hsl(154, 62%, 22%);
    --warn-bg: hsl(42, 78%, 90%);
    --warn-fg: hsl(34, 76%, 24%);
    --danger-bg: hsl(4, 72%, 92%);
    --danger-fg: hsl(4, 68%, 28%);
    --info-bg: hsl(208, 68%, 91%);
    --info-fg: hsl(212, 66%, 26%);
    --hl-match: hsl(34, 88%, 86%);
    --hl-ai: hsl(268, 62%, 90%);
  }}
  @media (prefers-color-scheme: dark) {{
    :root {{
      --bg-canvas: hsl(220, 22%, 11%);
      --bg-surface: hsl(220, 20%, 15%);
      --bg-card: hsl(220, 18%, 18%);
      --text-primary: hsl(210, 22%, 91%);
      --text-muted: hsl(214, 14%, 68%);
      --border-subtle: hsl(220, 14%, 28%);
      --accent-teal: hsl(174, 54%, 62%);
      --ok-bg: hsl(154, 34%, 20%);
      --ok-fg: hsl(152, 62%, 78%);
      --warn-bg: hsl(38, 42%, 22%);
      --warn-fg: hsl(42, 82%, 80%);
      --danger-bg: hsl(4, 42%, 22%);
      --danger-fg: hsl(4, 82%, 82%);
      --info-bg: hsl(212, 42%, 22%);
      --info-fg: hsl(208, 82%, 82%);
      --hl-match: hsl(36, 48%, 26%);
      --hl-ai: hsl(270, 38%, 28%);
    }}
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0; padding: 2rem 1.25rem;
    font-family: system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif;
    line-height: 1.55; background: var(--bg-canvas); color: var(--text-primary);
  }}
  main {{ max-width: 1120px; margin: 0 auto; }}
  header {{ margin-bottom: 1.75rem; border-bottom: 1px solid var(--border-subtle); padding-bottom: 1rem; }}
  h1 {{ margin: 0 0 0.35rem 0; font-size: 1.65rem; }}
  .meta {{ color: var(--text-muted); font-size: 0.9rem; }}
  .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 1rem; margin-bottom: 1.5rem; }}
  .card {{
    background: var(--bg-card); border: 1px solid var(--border-subtle);
    border-radius: 12px; padding: 1.1rem 1.2rem;
  }}
  .card-kicker {{ font-size: 0.82rem; text-transform: uppercase; letter-spacing: 0.04em; color: var(--text-muted); }}
  .card-value {{ font-size: 1.75rem; font-weight: 700; margin: 0.35rem 0; color: var(--accent-teal); }}
  .card-sub {{ margin: 0.5rem 0 0 0; font-size: 0.85rem; color: var(--text-muted); }}
  .panel {{
    background: var(--bg-card); border: 1px solid var(--border-subtle);
    border-radius: 12px; padding: 1.25rem; margin-bottom: 1.25rem; overflow-x: auto;
  }}
  h2 {{ margin-top: 0; font-size: 1.2rem; }}
  .note {{ font-size: 0.88rem; color: var(--text-muted); background: var(--bg-surface); padding: 0.65rem 0.85rem; border-radius: 8px; border-left: 3px solid var(--accent-teal); }}
  table {{ width: 100%; border-collapse: collapse; font-size: 0.88rem; }}
  th, td {{ text-align: left; padding: 0.6rem 0.7rem; border-bottom: 1px solid var(--border-subtle); vertical-align: top; }}
  th {{ background: var(--bg-surface); font-weight: 600; }}
  .badge {{ display: inline-block; padding: 0.18rem 0.55rem; border-radius: 999px; font-size: 0.76rem; font-weight: 600; border: 1px solid currentColor; }}
  .badge-ok {{ background: var(--ok-bg); color: var(--ok-fg); }}
  .badge-warn {{ background: var(--warn-bg); color: var(--warn-fg); }}
  .badge-danger {{ background: var(--danger-bg); color: var(--danger-fg); }}
  .badge-info {{ background: var(--info-bg); color: var(--info-fg); }}
  mark.hl-match {{ background: var(--hl-match); color: var(--text-primary); padding: 0.1rem 0.25rem; border-radius: 4px; }}
  mark.hl-ai {{ background: var(--hl-ai); color: var(--text-primary); padding: 0.1rem 0.25rem; border-radius: 4px; }}
  a {{ color: var(--accent-teal); }}
</style>
</head>
<body>
<main>
  <header>
    <h1>Academic Integrity &amp; Turnitin-Style Audit Report</h1>
    <div class="meta">Mode: <code>{mode}</code> &middot; Generated (UTC): <code>{generated_at}</code> &middot; Engine v{ENGINE_VERSION}</div>
  </header>
  <section class="grid">{''.join(cards_html)}</section>
  {''.join(sections_html)}
</main>
</body>
</html>
"""


def _sanitize_slug(name: str) -> str:
    stem = Path(name).stem
    slug = re.sub(r"[^A-Za-z0-9_-]+", "_", stem).strip("_")
    return (slug[:48] or "manuscript").lower()


def save_report_bundle(
    report: dict[str, Any],
    *,
    original_files: Sequence[tuple[str, str | Path | None, str | None]] = (),
    output_dir: str | Path | None = None,
    bundle_prefix: str = "integrity_report",
) -> dict[str, str]:
    """Create a dedicated folder containing copies of original file(s) + full reports.

    `original_files` is a sequence of `(label, source_path_or_none, fallback_raw_text)`.
    Creates:
      - `<bundle_dir>/originals/<original_filename>` (exact copy or raw text snapshot)
      - `<bundle_dir>/integrity_report.md`
      - `<bundle_dir>/integrity_report.json`
      - `<bundle_dir>/integrity_report.html`
    """
    ts = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d_%H%M%S")

    primary_slug = "manuscript"
    default_parent = Path.cwd()
    for _, src_path, _ in original_files:
        if src_path:
            p = Path(src_path).expanduser().resolve()
            primary_slug = _sanitize_slug(p.name)
            default_parent = p.parent
            break

    if output_dir:
        base = Path(output_dir).expanduser().resolve()
        # Always create a dedicated report subfolder inside output_dir if it already exists or isn't timestamped
        bundle_dir = base / f"{bundle_prefix}_{primary_slug}_{ts}" if base.exists() else base
    else:
        bundle_dir = default_parent / f"{bundle_prefix}_{primary_slug}_{ts}"

    originals_dir = bundle_dir / "originals"
    originals_dir.mkdir(parents=True, exist_ok=True)

    copied_originals: list[str] = []
    for idx, (label, src_path, fallback_text) in enumerate(original_files, start=1):
        prefix = f"{_sanitize_slug(label)}_" if len(original_files) > 1 else ""
        if src_path and Path(src_path).expanduser().is_file():
            src = Path(src_path).expanduser().resolve()
            dest = originals_dir / f"{prefix}{src.name}"
            shutil.copy2(src, dest)
            copied_originals.append(str(dest))
        elif fallback_text is not None:
            dest = originals_dir / f"{prefix}article_{idx}.md"
            dest.write_text(fallback_text, encoding="utf-8")
            copied_originals.append(str(dest))

    report_with_bundle = dict(report)
    report_with_bundle["bundle_dir"] = str(bundle_dir)
    report_with_bundle["bundled_originals"] = copied_originals

    md_path = bundle_dir / "integrity_report.md"
    json_path = bundle_dir / "integrity_report.json"
    html_path = bundle_dir / "integrity_report.html"

    md_path.write_text(render_markdown_report(report_with_bundle), encoding="utf-8")
    json_path.write_text(json.dumps(report_with_bundle, indent=2, ensure_ascii=False), encoding="utf-8")
    html_path.write_text(render_html_report(report_with_bundle), encoding="utf-8")

    return {
        "bundle_dir": str(bundle_dir),
        "originals_dir": str(originals_dir),
        "copied_originals": copied_originals,  # type: ignore[dict-item]
        "markdown_report": str(md_path),
        "json_report": str(json_path),
        "html_report": str(html_path),
    }


# ---------------------------------------------------------------------------
# Full End-to-End Orchestrator
# ---------------------------------------------------------------------------


def run_integrity_report(
    *,
    file_path: str | Path | None = None,
    text: str | None = None,
    compare_file_path: str | Path | None = None,
    compare_text: str | None = None,
    output_dir: str | Path | None = None,
    create_bundle: bool = True,
    check_published: bool = True,
    verify_citations_online: bool = True,
    max_probes: int = 5,
    max_refs_to_verify: int = 30,
    exclude_quotes: bool = True,
    exclude_bibliography: bool = True,
    min_match_words: int = 7,
    exclude_dois: Sequence[str] = (),
    use_litellm_embeddings: bool = True,
    use_litellm_judge: bool = False,
    gateway: ScholarlyGateway | None = None,
    litellm_client: LiteLLMClient | None = None,
) -> dict[str, Any]:
    """Run full Turnitin-style integrity audit and save a self-contained report bundle."""
    doc = load_document(file_path=file_path, text=text, label="Primary Manuscript")
    gw = gateway or ScholarlyGateway()
    llm = litellm_client or LiteLLMClient()

    report: dict[str, Any] = {
        "mode": "full_integrity_report",
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "engine_version": ENGINE_VERSION,
        "manuscript": doc.to_metadata(),
    }

    originals_spec: list[tuple[str, str | Path | None, str | None]] = [
        ("primary", doc.source_path, doc.raw_text)
    ]

    if compare_file_path or (compare_text and compare_text.strip()):
        doc_b = load_document(file_path=compare_file_path, text=compare_text, label="Comparison Article")
        originals_spec.append(("comparison", doc_b.source_path, doc_b.raw_text))
        report["pairwise_comparison"] = compare_two_articles(
            file_a=doc.source_path,
            text_a=None if doc.source_path else doc.raw_text,
            file_b=doc_b.source_path,
            text_b=None if doc_b.source_path else doc_b.raw_text,
            exclude_quotes=exclude_quotes,
            exclude_bibliography=exclude_bibliography,
            min_match_words=min_match_words,
            use_litellm_embeddings=use_litellm_embeddings,
            litellm_client=llm,
        )

    if check_published:
        report["published_similarity"] = check_published_similarity(
            file_path=doc.source_path,
            text=None if doc.source_path else doc.raw_text,
            max_probes=max_probes,
            exclude_quotes=exclude_quotes,
            exclude_bibliography=exclude_bibliography,
            min_match_words=min_match_words,
            exclude_dois=exclude_dois,
            use_litellm_embeddings=use_litellm_embeddings,
            gateway=gw,
            litellm_client=llm,
        )

    report["ai_detection"] = detect_ai_writing_signals(
        file_path=doc.source_path,
        text=None if doc.source_path else doc.raw_text,
        exclude_bibliography=exclude_bibliography,
        use_litellm_judge=use_litellm_judge,
        litellm_client=llm,
    )

    report["citation_audit"] = audit_citations_and_hallucinations(
        file_path=doc.source_path,
        text=None if doc.source_path else doc.raw_text,
        verify_online=verify_citations_online,
        max_refs_to_verify=max_refs_to_verify,
        gateway=gw,
    )

    if create_bundle:
        bundle_info = save_report_bundle(
            report,
            original_files=originals_spec,
            output_dir=output_dir,
        )
        report["bundle"] = bundle_info
        report["bundle_dir"] = bundle_info["bundle_dir"]

    return report


# ---------------------------------------------------------------------------
# CLI Entrypoint
# ---------------------------------------------------------------------------


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="academic_integrity_checker.py",
        description="Turnitin-style Academic Integrity Checker (Similarity, AI-Signal, Hallucination & Citation Audit)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # compare (2 articles)
    p_cmp = sub.add_parser("compare", help="Compare 2 articles for verbatim, mosaic, and semantic similarity")
    p_cmp.add_argument("--file-a", required=True, help="Path to Article A (.md/.txt/.docx/.pdf)")
    p_cmp.add_argument("--file-b", required=True, help="Path to Article B (.md/.txt/.docx/.pdf)")
    p_cmp.add_argument("--output-dir", default=None, help="Parent directory for report bundle folder")
    p_cmp.add_argument("--min-match-words", type=int, default=7)
    p_cmp.add_argument("--include-quotes", action="store_true")
    p_cmp.add_argument("--include-bibliography", action="store_true")
    p_cmp.add_argument("--no-litellm", action="store_true")
    p_cmp.add_argument("--no-bundle", action="store_true")
    p_cmp.add_argument("--format", choices=("markdown", "json"), default="markdown")

    # published (1 article vs published journals)
    p_pub = sub.add_parser("published", help="Compare 1 article against published scientific journals")
    p_pub.add_argument("--file", required=True, help="Path to manuscript (.md/.txt/.docx/.pdf)")
    p_pub.add_argument("--output-dir", default=None)
    p_pub.add_argument("--max-probes", type=int, default=6)
    p_pub.add_argument("--min-match-words", type=int, default=6)
    p_pub.add_argument("--exclude-doi", action="append", default=[])
    p_pub.add_argument("--no-litellm", action="store_true")
    p_pub.add_argument("--no-bundle", action="store_true")
    p_pub.add_argument("--format", choices=("markdown", "json"), default="markdown")

    # ai-detect
    p_ai = sub.add_parser("ai-detect", help="Run heuristic AI writing signal & tortured-phrase audit")
    p_ai.add_argument("--file", required=True)
    p_ai.add_argument("--output-dir", default=None)
    p_ai.add_argument("--use-litellm-judge", action="store_true")
    p_ai.add_argument("--no-bundle", action="store_true")
    p_ai.add_argument("--format", choices=("markdown", "json"), default="markdown")

    # citations
    p_cit = sub.add_parser("citations", help="Audit citations, DOIs, retractions, and hallucinations")
    p_cit.add_argument("--file", required=True)
    p_cit.add_argument("--output-dir", default=None)
    p_cit.add_argument("--offline", action="store_true", help="Skip online registry verification")
    p_cit.add_argument("--max-refs", type=int, default=30)
    p_cit.add_argument("--no-bundle", action="store_true")
    p_cit.add_argument("--format", choices=("markdown", "json"), default="markdown")

    # report (full suite)
    p_rep = sub.add_parser("report", help="Run full Turnitin-style integrity report and create report bundle folder")
    p_rep.add_argument("--file", required=True, help="Primary manuscript path")
    p_rep.add_argument("--compare-file", default=None, help="Optional 2nd article for pairwise comparison")
    p_rep.add_argument("--output-dir", default=None, help="Parent directory for new report bundle folder")
    p_rep.add_argument("--max-probes", type=int, default=5)
    p_rep.add_argument("--max-refs", type=int, default=30)
    p_rep.add_argument("--exclude-doi", action="append", default=[])
    p_rep.add_argument("--skip-published", action="store_true")
    p_rep.add_argument("--offline-citations", action="store_true")
    p_rep.add_argument("--no-litellm", action="store_true")
    p_rep.add_argument("--use-litellm-judge", action="store_true")
    p_rep.add_argument("--no-bundle", action="store_true")
    p_rep.add_argument("--format", choices=("markdown", "json"), default="markdown")

    # litellm-status
    sub.add_parser("litellm-status", help="Check OpenAI-compatible LiteLLM gateway connectivity & models")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_arg_parser()
    args = parser.parse_args(argv)

    if args.command == "litellm-status":
        print(json.dumps(LiteLLMClient().check_status(), indent=2))
        return 0

    try:
        if args.command == "compare":
            res = compare_two_articles(
                file_a=args.file_a,
                file_b=args.file_b,
                exclude_quotes=not args.include_quotes,
                exclude_bibliography=not args.include_bibliography,
                min_match_words=args.min_match_words,
                use_litellm_embeddings=not args.no_litellm,
            )
            if not args.no_bundle:
                res["bundle"] = save_report_bundle(
                    res,
                    original_files=[("article_a", args.file_a, None), ("article_b", args.file_b, None)],
                    output_dir=args.output_dir,
                    bundle_prefix="compare_report",
                )
                res["bundle_dir"] = res["bundle"]["bundle_dir"]
        elif args.command == "published":
            res = check_published_similarity(
                file_path=args.file,
                max_probes=args.max_probes,
                min_match_words=args.min_match_words,
                exclude_dois=args.exclude_doi,
                use_litellm_embeddings=not args.no_litellm,
            )
            if not args.no_bundle:
                res["bundle"] = save_report_bundle(
                    res,
                    original_files=[("primary", args.file, None)],
                    output_dir=args.output_dir,
                    bundle_prefix="published_similarity",
                )
                res["bundle_dir"] = res["bundle"]["bundle_dir"]
        elif args.command == "ai-detect":
            res = detect_ai_writing_signals(
                file_path=args.file,
                use_litellm_judge=args.use_litellm_judge,
            )
            if not args.no_bundle:
                res["bundle"] = save_report_bundle(
                    res,
                    original_files=[("primary", args.file, None)],
                    output_dir=args.output_dir,
                    bundle_prefix="ai_signal_report",
                )
                res["bundle_dir"] = res["bundle"]["bundle_dir"]
        elif args.command == "citations":
            res = audit_citations_and_hallucinations(
                file_path=args.file,
                verify_online=not args.offline,
                max_refs_to_verify=args.max_refs,
            )
            if not args.no_bundle:
                res["bundle"] = save_report_bundle(
                    res,
                    original_files=[("primary", args.file, None)],
                    output_dir=args.output_dir,
                    bundle_prefix="citation_audit",
                )
                res["bundle_dir"] = res["bundle"]["bundle_dir"]
        elif args.command == "report":
            res = run_integrity_report(
                file_path=args.file,
                compare_file_path=args.compare_file,
                output_dir=args.output_dir,
                create_bundle=not args.no_bundle,
                check_published=not args.skip_published,
                verify_citations_online=not args.offline_citations,
                max_probes=args.max_probes,
                max_refs_to_verify=args.max_refs,
                exclude_dois=args.exclude_doi,
                use_litellm_embeddings=not args.no_litellm,
                use_litellm_judge=args.use_litellm_judge,
            )
        else:
            parser.error(f"Unknown command: {args.command}")
            return 2
    except IntegrityCheckerError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    try:
        if getattr(args, "format", "markdown") == "json":
            print(json.dumps(res, indent=2, ensure_ascii=False))
        else:
            print(render_markdown_report(res))
    except BrokenPipeError:
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
