"""Synthetic coding-agent session builder.

Models an agent loop in the style of Claude Code, where the API is stateless:
every turn re-sends the full context stack (system prompt, built-in tool
schemas, MCP schemas, project memory files, conversation history, and tool
results). Prompt caching discounts replayed tokens; it does not shrink them.
"""

from dataclasses import dataclass, field, replace
from typing import Dict, List, Tuple

# Input-side categories
STATIC = "static_overhead"          # base system prompt + built-in tool schemas
GIT = "git_instructions"            # git workflow guidance inside the system prompt
MEMORY = "claude_md_and_skills"     # CLAUDE.md, always-on skills, auto memory
MCP = "mcp_schemas"                 # serialized MCP tool definitions, prepended every turn
TOOL_RESULTS = "tool_results"       # file reads, shell output, grep results
PRIOR_TEXT = "prior_assistant_text"
PRIOR_TOOL_USE = "prior_assistant_tool_use"
PRIOR_THINKING = "prior_assistant_thinking"
USER = "user_prompts"
SUMMARY = "compaction_summary"

INPUT_CATEGORIES = [STATIC, GIT, MEMORY, MCP, TOOL_RESULTS, PRIOR_TEXT,
                    PRIOR_TOOL_USE, PRIOR_THINKING, USER, SUMMARY]

PRIOR_CATEGORIES = [PRIOR_TEXT, PRIOR_TOOL_USE, PRIOR_THINKING]

# Output-side categories
OUT_TEXT = "assistant_text"
OUT_TOOL = "tool_calls"
OUT_THINK = "thinking"
OUTPUT_CATEGORIES = [OUT_TEXT, OUT_TOOL, OUT_THINK]

THINKING_TOKENS = {"high": 1400, "medium": 340, "low": 120, "off": 0}

# Share of a turn's thinking tokens that survives into replayed history.
THINKING_REPLAY_RESIDUE = 0.05


@dataclass
class MCPServer:
    name: str
    tools: int
    calls: int = 0                       # tool calls actually made this session
    schema_tokens_per_tool: int = 320

    @property
    def schema_tokens(self) -> int:
        return self.tools * self.schema_tokens_per_tool


@dataclass
class SessionConfig:
    model: str = "opus"
    turns: int = 40
    base_system_prompt_tokens: int = 3200
    builtin_tool_schema_tokens: int = 8200
    git_instructions_tokens: int = 900
    claude_md_tokens: int = 7500
    always_on_skill_tokens: int = 4200
    auto_memory_tokens: int = 1800
    mcp_servers: List[MCPServer] = field(default_factory=list)
    user_prompt_tokens_per_turn: int = 180
    tool_calls_per_turn: float = 2.2
    tool_result_tokens_per_call: int = 900
    assistant_text_tokens_per_turn: int = 350
    assistant_tool_use_tokens_per_turn: int = 260
    thinking_effort: str = "high"        # high | medium | low | off
    max_output_tokens: int = 0           # 0 = uncapped
    compaction_threshold_tokens: int = 160_000
    compaction_keep_ratio: float = 0.08

    def clone(self, **kw) -> "SessionConfig":
        servers = kw.pop("mcp_servers", None)
        cfg = replace(self, **kw)
        source = self.mcp_servers if servers is None else servers
        cfg.mcp_servers = [replace(s) for s in source]
        return cfg

    @property
    def mcp_schema_tokens(self) -> int:
        return sum(s.schema_tokens for s in self.mcp_servers)

    def static_stack(self) -> List[Tuple[str, int]]:
        return [
            (STATIC, self.base_system_prompt_tokens + self.builtin_tool_schema_tokens),
            (GIT, self.git_instructions_tokens),
            (MEMORY, self.claude_md_tokens + self.always_on_skill_tokens + self.auto_memory_tokens),
            (MCP, self.mcp_schema_tokens),
        ]


@dataclass
class TurnLedger:
    """Token movements for one API request."""
    fresh: Dict[str, int]        # billed at the standard input rate
    cache_write: Dict[str, int]  # first-time prefix writes (input rate x write mult)
    cache_read: Dict[str, int]   # replayed context (input rate x read mult)
    output: Dict[str, int]


def simulate(cfg: SessionConfig) -> List[TurnLedger]:
    """Run the agent loop and record where every token goes, turn by turn."""
    ledgers: List[TurnLedger] = []
    history: List[Tuple[str, int]] = []
    static_cached = False

    think = THINKING_TOKENS[cfg.thinking_effort]
    out_text = cfg.assistant_text_tokens_per_turn
    out_tool = cfg.assistant_tool_use_tokens_per_turn
    if cfg.max_output_tokens:
        total = out_text + out_tool + think
        if total > cfg.max_output_tokens:
            scale = cfg.max_output_tokens / total
            out_text = int(out_text * scale)
            out_tool = int(out_tool * scale)
            think = int(think * scale)

    tool_results = int(cfg.tool_calls_per_turn * cfg.tool_result_tokens_per_call)
    static_total = sum(tok for _, tok in cfg.static_stack())

    for _ in range(cfg.turns):
        fresh: Dict[str, int] = {}
        write: Dict[str, int] = {}
        read: Dict[str, int] = {}

        # 1. Static stack: cache-write on the first request, cache-read afterwards.
        bucket = read if static_cached else write
        for cat, tok in cfg.static_stack():
            bucket[cat] = bucket.get(cat, 0) + tok
        static_cached = True

        # 2. Conversation history replays at the cache-read rate, every turn.
        for cat, tok in history:
            read[cat] = read.get(cat, 0) + tok

        # 3. This turn's user prompt and tool results enter as fresh input.
        fresh[USER] = fresh.get(USER, 0) + cfg.user_prompt_tokens_per_turn
        fresh[TOOL_RESULTS] = fresh.get(TOOL_RESULTS, 0) + tool_results

        ledgers.append(TurnLedger(fresh, write, read,
                                  {OUT_TEXT: out_text, OUT_TOOL: out_tool, OUT_THINK: think}))

        # 4. Everything from this turn joins history and replays from now on.
        history.append((USER, cfg.user_prompt_tokens_per_turn))
        history.append((TOOL_RESULTS, tool_results))
        history.append((PRIOR_TEXT, out_text))
        history.append((PRIOR_TOOL_USE, out_tool))
        history.append((PRIOR_THINKING, int(think * THINKING_REPLAY_RESIDUE)))

        # 5. Auto-compaction squashes history into a short summary.
        hist_total = sum(tok for _, tok in history)
        if hist_total + static_total > cfg.compaction_threshold_tokens:
            history = [(SUMMARY, int(hist_total * cfg.compaction_keep_ratio))]

    return ledgers
