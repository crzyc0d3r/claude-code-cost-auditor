"""Aggregate a simulated session ledger into tokens and dollars per category."""

from dataclasses import dataclass, field
from typing import Dict, List

from .pricing import price
from .session import (INPUT_CATEGORIES, OUTPUT_CATEGORIES, PRIOR_CATEGORIES,
                      SessionConfig, TurnLedger, USER)


@dataclass
class Attribution:
    model: str
    turns: int
    input_tokens: Dict[str, int] = field(default_factory=dict)
    input_cost: Dict[str, float] = field(default_factory=dict)
    output_tokens: Dict[str, int] = field(default_factory=dict)
    output_cost: Dict[str, float] = field(default_factory=dict)

    @property
    def total_input_tokens(self) -> int:
        return sum(self.input_tokens.values())

    @property
    def total_output_tokens(self) -> int:
        return sum(self.output_tokens.values())

    @property
    def total_input_cost(self) -> float:
        return sum(self.input_cost.values())

    @property
    def total_output_cost(self) -> float:
        return sum(self.output_cost.values())

    @property
    def total_cost(self) -> float:
        return self.total_input_cost + self.total_output_cost

    def input_share(self, cat: str) -> float:
        total = self.total_input_cost
        return self.input_cost.get(cat, 0.0) / total if total else 0.0

    def output_share(self, cat: str) -> float:
        total = self.total_output_cost
        return self.output_cost.get(cat, 0.0) / total if total else 0.0

    def user_prompt_token_share(self) -> float:
        """What fraction of all input tokens were things the developer typed."""
        total = self.total_input_tokens
        return self.input_tokens.get(USER, 0) / total if total else 0.0

    def prior_assistant_split(self) -> Dict[str, float]:
        """Cost split inside replayed prior-assistant context."""
        total = sum(self.input_cost.get(c, 0.0) for c in PRIOR_CATEGORIES)
        if not total:
            return {c: 0.0 for c in PRIOR_CATEGORIES}
        return {c: self.input_cost.get(c, 0.0) / total for c in PRIOR_CATEGORIES}


def attribute(cfg: SessionConfig, ledgers: List[TurnLedger]) -> Attribution:
    p = price(cfg.model)
    per_tok_in = p.input_per_mtok / 1e6
    per_tok_out = p.output_per_mtok / 1e6

    in_tok = {c: 0 for c in INPUT_CATEGORIES}
    in_cost = {c: 0.0 for c in INPUT_CATEGORIES}
    out_tok = {c: 0 for c in OUTPUT_CATEGORIES}
    out_cost = {c: 0.0 for c in OUTPUT_CATEGORIES}

    for led in ledgers:
        for cat, tok in led.fresh.items():
            in_tok[cat] += tok
            in_cost[cat] += tok * per_tok_in
        for cat, tok in led.cache_write.items():
            in_tok[cat] += tok
            in_cost[cat] += tok * per_tok_in * p.cache_write_mult
        for cat, tok in led.cache_read.items():
            in_tok[cat] += tok
            in_cost[cat] += tok * per_tok_in * p.cache_read_mult
        for cat, tok in led.output.items():
            out_tok[cat] += tok
            out_cost[cat] += tok * per_tok_out

    return Attribution(
        model=cfg.model,
        turns=cfg.turns,
        input_tokens={k: v for k, v in in_tok.items() if v},
        input_cost={k: v for k, v in in_cost.items() if v},
        output_tokens={k: v for k, v in out_tok.items() if v},
        output_cost={k: v for k, v in out_cost.items() if v},
    )


def run(cfg: SessionConfig) -> Attribution:
    """Simulate a session under cfg and attribute every token."""
    from .session import simulate
    return attribute(cfg, simulate(cfg))
