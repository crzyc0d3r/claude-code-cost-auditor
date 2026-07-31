"""Generate example configuration fixtures for the audit CLI.

Writes a deliberately bloated setup into examples/generated/: a global
claude.json with ten MCP servers (fifty tools), a project .mcp.json, an
oversized CLAUDE.md, and a settings.json with expensive defaults.
"""

import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "generated")

SERVERS = {
    "github": 8, "filesystem": 6, "postgres": 6, "slack": 5, "jira": 5,
    "memory": 4, "browser": 6, "search": 3, "docs": 4, "calendar": 3,
}


def main() -> str:
    os.makedirs(OUT, exist_ok=True)

    claude_json = {"mcpServers": {
        name: {"command": f"{name}-mcp", "tools": [f"{name}_tool_{i}" for i in range(n)]}
        for name, n in SERVERS.items() if name not in ("browser", "search")}}
    mcp_json = {"mcpServers": {
        name: {"command": f"{name}-mcp", "tools": [f"{name}_tool_{i}" for i in range(n)]}
        for name, n in SERVERS.items() if name in ("browser", "search")}}

    claude_md = ["# Project memory", ""]
    for i in range(1, 121):
        claude_md.append(f"- Convention {i}: prefer explicit names over abbreviations "
                         f"in module group {i % 7} and keep helpers colocated.")
        claude_md.append(f"- Workflow note {i}: when touching service {i % 9}, run the "
                         f"narrow test target first, then the full suite.")
    settings = {"model": "opus", "thinkingEffort": "high", "autoMemory": True}

    with open(os.path.join(OUT, "claude.json"), "w", encoding="utf-8") as fh:
        json.dump(claude_json, fh, indent=2)
    with open(os.path.join(OUT, "mcp.json"), "w", encoding="utf-8") as fh:
        json.dump(mcp_json, fh, indent=2)
    with open(os.path.join(OUT, "CLAUDE.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(claude_md) + "\n")
    with open(os.path.join(OUT, "settings.json"), "w", encoding="utf-8") as fh:
        json.dump(settings, fh, indent=2)
    return OUT


if __name__ == "__main__":
    print(f"fixtures written to {main()}")
