"""ansishot MCP server - exposes the renderer to any MCP host (Claude, OpenCode,
Hermes, Cursor, ...). Thin wrapper over the ansishot core; requires `mcp`:

    pip install "ansishot[mcp]"
    ansishot-mcp            # stdio server

Host config is one line, e.g. Claude: {"mcpServers":{"ansishot":{"command":"ansishot-mcp"}}}
"""
import os
import tempfile

from mcp.server.fastmcp import FastMCP, Image

from ansishot import THEMES, parse_ansi, render_png, render_gif

mcp = FastMCP("ansishot")

# Where generated files land. Never the host's CWD. Override with ANSISHOT_OUTPUT_DIR.
OUT_DIR = os.environ.get("ANSISHOT_OUTPUT_DIR") or os.path.join(tempfile.gettempdir(), "ansishot")
os.makedirs(OUT_DIR, exist_ok=True)


@mcp.tool()
def render_terminal(
    input: str,
    format: str = "png",
    theme: str = "dark",
    size: int = 15,
    delay: float = 0.7,
    name: str = "terminal",
) -> list:
    """Render terminal output (with ANSI colors) to a PNG or animated GIF.

    Args:
        input: Raw terminal text (may contain ANSI escape codes), OR a path to a
            .txt file. Capture with `script -qc '<cmd>' out.txt` to keep colors.
        format: "png" (single image) or "gif" (command types, then its whole
            output appears after `delay`).
        theme: "dark" or "light".
        size: Font size in px (default 15).
        delay: Seconds between a command and its output, GIF only.
        name: Base filename (no extension) for the output.

    Returns the output file path plus the rendered image inline.
    """
    if format not in ("png", "gif"):
        raise ValueError("format must be 'png' or 'gif'")
    if theme not in THEMES:
        raise ValueError(f"theme must be one of {list(THEMES)}")

    # input is a file path only if it actually exists as a file; else it's text.
    if os.path.isfile(input):
        with open(input, encoding="utf-8", errors="replace") as f:
            text = f.read()
    else:
        text = input

    lines = parse_ansi(text.rstrip("\n"), THEMES[theme]["fg"])
    out = os.path.join(OUT_DIR, f"{name}.{format}")
    if format == "png":
        render_png(lines, out, size, theme)
    else:
        render_gif(lines, out, size, theme, delay)

    return [f"Rendered {format.upper()} → {out}", Image(path=out)]


def run():
    mcp.run()


if __name__ == "__main__":
    run()
