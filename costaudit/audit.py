"""Static audit of real agent configuration files — a 15-minute audit, automated.

Points at any of the files a coding agent actually reads:

* ``claude.json`` (global, usually ``~/.claude.json``) — registered MCP servers
* ``.mcp.json`` (per project) — project-scoped MCP servers
* ``CLAUDE.md`` — project memory injected into every session
* ``settings.json`` — default model, thinking effort, auto memory

and returns ranked findings with an estimated tokens-per-turn impact.
"""

import json
import os
from dataclasses import dataclass
from typing import Dict, List, Optional

from .pricing import estimate_tokens

DEFAULT_TOOLS_PER_SERVER = 5
SCHEMA_TOKENS_PER_TOOL = 320
CLAUDE_MD_LINE_BUDGET = 200


@dataclass
class Finding:
    severity: str            # high | medium | info
    title: str
    detail: str
    est_tokens_per_turn: int


def _load_json(path: Optional[str]) -> Dict:
    if path and os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    return {}


def _collect_servers(claude_json: Optional[str], mcp_json: Optional[str]) -> Dict[str, Dict]:
    servers: Dict[str, Dict] = {}
    for path, scope in ((claude_json, "global"), (mcp_json, "project")):
        for name, spec in (_load_json(path).get("mcpServers") or {}).items():
            tools = spec.get("tools")
            n_tools = len(tools) if isinstance(tools, list) else DEFAULT_TOOLS_PER_SERVER
            servers[name] = {"scope": scope, "tools": n_tools,
                             "est_tokens": n_tools * SCHEMA_TOKENS_PER_TOOL}
    return servers


def audit_paths(claude_json: Optional[str] = None,
                mcp_json: Optional[str] = None,
                claude_md: Optional[str] = None,
                settings_json: Optional[str] = None) -> List[Finding]:
    findings: List[Finding] = []

    # --- MCP servers -------------------------------------------------------
    servers = _collect_servers(claude_json, mcp_json)
    if servers:
        total_tools = sum(s["tools"] for s in servers.values())
        est = total_tools * SCHEMA_TOKENS_PER_TOOL
        severity = "high" if est > 8000 else "medium" if est > 2500 else "info"
        lines = [f"  - {name} ({info['scope']}): ~{info['tools']} tools, "
                 f"~{info['est_tokens']:,} schema tokens per turn"
                 for name, info in sorted(servers.items(),
                                          key=lambda kv: -kv[1]["est_tokens"])]
        findings.append(Finding(
            severity,
            f"{len(servers)} MCP server(s) load ~{est:,} schema tokens on every turn",
            "Schemas are prepended to context on every request, not just at session "
            "start. Disable any server you have not used in the past two weeks:\n"
            + "\n".join(lines), est))

    # --- CLAUDE.md ---------------------------------------------------------
    if claude_md and os.path.exists(claude_md):
        with open(claude_md, encoding="utf-8") as fh:
            text = fh.read()
        n_lines = text.count("\n") + (1 if text and not text.endswith("\n") else 0)
        tokens = estimate_tokens(text)
        if n_lines > CLAUDE_MD_LINE_BUDGET:
            findings.append(Finding(
                "high",
                f"CLAUDE.md is {n_lines} lines (~{tokens:,} tokens) — budget is "
                f"{CLAUDE_MD_LINE_BUDGET} lines",
                "Every word costs tokens on every message. Keep only true "
                "invariants (build commands, architecture, hard constraints); move "
                "domain knowledge and workflow guidance into on-demand skills. "
                "Placement matters too: a root-level file is injected far more "
                "often than rules loaded selectively from a rules directory.",
                tokens))
        else:
            findings.append(Finding(
                "info", f"CLAUDE.md is {n_lines} lines (~{tokens:,} tokens) — within budget",
                "Within the recommended budget.", tokens))

    # --- settings ----------------------------------------------------------
    settings = _load_json(settings_json)
    if settings:
        model = str(settings.get("model", ""))
        if "opus" in model.lower():
            findings.append(Finding(
                "medium", f"Default model is '{model}'",
                "Top-tier-by-default is one of the most expensive unexamined "
                "choices. Switch routine work to the mid tier and keep the top "
                "tier for complex tasks.", 0))
        if str(settings.get("thinkingEffort", "")).lower() == "high":
            findings.append(Finding(
                "medium", "Thinking effort is set to 'high'",
                "Medium effort completes the same tasks with roughly 76% fewer "
                "output tokens on published benchmark data — the single "
                "highest-leverage setting change available.", 0))
        if settings.get("autoMemory") is True:
            findings.append(Finding(
                "info", "Auto memory is enabled",
                "Accumulated notes reload into context each session. Disable it "
                "if a curated project memory file already covers the essentials.", 0))

    findings.sort(key=lambda f: ({"high": 0, "medium": 1, "info": 2}[f.severity],
                                 -f.est_tokens_per_turn))
    return findings
