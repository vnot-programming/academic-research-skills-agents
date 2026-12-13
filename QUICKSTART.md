# Quick Start

Get from zero to your first AI-assisted research in 3 steps.

## Step 1: Install

```bash
# Install Claude Code
curl -fsSL https://claude.ai/install.sh | bash

# Clone this repo somewhere stable
git clone https://github.com/vnot-programming/academic-research-skills-agents.git ~/academic-research-skills

# Install each of the seven skills into your project's .claude/skills/
cd /path/to/your/project
mkdir -p .claude/skills
ln -s ~/academic-research-skills/academic-deep-research .claude/skills/academic-deep-research
ln -s ~/academic-research-skills/academic-paper .claude/skills/academic-paper
ln -s ~/academic-research-skills/academic-paper-reviewer .claude/skills/academic-paper-reviewer
ln -s ~/academic-research-skills/academic-pipeline .claude/skills/academic-pipeline
ln -s ~/academic-research-skills/academic-sr-screener .claude/skills/academic-sr-screener
ln -s ~/academic-research-skills/academic-journal-finder .claude/skills/academic-journal-finder
ln -s ~/academic-research-skills/academic-integrity-checker .claude/skills/academic-integrity-checker

# academic-sr-screener's reviewer subagent (for dual-review screening runs)
mkdir -p .claude/agents
cp ~/academic-research-skills/academic-sr-screener/agents/screening_reviewer_agent.md .claude/agents/
```

Each skill must sit at `.claude/skills/<skill-name>/SKILL.md` for Claude Code to discover it. See [docs/SETUP.md](docs/SETUP.md) for the copy-based alternative, global `~/.claude/skills/` install, and the other installation methods (Claude Code plugin, Cowork via zip upload, claude.ai). Note that Cowork and claude.ai do not read `~/.claude/skills/` — they install skills through their own settings upload, not this path.

## Step 2: Launch

```bash
claude
```

## Step 3: Start researching

Tell Claude what you want to do. It will automatically pick the right skill and mode.

### Example: Guided research (Socratic mode)

```
You: "I have a vague idea about AI's impact on higher education quality assurance,
      but I'm not sure how to frame the research question. Can you guide me?"
```

Claude will enter Socratic mode — asking questions to help you clarify your thinking, not giving you answers directly. After 5-15 rounds of dialogue, you'll have a focused research question and methodology direction.

### Example: Write a paper

```
You: "Help me write a paper about the impact of declining birth rates
      on private universities in Taiwan"
```

### Example: Review an existing paper

```
You: "Review this paper" (then paste or attach the paper)
```

### Example: Full pipeline (research → write → review → revise → publish)

```
You: "I want to produce a complete research paper about how agentic AI
      is reshaping student learning outcome measurement"
```

This triggers the full 10-stage pipeline, which stops at every stage for your confirmation. API cost is an estimated US$3–7 per run at 2026-09 list prices, before cache discounts ([docs/PERFORMANCE.md](docs/PERFORMANCE.md)). Expect the collaborative work to span hours to days, depending on how closely you review each stage.

## Which mode should I use?

| I want to... | Use this |
|-------------|----------|
| Explore a vague idea | `academic-deep-research` socratic mode — just describe your interest |
| Get a quick literature summary | `academic-deep-research` quick mode |
| Do a systematic review (PRISMA) | `academic-deep-research` systematic-review mode |
| Write a paper from scratch | `academic-paper` full mode |
| Plan a paper chapter by chapter | `academic-paper` plan mode |
| Get my paper reviewed | `academic-paper-reviewer` full mode |
| Find Scopus target journals (Q1–Q4, APC, turnaround) | `academic-journal-finder` match mode |
| Run Turnitin-style similarity, AI-signal, & citation hallucination check | `academic-integrity-checker` full-report / compare / published mode |
| Go from question to finished paper, confirming each stage | `academic-pipeline` — say "I want a complete research paper" |

## What's next?

- [Full README](README.md) — all features, modes, installation options, and changelog
- [中文版](README.zh-TW.md) — Traditional Chinese version
- [Pipeline showcase](examples/showcase/) — real artifacts from a complete pipeline run
