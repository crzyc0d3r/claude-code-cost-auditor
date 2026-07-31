"""Rule-based cost-savings engine.

Every recommendation is measured rather than guessed: the engine re-simulates
the whole session with the change applied and reports the observed delta. Each
recommendation carries the settings patch that would implement it; enabled
patches can be merged into a managed-settings.json for team-wide rollout.
"""

import json
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Tuple

from .attribution import Attribution, run
from .session import SessionConfig


@dataclass
class Recommendation:
    rec_id: str
    title: str
    rationale: str
    quality_note: str
    settings_patch: Dict
    baseline_cost: float
    new_cost: float

    @property
    def savings(self) -> float:
        return self.baseline_cost - self.new_cost

    @property
    def savings_pct(self) -> float:
        return 100.0 * self.savings / self.baseline_cost if self.baseline_cost else 0.0


Candidate = Optional[Tuple[str, str, str, str, Dict, SessionConfig]]


def _rule_sonnet(cfg: SessionConfig) -> Candidate:
    if cfg.model != "opus":
        return None
    return ("switch_default_model", "Switch the default model to the mid tier",
            "Routine development work (formatting, boilerplate, small edits) rarely "
            "needs the top-tier model, which prices several times higher per token.",
            "Spot-check quality on complex multi-file refactors; keep the larger "
            "model for those tasks specifically.",
            {"model": "sonnet"}, cfg.clone(model="sonnet"))


def _rule_compact_sooner(cfg: SessionConfig) -> Candidate:
    target = 60_000
    if cfg.compaction_threshold_tokens <= target:
        return None
    return ("compact_context_sooner", "Compact context sooner",
            "Long sessions re-read their whole context every turn at the cache-read "
            "rate; a lower auto-compaction threshold trims the prefix before each replay.",
            "Summaries can drop fine detail from very early turns; prefer short, "
            "single-task sessions where possible.",
            {"autoCompactThreshold": target},
            cfg.clone(compaction_threshold_tokens=target))


def _rule_thinking_medium(cfg: SessionConfig) -> Candidate:
    if cfg.thinking_effort != "high":
        return None
    return ("lower_thinking_effort", "Set thinking effort to medium",
            "Reasoning tokens bill as output and a residue replays inside prior "
            "assistant context, so high effort compounds across turns. Published "
            "benchmark data shows medium effort completing the same tasks with "
            "roughly 76% fewer output tokens.",
            "For genuinely hard planning steps, raise effort per-request instead "
            "of globally.",
            {"thinkingEffort": "medium"}, cfg.clone(thinking_effort="medium"))


def _rule_block_unused_mcp(cfg: SessionConfig) -> Candidate:
    unused = [s for s in cfg.mcp_servers if s.calls == 0]
    if not unused:
        return None
    kept = [s for s in cfg.mcp_servers if s.calls > 0]
    names = sorted(s.name for s in unused)
    waste = sum(s.schema_tokens for s in unused)
    return ("block_unused_mcp_servers",
            f"Disable {len(unused)} MCP server(s) with zero calls",
            f"Servers {', '.join(names)} made no tool calls this session but their "
            f"schemas ({waste:,} tokens) load on every single turn regardless.",
            "Re-enable a server the moment a workflow actually needs it.",
            {"disabledMcpServers": names}, cfg.clone(mcp_servers=kept))


def _rule_cap_output(cfg: SessionConfig) -> Candidate:
    if cfg.max_output_tokens:
        return None
    cap = 1200
    return ("cap_output_tokens", "Cap output tokens per response",
            "A bounded response length keeps long generations from running away, "
            "and everything generated is also replayed on every later turn.",
            "Pick a cap generous enough for normal diffs; raise it per-request "
            "for large generations.",
            {"maxOutputTokens": cap}, cfg.clone(max_output_tokens=cap))


def _rule_disable_auto_memory(cfg: SessionConfig) -> Candidate:
    if not cfg.auto_memory_tokens:
        return None
    return ("disable_auto_memory", "Disable auto memory",
            "Auto memory reloads accumulated notes into context at the start of "
            "every session; turning it off removes that recurring overhead while "
            "leaving project memory files untouched.",
            "Keep durable knowledge in a short, curated project memory file instead.",
            {"autoMemory": False}, cfg.clone(auto_memory_tokens=0))


def _rule_drop_git_instructions(cfg: SessionConfig) -> Candidate:
    if not cfg.git_instructions_tokens:
        return None
    return ("drop_git_instructions", "Drop git workflow instructions",
            "Git guidance sits in the system prompt on every turn; teams that do "
            "not rely on agent-driven git flows pay for it continuously.",
            "Skip this if the team routinely has the agent commit and open PRs.",
            {"includeGitInstructions": False}, cfg.clone(git_instructions_tokens=0))


RULES: List[Callable[[SessionConfig], Candidate]] = [
    _rule_sonnet,
    _rule_compact_sooner,
    _rule_thinking_medium,
    _rule_block_unused_mcp,
    _rule_cap_output,
    _rule_disable_auto_memory,
    _rule_drop_git_instructions,
]


def evaluate(cfg: SessionConfig) -> Tuple[Attribution, List[Recommendation]]:
    baseline = run(cfg)
    recs: List[Recommendation] = []
    for rule in RULES:
        cand = rule(cfg)
        if cand is None:
            continue
        rec_id, title, rationale, quality_note, patch, new_cfg = cand
        new = run(new_cfg)
        recs.append(Recommendation(rec_id, title, rationale, quality_note, patch,
                                   baseline.total_cost, new.total_cost))
    recs.sort(key=lambda r: r.savings, reverse=True)
    return baseline, recs


def managed_settings(recs: List[Recommendation], enabled_ids: Optional[List[str]] = None) -> Dict:
    """Merge the patches of enabled recommendations into one settings document."""
    merged: Dict = {"$comment": "Generated policy: merge into your agent's managed settings."}
    for rec in recs:
        if enabled_ids is None or rec.rec_id in enabled_ids:
            merged.update(rec.settings_patch)
    return merged


def write_managed_settings(path: str, recs: List[Recommendation],
                           enabled_ids: Optional[List[str]] = None) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(managed_settings(recs, enabled_ids), fh, indent=2)
        fh.write("\n")
