"""Plain-text renderers for attributions, recommendations, and audit findings."""

from typing import List

from .attribution import Attribution
from .audit import Finding
from .recommendations import Recommendation
from .session import (INPUT_CATEGORIES, OUTPUT_CATEGORIES, PRIOR_CATEGORIES,
                      SessionConfig, USER)

LABELS = {
    "static_overhead": "Static overhead (system prompt + built-in tools)",
    "git_instructions": "Git instructions",
    "claude_md_and_skills": "CLAUDE.md, skills and auto memory",
    "mcp_schemas": "MCP server schemas",
    "tool_results": "Tool results",
    "prior_assistant_text": "Prior assistant: text",
    "prior_assistant_tool_use": "Prior assistant: tool_use",
    "prior_assistant_thinking": "Prior assistant: thinking",
    "user_prompts": "User prompts",
    "compaction_summary": "Compaction summaries",
    "assistant_text": "Assistant text",
    "tool_calls": "Built-in tool calls",
    "thinking": "Thinking",
}


def _money(x: float) -> str:
    return f"${x:,.2f}"


def render_attribution(cfg: SessionConfig, att: Attribution) -> str:
    lines: List[str] = []
    lines.append(f"Session: {att.turns} turns | model: {att.model} | "
                 f"total {_money(att.total_cost)} "
                 f"(input {_money(att.total_input_cost)}, output {_money(att.total_output_cost)})")
    lines.append("")
    lines.append("INPUT SPEND BY CATEGORY")
    lines.append(f"  {'category':<48}{'tokens':>14}{'cost':>12}{'share':>8}")
    for cat in INPUT_CATEGORIES:
        if cat not in att.input_cost:
            continue
        lines.append(f"  {LABELS[cat]:<48}{att.input_tokens[cat]:>14,}"
                     f"{_money(att.input_cost[cat]):>12}{att.input_share(cat):>7.1%}")
    lines.append("")
    lines.append("OUTPUT SPEND BY CATEGORY")
    lines.append(f"  {'category':<48}{'tokens':>14}{'cost':>12}{'share':>8}")
    for cat in OUTPUT_CATEGORIES:
        if cat not in att.output_cost:
            continue
        lines.append(f"  {LABELS[cat]:<48}{att.output_tokens[cat]:>14,}"
                     f"{_money(att.output_cost[cat]):>12}{att.output_share(cat):>7.1%}")
    lines.append("")
    lines.append("KEY CALLOUTS")
    lines.append(f"  * Only {att.user_prompt_token_share():.1%} of input tokens were "
                 "things the developer actually typed.")
    split = att.prior_assistant_split()
    lines.append("  * Inside replayed prior-assistant context, cost splits "
                 + ", ".join(f"{LABELS[c].split(': ')[1]} {split[c]:.1%}"
                             for c in PRIOR_CATEGORIES)
                 + " — replayed tool_use, not conversation text, is the big tax.")
    unused = [s for s in cfg.mcp_servers if s.calls == 0]
    if unused:
        waste = sum(s.schema_tokens for s in unused)
        lines.append(f"  * WASTE: {len(unused)} MCP server(s) made zero calls yet "
                     f"loaded {waste:,} schema tokens on every turn: "
                     + ", ".join(sorted(s.name for s in unused)) + ".")
    return "\n".join(lines)


def render_recommendations(recs: List[Recommendation]) -> str:
    if not recs:
        return "No applicable recommendations — configuration already lean."
    lines = ["COST-SAVINGS RECOMMENDATIONS (measured by re-simulation, ranked)"]
    for i, rec in enumerate(recs, 1):
        lines.append(f"  {i}. {rec.title}  —  saves {_money(rec.savings)} "
                     f"({rec.savings_pct:.1f}% of total)")
        lines.append(f"     why: {rec.rationale}")
        lines.append(f"     quality note: {rec.quality_note}")
        lines.append(f"     settings patch: {rec.settings_patch}")
    return "\n".join(lines)


def render_findings(findings: List[Finding]) -> str:
    if not findings:
        return "No findings — nothing to audit or configuration is minimal."
    lines = ["CONFIG AUDIT FINDINGS"]
    for f in findings:
        impact = f" (~{f.est_tokens_per_turn:,} tokens/turn)" if f.est_tokens_per_turn else ""
        lines.append(f"  [{f.severity.upper():<6}] {f.title}{impact}")
        for row in f.detail.splitlines():
            lines.append(f"      {row}")
    return "\n".join(lines)


def mermaid_sankey(att: Attribution) -> str:
    """Mermaid sankey-beta source mapping spend from categories through the agent."""
    rows = ["```mermaid", "sankey-beta"]
    for cat, cost in sorted(att.input_cost.items(), key=lambda kv: -kv[1]):
        rows.append(f"{LABELS[cat]},Agent context,{cost:.2f}")
    for cat, cost in sorted(att.output_cost.items(), key=lambda kv: -kv[1]):
        rows.append(f"Agent context,{LABELS[cat]},{cost:.2f}")
    rows.append("```")
    return "\n".join(rows)
