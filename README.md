<h1 align="center">ansishot</h1>

<p align="center"><b>Turn ugly terminal copy-paste into clean PNGs & GIFs.</b><br>
Full ANSI color · animated GIFs · one command · zero config.</p>

<p align="center">
  <img src="docs/social-preview.png" alt="ansishot - terminal ANSI output rendered to clean PNGs and GIFs" width="640">
</p>

<p align="center">
  <img alt="MIT" src="https://img.shields.io/badge/license-MIT-green">
  <img alt="Python" src="https://img.shields.io/badge/python-3.9%2B-blue">
  <img alt="deps" src="https://img.shields.io/badge/deps-pillow-orange">
  <img alt="MCP" src="https://img.shields.io/badge/MCP-ready-8A2BE2">
  <img alt="Release" src="https://img.shields.io/github/v/release/34zY/ansishot">
</p>

<p align="center">
  <img src="examples/recon.gif" alt="ansishot demo" width="540">
</p>

```bash
pip install git+https://github.com/34zY/ansishot
ansishot recon.txt --gif        # -> recon.gif  🎬
```

That's it. Point it at any terminal output, get a shareable image.

---

## Why

Screenshots of your terminal are inconsistent and copy-pasted output is grey and
lifeless. **ansishot** renders the real thing - ANSI colors and all - into crisp
PNGs for docs and reports, or GIFs that replay a command then its output. Great
for READMEs, bug reports, and pentest evidence.

- 🎨 **Real colors & styles** - ANSI 16 / 256 / truecolor, plus bold, dim, italic, underline, strikethrough, reverse and background colors
- 🎬 **Smart GIFs** - the command appears, pause, then its whole output at once (no line-by-line noise)
- 🪶 **One dependency** (Pillow), single file, importable as a library
- 🔌 **Plugs into your tools** - Claude Code plugin + MCP server for any agent

## Quickstart

```bash
ansishot recon.txt                 # -> recon.png
ansishot recon.txt --gif           # -> recon.gif  (animated)
ansishot recon.txt --light --size 16
cat output | ansishot - -o out.png # from stdin
```

## Use it in Claude & your editor 🔌

**Claude Code plugin** - one install, then a `/ansishot` command:

```
/plugin marketplace add 34zY/ansishot
/plugin install ansishot
/ansishot recon.txt --gif
```

**MCP server** - one server, every MCP host (Claude, OpenCode, Cursor, Hermes…):

```bash
pip install "ansishot[mcp] @ git+https://github.com/34zY/ansishot"
```

<table>
<tr><td><b>Claude</b></td><td><code>{ "mcpServers": { "ansishot": { "command": "ansishot-mcp" } } }</code></td></tr>
<tr><td><b>OpenCode</b></td><td><code>{ "mcp": { "ansishot": { "type": "local", "command": ["ansishot-mcp"] } } }</code></td></tr>
<tr><td><b>Any client</b></td><td>stdio server, command <code>ansishot-mcp</code> (or <code>uvx --from "ansishot[mcp] @ git+https://github.com/34zY/ansishot" ansishot-mcp</code>)</td></tr>
</table>

Exposes one tool - `render_terminal(input, format, theme, size, delay)` - returning the image inline.

## Options

| Flag | Default | What |
|------|---------|------|
| `--gif` | off | animated GIF instead of PNG |
| `--delay` | `0.7` | GIF: seconds between a command and its output |
| `--size` | `15` | font size (px) |
| `--light` | dark | light theme |
| `--terminal` | - | reproduce a terminal's palette: `campbell`, `tango`, `dracula`, `onedark`, `solarized-dark`, `solarized-light` |
| `--bold-mode` | `weight` | how bold renders: `weight` (bold font), `bright` (brighten base colors), `both` |
| `--no-dots` | dots on | hide the top-left window dots |
| `-o` | `<input>.png/.gif` | output path |

## Match the target terminal 🎯

The 16 ANSI colors are not standard: red on Windows Terminal is not red on GNOME
Terminal. Pick the palette the operator actually saw so the image matches reality:

```bash
ansishot recon.txt --terminal dracula
ansishot recon.txt --terminal campbell        # Windows Terminal default
```

Or import your terminal's exact config so the image matches your setup 1:1:

```bash
ansishot recon.txt --palette ~/.config/kitty/kitty.conf
ansishot recon.txt --palette MyScheme.itermcolors      # iTerm2
ansishot recon.txt --palette windows-terminal.json     # Windows Terminal scheme
ansishot recon.txt --palette ~/.Xresources             # xterm / rxvt
```

Truecolor captures (`38;2;r;g;b`) are palette-independent and always exact, so a
truecolor capture reproduces perfectly whatever palette you pass.

<p align="center"><img src="examples/terminals.png" alt="same output in four terminal palettes" width="560"></p>

## Keep the real colors 🎨

A plain pipe (`cmd > file.txt`) usually strips color - tools detect they aren't
writing to a terminal. Capture through a pty instead:

```bash
script -qc 'ip -c a; ss -tunlp' recon.txt   # keeps ANSI from any command
# or force per tool:  ip -c=always … ,  ls --color=always ,  grep --color=always
```

## As a library

```python
from ansishot import parse_ansi, render_png, render_gif, THEMES
lines = parse_ansi(open("recon.txt").read(), THEMES["dark"]["fg"])
render_gif(lines, "out.gif", size=15, theme="dark", delay=0.7)
```

## Develop

```bash
pip install -e ".[dev]"
python ansishot.py --selfcheck && pytest -q
```

## License

MIT
