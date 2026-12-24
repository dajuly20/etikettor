# Etikettor in Docker: headless MCP server

Runs Etikettor's MCP server without a window as a streamable-HTTP endpoint, `http://127.0.0.1:8790/mcp`.
AI assistants can then create, preview and (only if allowed) print labels.

## Start

```bash
docker compose -f packaging/docker/compose.yaml up -d --build
claude mcp add --transport http etikettor http://127.0.0.1:8790/mcp     # Claude Code
```

The compose file works without a `.env` file: every value has a default. To change values, copy `.env.example`
to `.env` next to `compose.yaml`.

| Variable | Default | Meaning |
|---|---|---|
| `ETIKETTOR_MCP_PORT` | `8790` | Port on the host |
| `ETIKETTOR_MCP_BIND` | `127.0.0.1` | Host address. The endpoint has no login: use `0.0.0.0` only in a trusted network |
| `ETIKETTOR_MCP_ALLOW_PRINT` | `0` | `1` allows real printing through MCP |
| `CUPS_SERVER` | `/run/cups/cups.sock` | CUPS server: the host's socket (mounted) or `host:port` |
| `ETIKETTOR_DATA` | `./data` | Labels (`labels/`) and settings (`.config/etikettor/`) |

Even with printing allowed, `print_label` needs `dry_run=false` and `confirm_tape_mm`. If the printer can be
asked, the loaded tape must also match the label.

## Printer

- **Through CUPS (default):** the container prints with `lp` through the host's CUPS socket. The queue must
  exist on the host (`printer-driver-ptouch`). Choose the queue once:
  `docker exec etikettor-mcp etikettor config set print/default_queue <queue>`.
- **Printer connected directly by USB:** uncomment `devices:` in `compose.yaml` and pass `/dev/usb/lp0`
  through. The container can then read the loaded tape (`printer_status`, and the tape check before printing).
  Printing still goes through CUPS, on the host or a CUPS server on the network.
- Without CUPS, `print_label` with `dry_run=true` still works; the offline driver run is skipped.

## Tools

`create_label`, `list_templates`, `fill_template`, `preview_label`, `label_info`, `search_symbols`,
`printer_status`, `print_label`. Details: `etikettor/mcp_server.py`.

## Without Docker

```bash
pipx install "etikettor[mcp]"
etikettor-mcp --http 127.0.0.1:8790        # or ETIKETTOR_MCP_HTTP=127.0.0.1:8790 etikettor-mcp
```
