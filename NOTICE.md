# NOTICE

## Personal Project Statement

This project (academic-research-skills) is a personal project by Cheng-I Wu (Imbad0202).

**Development context:**
- Developed in personal time using personal equipment
- Uses personal AI subscriptions (Claude / Codex / Gemini etc., self-paid)
- Does not contain confidential information from any employer
- Domain knowledge applied is publicly available or personally researched

**Relationship to employment:**
- The author is currently employed in higher education quality assurance.
- This project explores technical / methodological topics in that field.
- It is not developed under employer direction or using employer resources.
- Views and code are the author's own, not the employer's.

## Governance

How decisions are made, what cross-model review does and does not provide, and the
end-of-life posture are stated in [GOVERNANCE.md](GOVERNANCE.md).

## Fork & Extensions Notice

This repository (`vnot-programming/academic-research-skills-agents`) is a modified fork of [Imbad0202/academic-research-skills](https://github.com/Imbad0202/academic-research-skills) (CC BY-NC 4.0), maintained by `vnot-programming` (`vnot01`).

**Planned & ongoing modifications:**
- Standardized skill naming (`academic-deep-research`, `academic-sr-screener`, `academic-paper`, `academic-paper-reviewer`, `academic-pipeline`, `academic-journal-finder`, `academic-integrity-checker`)
- Scopus Search API client (`scripts/scopus_client.py`), Scopus Target Journal Finder skill (`academic-journal-finder`) + Stdio MCP server (`scripts/scopus_journal_finder_mcp.py`)
- Academic Integrity Checker skill (`academic-integrity-checker`, Turnitin-style 2-article & published-journal similarity, heuristic AI-writing signal audit, hallucination & citation check, report bundling) + Stdio MCP server (`scripts/academic_integrity_checker_mcp.py`) with optional OpenAI-compatible LiteLLM embeddings
- Extended academic database integrations (Scopus, Web of Science, ERIC, IEEE Xplore, PubMed, and related sources)

**Support / Donations:** https://saweria.co/vnot01

## License

See LICENSE file for terms.
