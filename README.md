# Claude Code cost audit

Estimate how much repeated context contributes to Claude Code costs. Agent requests can include system instructions, tool schemas, `CLAUDE.md`, skills, prior messages and tool output. Prompt caching can discount the repeated portion, but the context still counts toward the input size.

This project makes that spend visible and actionable, with no external
services and no API keys:

1. **Attribute** — simulate a session turn-by-turn and break every input and
   output token into named categories (static overhead, memory files, MCP
   schemas, tool results, prior assistant text / tool_use / thinking, user
   prompts), priced with cache-write and cache-read economics.
2. **Recommend** — a rule engine proposes the classic fixes (switch the
   default model tier, compact sooner, lower thinking effort, disable
   zero-call MCP servers, cap output, disable auto memory, drop git
   instructions). Every recommendation is **measured**: the engine re-simulates
   the session with the change applied and reports the observed delta, then
   merges the accepted patches into a `managed-settings.json` for team rollout.
3. **Audit** — a static analyzer reads the config files a real agent loads
   (`claude.json` / `.mcp.json` / `CLAUDE.md` / `settings.json`) and prints
   ranked findings with estimated tokens-per-turn impact — the "15-minute
   audit", automated.

Inspired by the cost-intelligence approach of [Comet Opik](https://github.com/comet-ml/opik)
and its [Claude Code plugin](https://github.com/comet-ml/opik-claude-code-plugin);
cache economics follow the published
[prompt-caching pricing model](https://docs.claude.com/en/docs/build-with-claude/prompt-caching).

## Quick start

```bash
python main.py demo                 # full walkthrough: attribute -> recommend -> audit
python main.py simulate --model opus --turns 60 --thinking high --sankey
python main.py audit --claude-json ~/.claude.json --claude-md ./CLAUDE.md
python main.py export-settings --out out/managed-settings.json
```

No third-party dependencies (Python 3.9+, standard library only).

## Architecture

![Claude Code cost audit · Architecture and data flow](docs/architecture.svg)

## Code map

| Path | Responsibility |
| --- | --- |
| [`costaudit/pricing.py`](costaudit/pricing.py) | Editable price table (per-MTok rates, cache write ~1.25x, cache read ~0.10x) and the ~4-chars/token estimator. |
| [`costaudit/session.py`](costaudit/session.py) | The session model: `SessionConfig`, `MCPServer`, and `simulate()`, which replays the static stack and growing history each turn, applies cache write/read accounting, thinking-effort output, output caps, and auto-compaction. Emits one `TurnLedger` per API request. |
| [`costaudit/attribution.py`](costaudit/attribution.py) | Folds ledgers into an `Attribution`: tokens and dollars per input/output category, share helpers, the user-prompt-share callout, and the prior-assistant text/tool_use/thinking split. |
| [`costaudit/recommendations.py`](costaudit/recommendations.py) | Seven rules, each returning a settings patch plus a transformed config; `evaluate()` re-simulates each candidate and ranks by measured savings; `write_managed_settings()` merges patches into a policy file. |
| [`costaudit/audit.py`](costaudit/audit.py) | Static config audit: MCP schema tokens/turn per server, `CLAUDE.md` line/token budget check, default-model / thinking / auto-memory findings, severity-ranked. |
| [`costaudit/report.py`](costaudit/report.py) | Plain-text tables, key callouts (including the zero-call MCP "waste" flag), and a paste-ready Mermaid sankey generator. |
| [`main.py`](main.py) | CLI with `demo`, `simulate`, `audit`, `export-settings`. |
| [`examples/make_fixtures.py`](examples/make_fixtures.py) | Generates a deliberately bloated example setup (10 servers / 50 tools, oversized `CLAUDE.md`, expensive defaults) into `examples/generated/` for the audit demo. |

## How the accounting works

Every turn is one stateless API request. The static stack (system prompt,
built-in tool schemas, git instructions, memory files, MCP schemas) is
cache-written once, then cache-read on every later turn. Each turn's user
prompt and tool results enter fresh, join the history, and replay at the
cache-read rate on all subsequent turns — as do the assistant's text, tool_use
blocks, and a small thinking residue. When context crosses the compaction
threshold, history collapses into a short summary. Because replay volume grows
linearly with session length, *stale tool results and prior assistant output —
not your prompts — dominate long-session input spend*, which is exactly what
the attribution table shows.

All numbers (rates, schema sizes, replay residue, compaction ratio) are
plain dataclass fields and constants — change them to match your own stack.
