# GhostQA MCP server

Use GhostQA from Claude Code, Claude Desktop or any MCP client: ask "what did the last scan of my
shop find?", "explain F-003 and how to fix it in Express", or "scan my local app again".

| Tool | What it does |
|---|---|
| `list_projects` | Your projects, and whether security scans are allowed on each |
| `list_runs` | Recent scans (all projects, or one by name, id or URL) |
| `scan_status` | Status of one scan, with its live-view link |
| `get_findings` | One scan's findings, most severe first (optionally one severity, or including dismissed) |
| `explain_finding` | Everything about one finding: what happened, why it matters, evidence, steps to reproduce, fixes for each stack |
| `start_scan` | Starts a QA or security scan, **only on localhost/private targets (self-hosted) or verified domains**. Security mode also needs `i_own_this_site=true`, which the assistant may set only when you have said so |

It is a thin client of the GhostQA API that signs in as you, so it sees only your own projects.

## Set up

```bash
pip install -e .            # installs the ghostqa-mcp command
```

Claude Code:

```bash
claude mcp add ghostqa \
  -e GHOSTQA_API_URL=http://localhost:8100 \
  -e GHOSTQA_EMAIL=you@example.com -e GHOSTQA_PASSWORD='your-password' \
  -- ghostqa-mcp
```

Claude Desktop (`claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "ghostqa": {
      "command": "ghostqa-mcp",
      "env": {
        "GHOSTQA_API_URL": "http://localhost:8100",
        "GHOSTQA_DASHBOARD_URL": "http://localhost:3200",
        "GHOSTQA_EMAIL": "you@example.com",
        "GHOSTQA_PASSWORD": "your-password"
      }
    }
  }
}
```

Instead of email and password you can pass `GHOSTQA_TOKEN` (a login token from the API).

Tests: `tests/test_mcp_server.py` drives every tool through a real MCP client against the API.
