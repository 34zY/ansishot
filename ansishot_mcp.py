"""ansishot MCP server - exposes the renderer to any MCP host (Claude, OpenCode,
Hermes, Cursor, ...). Thin wrapper over the ansishot core; requires `mcp`:

    pip install "ansishot[mcp] @ git+https://github.com/34zY/ansishot"
    ansishot-mcp            # stdio server

Host config is one line, e.g. Claude: {"mcpServers":{"ansishot":{"command":"ansishot-mcp"}}}
"""
import os
import tempfile

import importlib

try:  # mcp v1
    _m = importlib.import_module("mcp.server.fastmcp")
except ModuleNotFoundError:  # mcp v2: FastMCP renamed to MCPServer
    _m = importlib.import_module("mcp.server.mcpserver")
FastMCP = getattr(_m, "FastMCP", None) or getattr(_m, "MCPServer")
Image = getattr(_m, "Image")

from ansishot import THEME_NAMES, resolve_theme, load_palette, parse_ansi, render_png, render_gif

mcp = FastMCP("ansishot")

# Where generated files land. Never the host's CWD. Override with ANSISHOT_OUTPUT_DIR.
OUT_DIR = os.environ.get("ANSISHOT_OUTPUT_DIR") or os.path.join(tempfile.gettempdir(), "ansishot")
os.makedirs(OUT_DIR, exist_ok=True)


@mcp.tool()
def render_terminal(
    input: str,
    format: str = "png",
    terminal: str = "dark",
    palette: str = None,
    size: int = 15,
    delay: float = 0.7,
    bold_mode: str = "weight",
    dots: bool = True,
    name: str = "terminal",
) -> list:
    """Render terminal output (with ANSI colors) to a PNG or animated GIF.

    Args:
        input: Raw terminal text (may contain ANSI escape codes), OR a path to a
            .txt file. Capture with `script -qc '<cmd>' out.txt` to keep colors.
        format: "png" (single image) or "gif" (command types, then its whole
            output appears after `delay`).
        terminal: palette to reproduce the target terminal's colors, one of
            dark, light, campbell, tango, dracula, onedark, solarized-dark,
            solarized-light.
        palette: path to a real terminal config to import (Windows Terminal .json,
            iTerm .itermcolors, Kitty .conf, or Xresources). Overrides `terminal`.
        size: Font size in px (default 15).
        delay: Seconds between a command and its output, GIF only.
        bold_mode: how bold renders - weight (bold font), bright (brighten base
            colors), or both.
        dots: draw the top-left window dots (set False to hide them).
        name: Base filename (no extension) for the output.

    Returns the output file path plus the rendered image inline.
    """
    if format not in ("png", "gif"):
        raise ValueError("format must be 'png' or 'gif'")
    if bold_mode not in ("weight", "bright", "both"):
        raise ValueError("bold_mode must be weight, bright, or both")
    if palette is None and terminal not in THEME_NAMES:
        raise ValueError(f"terminal must be one of {THEME_NAMES}")

    th = load_palette(palette) if palette else resolve_theme(terminal)

    # input is a file path only if it actually exists as a file; else it's text.
    if os.path.isfile(input):
        with open(input, encoding="utf-8", errors="replace") as f:
            text = f.read()
    else:
        text = input

    lines = parse_ansi(text.rstrip("\n"), th["fg"], th["pal"])
    out = os.path.join(OUT_DIR, f"{name}.{format}")
    if format == "png":
        render_png(lines, out, size, th, bold_mode, dots)
    else:
        render_gif(lines, out, size, th, delay, bold_mode, dots)

    return [f"Rendered {format.upper()} to {out}", Image(path=out)]


def run():
    mcp.run()


if __name__ == "__main__":
    run()
