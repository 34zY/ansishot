---
name: ansishot
description: Use when turning terminal ANSI output into PNG/GIF evidence.
version: 1.0.0
author: 34zY
license: MIT
metadata:
  hermes:
    tags: [terminal, ansi, png, gif, pentest, evidence, reporting]
---

# ansishot

## When to Use

Render terminal output (scans, proofs, PoC sessions) into shareable images:
static PNG or animated GIF, with the real ANSI colors.

## CLI

```bash
ansishot recon.txt -o out.png                     # PNG
ansishot recon.txt --gif -o out.gif               # animated GIF (command, then output)
ansishot recon.txt --terminal campbell            # Windows Terminal palette
ansishot recon.txt --terminal dracula|onedark|tango|solarized-dark|solarized-light
ansishot recon.txt --palette scheme.json          # import a real palette (Windows Terminal .json, iTerm .itermcolors, kitty .conf, Xresources)
cat out.txt | ansishot - -o out.png               # stdin
```

Flags: `--size 15` (px), `--light`, `--delay 0.7` (GIF), `--bold-mode weight|bright|both`, `--no-dots`.

## Capturing ANSI (otherwise colors are lost)

A plain pipe strips colors - tools detect they are not writing to a terminal.
Force color at the source:

```bash
ip -c=always ...; ls --color=always; grep --color=always ...
# or capture through a pty:
script -qc 'nmap -sV target' recon.txt
```

Truecolor (`38;2;r;g;b`) renders exactly, palette-independent. Indexed colors
need `--terminal <palette>` matching the terminal the operator actually saw.

## MCP

Serveur stdio `ansishot-mcp` (install: `pip install "ansishot[mcp] @ git+https://github.com/34zY/ansishot"`), one
tool: `render_terminal(input, format, terminal, palette, size, delay, bold_mode, dots, name)`.
`input` is raw text OR a path to an existing .txt file. `format` is png|gif.
Returns the output path plus the image inline. Default output dir:
`%TEMP%/ansishot/` (override with env `ANSISHOT_OUTPUT_DIR`).

Host config example (Claude / Hermes / any MCP host):

```json
{ "mcpServers": { "ansishot": { "command": "ansishot-mcp" } } }
```

Newly registered MCP tools appear only after a session reload (`/reload-mcp`)
or a new session. If the server does not answer: `hermes mcp test ansishot`
(or the host equivalent).

## Evidence workflow (pentest / reports)

1. Capture the output with colors (`script -qc` or `--color=always` flags).
2. Render: `ansishot cap.txt -o evidence/<date>-<subject>.png --terminal campbell`.
3. Never leave artifacts in `%TEMP%` when they are evidence: copy them to your
   evidence directory, timestamped.

## Pitfalls

- Output paths: always absolute, native-style (`C:/...`, `/home/...`) for
  native executables; Git Bash `/tmp` paths fail with FileNotFoundError on
  Windows native binaries.
- mcp>=2 renamed `FastMCP` to `MCPServer`; `ansishot_mcp.py` ships an import
  shim supporting both v1 and v2 - do not revert it.
- Editable install (`pip install -e .`): editing `ansishot.py` takes effect
  immediately, no reinstall needed.