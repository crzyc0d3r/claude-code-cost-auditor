"""CLI for the coding-agent cost auditor.

Commands
--------
demo               end-to-end walkthrough: simulate, attribute, recommend, audit
simulate           attribute a synthetic session (tweak with flags)
audit              audit real config files for per-turn token waste
export-settings    write managed-settings.json from the recommendation patches
"""

import argparse
import os
import sys

from costaudit.attribution import run as attribute_run
from costaudit.audit import audit_paths
from costaudit.recommendations import evaluate, write_managed_settings
from costaudit.report import (mermaid_sankey, render_attribution,
                              render_findings, render_recommendations)
from costaudit.session import MCPServer, SessionConfig


def default_bloated_config() -> SessionConfig:
    """A realistic 'nobody ever removed anything' developer setup."""
    servers = [
        MCPServer("github", 8, calls=40), MCPServer("filesystem", 6, calls=120),
        MCPServer("postgres", 6), MCPServer("slack", 5),
        MCPServer("jira", 5, calls=3), MCPServer("memory", 4),
        MCPServer("browser", 6, calls=22), MCPServer("search", 3, calls=15),
        MCPServer("docs", 4), MCPServer("calendar", 3),
    ]
    return SessionConfig(mcp_servers=servers)


def cmd_simulate(args: argparse.Namespace) -> None:
    cfg = default_bloated_config()
    cfg.model = args.model
    cfg.turns = args.turns
    cfg.thinking_effort = args.thinking
    att = attribute_run(cfg)
    print(render_attribution(cfg, att))
    if args.sankey:
        print()
        print(mermaid_sankey(att))


def cmd_audit(args: argparse.Namespace) -> None:
    findings = audit_paths(claude_json=args.claude_json, mcp_json=args.mcp_json,
                           claude_md=args.claude_md, settings_json=args.settings_json)
    print(render_findings(findings))


def cmd_export(args: argparse.Namespace) -> None:
    cfg = default_bloated_config()
    _, recs = evaluate(cfg)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
    write_managed_settings(args.out, recs)
    print(f"wrote {args.out} with {len(recs)} merged policy patch(es)")


def cmd_demo(_args: argparse.Namespace) -> None:
    cfg = default_bloated_config()
    baseline, recs = evaluate(cfg)
    print("=" * 78)
    print("STEP 1 — Where does the money actually go?")
    print("=" * 78)
    print(render_attribution(cfg, baseline))
    print()
    print("=" * 78)
    print("STEP 2 — What should change? (each fix re-simulated, savings measured)")
    print("=" * 78)
    print(render_recommendations(recs))
    print()
    out = os.path.join("out", "managed-settings.json")
    os.makedirs("out", exist_ok=True)
    write_managed_settings(out, recs)
    print(f"Wrote merged policy file: {out}")
    print()
    print("=" * 78)
    print("STEP 3 — The 15-minute audit, run against example config files")
    print("=" * 78)
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "examples"))
    import make_fixtures  # noqa: E402
    gen = make_fixtures.main()
    findings = audit_paths(claude_json=os.path.join(gen, "claude.json"),
                           mcp_json=os.path.join(gen, "mcp.json"),
                           claude_md=os.path.join(gen, "CLAUDE.md"),
                           settings_json=os.path.join(gen, "settings.json"))
    print(render_findings(findings))
    print()
    print("Paste-ready Mermaid sankey of the baseline session:")
    print(mermaid_sankey(baseline))


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="cost-auditor", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("demo", help="end-to-end walkthrough")
    sp.set_defaults(func=cmd_demo)

    sp = sub.add_parser("simulate", help="attribute a synthetic session")
    sp.add_argument("--model", default="opus", choices=["opus", "sonnet", "haiku"])
    sp.add_argument("--turns", type=int, default=40)
    sp.add_argument("--thinking", default="high",
                    choices=["high", "medium", "low", "off"])
    sp.add_argument("--sankey", action="store_true",
                    help="also print a Mermaid sankey block")
    sp.set_defaults(func=cmd_simulate)

    sp = sub.add_parser("audit", help="audit real config files")
    sp.add_argument("--claude-json", dest="claude_json")
    sp.add_argument("--mcp-json", dest="mcp_json")
    sp.add_argument("--claude-md", dest="claude_md")
    sp.add_argument("--settings-json", dest="settings_json")
    sp.set_defaults(func=cmd_audit)

    sp = sub.add_parser("export-settings", help="write managed-settings.json")
    sp.add_argument("--out", default=os.path.join("out", "managed-settings.json"))
    sp.set_defaults(func=cmd_export)
    return p


if __name__ == "__main__":
    args = build_parser().parse_args()
    args.func(args)
