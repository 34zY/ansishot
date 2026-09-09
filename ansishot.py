#!/usr/bin/env python3
"""ansishot - render terminal output (.txt with ANSI colors) to PNG or animated GIF.

Usage:
    python ansishot.py recon.txt                    # -> recon.png (colors preserved)
    python ansishot.py recon.txt -o proof.png
    python ansishot.py recon.txt --gif              # -> recon.gif (command, pause, then output)
    python ansishot.py recon.txt --gif --delay 0.4  # 0.4s between a command and its output
    cat file | python ansishot.py - -o out.png
    python ansishot.py recon.txt --size 16 --light

Real terminal colors: capture WITH color kept, e.g.
    script -qc 'ip -c a; ss -tunlp' recon.txt      # 'script' keeps ANSI (pty)
    ip -c=always a > recon.txt                      # or force color per tool
A plain pipe (cmd > file) usually strips color because tools detect a non-tty.
"""
import argparse
import re
import sys
from dataclasses import dataclass, replace
from PIL import Image, ImageDraw, ImageFont

THEMES = {
    "dark":  {"bg": (24, 24, 30),   "fg": (220, 220, 220)},
    "light": {"bg": (250, 250, 250), "fg": (30, 30, 30)},
}
# xterm/VS Code 16-color palette: 30-37 normal, 90-97 bright
PAL = {
    30: (0, 0, 0), 31: (205, 49, 49), 32: (13, 188, 121), 33: (229, 199, 16),
    34: (36, 114, 200), 35: (188, 63, 188), 36: (17, 168, 205), 37: (229, 229, 229),
    90: (102, 102, 102), 91: (241, 76, 76), 92: (35, 209, 139), 93: (245, 245, 67),
    94: (59, 142, 234), 95: (214, 112, 214), 96: (41, 184, 219), 97: (255, 255, 255),
}


def _hex(h):
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _pal16(colors):
    """Build a palette dict (keyed 30-37 normal, 90-97 bright) from 16 hex colors."""
    rgb = [_hex(c) for c in colors]
    d = {30 + i: rgb[i] for i in range(8)}
    d.update({90 + i: rgb[8 + i] for i in range(8)})
    return d


# Named terminal palettes: 16 colors (0-7 normal, 8-15 bright) + default fg/bg.
# Lets an image reproduce what the operator actually saw on the target terminal.
PALETTES = {
    "campbell": {"pal": _pal16([  # Windows Terminal default
        "0C0C0C", "C50F1F", "13A10E", "C19C00", "0037DA", "881798", "3A96DD", "CCCCCC",
        "767676", "E74856", "16C60C", "F9F1A5", "3B78FF", "B4009E", "61D6D6", "F2F2F2"]),
        "fg": _hex("CCCCCC"), "bg": _hex("0C0C0C")},
    "tango": {"pal": _pal16([  # GNOME Terminal
        "000000", "CC0000", "4E9A06", "C4A000", "3465A4", "75507B", "06989A", "D3D7CF",
        "555753", "EF2929", "8AE234", "FCE94F", "729FCF", "AD7FA8", "34E2E2", "EEEEEC"]),
        "fg": _hex("D3D7CF"), "bg": _hex("2E3436")},
    "dracula": {"pal": _pal16([
        "21222C", "FF5555", "50FA7B", "F1FA8C", "BD93F9", "FF79C6", "8BE9FD", "F8F8F2",
        "6272A4", "FF6E6E", "69FF94", "FFFFA5", "D6ACFF", "FF92DF", "A4FFFF", "FFFFFF"]),
        "fg": _hex("F8F8F2"), "bg": _hex("282A36")},
    "onedark": {"pal": _pal16([
        "282C34", "E06C75", "98C379", "E5C07B", "61AFEF", "C678DD", "56B6C2", "ABB2BF",
        "5C6370", "E06C75", "98C379", "E5C07B", "61AFEF", "C678DD", "56B6C2", "FFFFFF"]),
        "fg": _hex("ABB2BF"), "bg": _hex("282C34")},
    "solarized-dark": {"pal": _pal16([
        "073642", "DC322F", "859900", "B58900", "268BD2", "D33682", "2AA198", "EEE8D5",
        "002B36", "CB4B16", "586E75", "657B83", "839496", "6C71C4", "93A1A1", "FDF6E3"]),
        "fg": _hex("839496"), "bg": _hex("002B36")},
    "solarized-light": {"pal": _pal16([
        "073642", "DC322F", "859900", "B58900", "268BD2", "D33682", "2AA198", "EEE8D5",
        "002B36", "CB4B16", "586E75", "657B83", "839496", "6C71C4", "93A1A1", "FDF6E3"]),
        "fg": _hex("657B83"), "bg": _hex("FDF6E3")},
}


def resolve_theme(name):
    """Return {'pal', 'fg', 'bg'} for a resolved dict, a terminal name, or dark/light."""
    if isinstance(name, dict):
        return name
    if name in PALETTES:
        return PALETTES[name]
    t = THEMES.get(name, THEMES["dark"])
    return {"pal": PAL, "fg": t["fg"], "bg": t["bg"]}


THEME_NAMES = ["dark", "light"] + sorted(PALETTES)


def _build_palette(colors, fg=None, bg=None):
    """Make a {'pal','fg','bg'} theme from 16 colors (hex str or rgb tuples)."""
    def rgb(c):
        return c if isinstance(c, tuple) else _hex(c)
    r = [rgb(c) for c in colors]
    pal = {30 + i: r[i] for i in range(8)}
    pal.update({90 + i: r[8 + i] for i in range(8)})
    return {"pal": pal, "fg": rgb(fg) if fg else r[7], "bg": rgb(bg) if bg else r[0]}


def _pal_windows_terminal(raw):
    import json
    d = json.loads(raw)
    if "schemes" in d:                           # a full settings.json -> first scheme
        d = d["schemes"][0]
    keys = ["black", "red", "green", "yellow", "blue", "purple", "cyan", "white",
            "brightBlack", "brightRed", "brightGreen", "brightYellow",
            "brightBlue", "brightPurple", "brightCyan", "brightWhite"]
    return _build_palette([d[k] for k in keys], d.get("foreground"), d.get("background"))


def _pal_iterm(raw):
    import plistlib
    d = plistlib.loads(raw.encode() if isinstance(raw, str) else raw)

    def col(name):
        c = d[name]
        return tuple(round(c[k + " Component"] * 255) for k in ("Red", "Green", "Blue"))

    colors = [col(f"Ansi {i} Color") for i in range(16)]
    fg = col("Foreground Color") if "Foreground Color" in d else None
    bg = col("Background Color") if "Background Color" in d else None
    return _build_palette(colors, fg, bg)


def _pal_kitty(raw):
    m = dict(re.findall(r"(?m)^\s*(\w+)\s+(#[0-9a-fA-F]{6})", raw))
    return _build_palette([m[f"color{i}"] for i in range(16)],
                          m.get("foreground"), m.get("background"))


def _pal_xresources(raw):
    m = {}
    for key, val in re.findall(r"(?m)^\s*[\w.*]*?\b(color\d+|foreground|background)\s*:\s*(#[0-9a-fA-F]{6})", raw):
        m[key] = val
    return _build_palette([m[f"color{i}"] for i in range(16)],
                          m.get("foreground"), m.get("background"))


def _parse_palette(raw, path=""):
    low = path.lower()
    if low.endswith(".itermcolors") or "<plist" in raw[:200]:
        return _pal_iterm(raw)
    if low.endswith(".json") or raw.lstrip().startswith("{"):
        return _pal_windows_terminal(raw)
    if re.search(r"(?m)^\s*color0\s+#", raw):
        return _pal_kitty(raw)
    return _pal_xresources(raw)


def load_palette(path):
    """Load a real terminal config (Windows Terminal .json, iTerm .itermcolors,
    Kitty .conf, or Xresources) into a {'pal','fg','bg'} theme."""
    with open(path, encoding="utf-8", errors="replace") as f:
        return _parse_palette(f.read(), path)

FONT_CANDIDATES = [
    r"C:\Windows\Fonts\consola.ttf", r"C:\Windows\Fonts\cour.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/System/Library/Fonts/Menlo.ttc",
]
PAD = 18
# Match any escape sequence. SGR (color/style) is captured in group 'sgr' and
# applied; every other escape (OSC titles, cursor moves, ...) is stripped so it
# never renders as literal text.
ANSI = re.compile(
    r"\x1b\[(?P<sgr>[0-9;:]*)m"          # SGR: colors & attributes (';' or ':' form)
    r"|\x1b\][\s\S]*?(?:\x07|\x1b\\)"    # OSC string (e.g. window title)
    r"|\x1b\[[0-9;?]*[@-~]"              # other CSI (cursor moves, erase, ...)
    r"|\x1b[@-Z\\-_]"                     # other single-char escapes
)


@dataclass
class Style:
    """Terminal cell style. fg_idx (0-7) is set when fg is a base ANSI color, so
    bold can pick the matching bright variant under --bold-mode bright/both."""
    fg: tuple
    bg: tuple = None            # None = terminal default background
    fg_idx: int = None          # 0-7 if fg came from a 30-37 code, else None
    bold: bool = False
    dim: bool = False
    italic: bool = False
    underline: bool = False
    reverse: bool = False
    conceal: bool = False
    strike: bool = False


def _blend(c1, c2, t):
    """Linear blend of two RGB colors, t in [0, 1]."""
    return tuple(round(a + (b - a) * t) for a, b in zip(c1, c2))


# (regular, bold, italic, bold-italic) font families, first that loads wins.
FONT_FAMILIES = [
    (r"C:\Windows\Fonts\consola.ttf", r"C:\Windows\Fonts\consolab.ttf",
     r"C:\Windows\Fonts\consolai.ttf", r"C:\Windows\Fonts\consolaz.ttf"),
    ("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
     "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
     "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Oblique.ttf",
     "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-BoldOblique.ttf"),
]


def load_font(size):
    for p in FONT_CANDIDATES:
        try:
            return ImageFont.truetype(p, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _font_variants(size):
    """Return {(bold, italic): font}. Missing variants fall back to regular."""
    reg = load_font(size)
    variants = {k: reg for k in ((False, False), (True, False), (False, True), (True, True))}
    for r_, b_, i_, z_ in FONT_FAMILIES:
        try:
            base = ImageFont.truetype(r_, size)
        except OSError:
            continue

        def _try(path, fb=base):
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                return fb

        variants = {(False, False): base, (True, False): _try(b_),
                    (False, True): _try(i_), (True, True): _try(z_)}
        break
    return variants


def xterm256(n, pal=PAL):
    """Map an xterm 256-color index to an (r, g, b) tuple, using palette pal for 0-15."""
    if n < 16:                                  # 0-7 normal (30-37), 8-15 bright (90-97)
        return pal[(30 if n < 8 else 90) + (n % 8)]
    if n <= 231:                                # 6x6x6 color cube
        n -= 16
        steps = (0, 95, 135, 175, 215, 255)
        return steps[n // 36], steps[(n % 36) // 6], steps[n % 6]
    c = 8 + (n - 232) * 10                       # grayscale ramp
    return c, c, c


def _sgr_simple(c, st, default_fg, pal=PAL):
    """Apply a single non-extended SGR code, mutating Style st in place."""
    if c == 0:
        st.__dict__.update(Style(fg=default_fg).__dict__)
    elif c == 1:
        st.bold = True
    elif c == 2:
        st.dim = True
    elif c == 3:
        st.italic = True
    elif c == 4:
        st.underline = True
    elif c == 7:
        st.reverse = True
    elif c == 8:
        st.conceal = True
    elif c == 9:
        st.strike = True
    elif c == 22:
        st.bold = st.dim = False
    elif c == 23:
        st.italic = False
    elif c == 24:
        st.underline = False
    elif c == 27:
        st.reverse = False
    elif c == 28:
        st.conceal = False
    elif c == 29:
        st.strike = False
    elif 30 <= c <= 37:
        st.fg, st.fg_idx = pal[c], c - 30
    elif c == 39:
        st.fg, st.fg_idx = default_fg, None
    elif 40 <= c <= 47:
        st.bg = pal[c - 10]
    elif c == 49:
        st.bg = None
    elif 90 <= c <= 97:
        st.fg, st.fg_idx = pal[c], None
    elif 100 <= c <= 107:
        st.bg = pal[c - 10]


def _sgr_colon(tok, st, default_fg, pal=PAL):
    """Apply a colon-form SGR token, e.g. '38:5:196', '48:2::10:20:30', '4:3'."""
    sub = tok.split(":")
    try:
        head = sub[0]
        if head in ("38", "48") and len(sub) >= 3:
            color = None
            if sub[1] == "5":
                color = xterm256(int(sub[2]), pal)
            elif sub[1] == "2":
                nums = [int(x) for x in sub[2:] if x != ""]  # colorspace field optional
                if len(nums) >= 3:
                    color = tuple(nums[-3:])
            if color is not None:
                if head == "38":
                    st.fg, st.fg_idx = color, None
                else:
                    st.bg = color
        else:                                    # e.g. underline style '4:3'
            _sgr_simple(int(head), st, default_fg, pal)
    except ValueError:
        pass


def _apply_sgr(params, st, default_fg, pal=PAL):
    """Update Style st from an SGR parameter string (';' and ':' forms)."""
    tokens = params.split(";") if params else ["0"]
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if ":" in tok:                           # self-contained colon-form token
            _sgr_colon(tok, st, default_fg, pal)
            i += 1
            continue
        try:
            c = int(tok) if tok else 0
        except ValueError:
            i += 1
            continue
        if c in (38, 48) and i + 1 < len(tokens):    # ';'-form extended fg/bg
            color, adv = None, 1
            if tokens[i + 1] == "5" and i + 2 < len(tokens):
                color, adv = xterm256(int(tokens[i + 2]), pal), 3
            elif tokens[i + 1] == "2" and i + 4 < len(tokens):
                color = (int(tokens[i + 2]), int(tokens[i + 3]), int(tokens[i + 4])); adv = 5
            if color is not None:
                if c == 38:
                    st.fg, st.fg_idx = color, None
                else:
                    st.bg = color
            i += adv
            continue
        _sgr_simple(c, st, default_fg, pal)
        i += 1


def parse_ansi(text, default_fg, pal=PAL):
    """Return list of lines; each line = list of (text, Style) segments."""
    text = text.replace("\r", "")
    lines, cur, st, pos = [], [], Style(fg=default_fg), 0
    for m in ANSI.finditer(text):
        chunk = text[pos:m.start()]
        pos = m.end()
        parts = chunk.split("\n")
        for i, part in enumerate(parts):
            if part:
                cur.append((part, replace(st)))   # snapshot current style
            if i < len(parts) - 1:
                lines.append(cur)
                cur = []
        sgr = m.group("sgr")
        if sgr is not None:                      # SGR: apply; any other escape is stripped
            _apply_sgr(sgr, st, default_fg, pal)
    tail = text[pos:].split("\n")
    for i, part in enumerate(tail):
        if part:
            cur.append((part, replace(st)))
        if i < len(tail) - 1:
            lines.append(cur)
            cur = []
    lines.append(cur)
    return lines


def uses_indexed_color(text):
    """True if the capture uses palette-dependent colors (16 base or 256 index < 16).
    Cube/grayscale 256 and truecolor are palette-independent, so they don't count."""
    for m in re.finditer(r"\x1b\[([0-9;:]*)m", text):
        toks = re.split(r"[;:]", m.group(1))
        for j, t in enumerate(toks):
            if not t.isdigit():
                continue
            n = int(t)
            if 30 <= n <= 37 or 40 <= n <= 47 or 90 <= n <= 97 or 100 <= n <= 107:
                return True
            if n in (38, 48) and j + 2 < len(toks) and toks[j + 1] == "5":
                try:
                    if int(toks[j + 2]) < 16:
                        return True
                except ValueError:
                    pass
    return False


def _canvas(lines, char_w, lh, bg):
    maxlen = max((sum(len(t) for t, _ in ln) for ln in lines), default=40)
    W = int(PAD * 2 + char_w * max(maxlen, 30))
    H = PAD * 2 + lh * (len(lines) + 2)
    return Image.new("RGB", (W, H), bg)


def _effective(st, theme_bg, bold_mode, pal=PAL):
    """Resolve a Style to concrete (fg, bg_or_None) after bold/reverse/dim/conceal."""
    fg = st.fg
    if st.bold and bold_mode in ("bright", "both") and st.fg_idx is not None:
        fg = pal[90 + st.fg_idx]                 # bold brightens base ANSI colors
    bg = st.bg
    if st.reverse:
        fg, bg = (bg if bg is not None else theme_bg), fg
    if st.conceal:
        fg = bg if bg is not None else theme_bg
    if st.dim:
        fg = _blend(fg, bg if bg is not None else theme_bg, 0.5)
    return fg, bg


def _aa_circle(img, x, y, dia, color, ss=4):
    """Paste an anti-aliased filled circle (supersampled x4, LANCZOS-downscaled)."""
    big = Image.new("RGBA", (dia * ss, dia * ss), (0, 0, 0, 0))
    ImageDraw.Draw(big).ellipse([0, 0, dia * ss - 1, dia * ss - 1], fill=color)
    small = big.resize((dia, dia), Image.LANCZOS)
    img.paste(small, (x, y), small)


def _draw(img, lines, fonts, char_w, lh, theme_bg, bold_mode, pal=PAL, dots=True):
    d = ImageDraw.Draw(img)
    if dots:
        for i, col in enumerate([(255, 95, 86), (255, 189, 46), (39, 201, 63)]):
            _aa_circle(img, PAD + i * 20, PAD // 2, 13, col)
    y = PAD + lh
    for ln in lines:
        x = PAD
        for text, st in ln:
            fg, bg = _effective(st, theme_bg, bold_mode, pal)
            w = char_w * len(text)
            if bg is not None and bg != theme_bg:
                d.rectangle([x, y - 2, x + w, y + lh - 2], fill=bg)
            weight_bold = st.bold and bold_mode in ("weight", "both")
            d.text((x, y), text, font=fonts[(weight_bold, st.italic)], fill=fg)
            if st.underline:
                d.line([x, y + lh - 4, x + w, y + lh - 4], fill=fg, width=1)
            if st.strike:
                d.line([x, y + lh // 2, x + w, y + lh // 2], fill=fg, width=1)
            x += w
        y += lh


def render_png(lines, out, size, theme, bold_mode="weight", dots=True):
    c = resolve_theme(theme)
    fonts = _font_variants(size)
    lh = size + 5
    char_w = ImageDraw.Draw(Image.new("RGB", (1, 1))).textlength("M", font=fonts[(False, False)]) or size * 0.6
    img = _canvas(lines, char_w, lh, c["bg"])
    _draw(img, lines, fonts, char_w, lh, c["bg"], bold_mode, c["pal"], dots)
    img.save(out)
    return img.size


def _is_command(line):
    """A prompt+command line: plain text has one '@', a '$ ', no leading space."""
    plain = "".join(t for t, _ in line)
    return "$ " in plain and not plain.startswith(" ") \
        and plain.split("$ ", 1)[0].count("@") == 1


def _reveal_points(lines):
    """Frame endpoints: reveal each command, then its whole output block at once."""
    cmd_idx = [i for i, ln in enumerate(lines) if _is_command(ln)]
    if not cmd_idx:
        return [len(lines)]
    pts = []
    for j, i in enumerate(cmd_idx):
        pts.append(i + 1)                                   # command visible
        out_end = cmd_idx[j + 1] if j + 1 < len(cmd_idx) else len(lines)
        if out_end > i + 1:
            pts.append(out_end)                             # + all its output
    return sorted(set(pts))


def render_gif(lines, out, size, theme, delay, bold_mode="weight", dots=True):
    c = resolve_theme(theme)
    fonts = _font_variants(size)
    lh = size + 5
    char_w = ImageDraw.Draw(Image.new("RGB", (1, 1))).textlength("M", font=fonts[(False, False)]) or size * 0.6
    base = _canvas(lines, char_w, lh, c["bg"])
    frames, durations = [], []
    for k in _reveal_points(lines):
        f = base.copy()
        _draw(f, lines[:k], fonts, char_w, lh, c["bg"], bold_mode, c["pal"], dots)
        frames.append(f.convert("P", palette=Image.ADAPTIVE))
        durations.append(int(delay * 1000))
    durations[-1] = 2500  # hold final frame
    frames[0].save(out, save_all=True, append_images=frames[1:],
                   duration=durations, loop=0, optimize=True)
    return base.size


def main():
    ap = argparse.ArgumentParser(description="Render terminal .txt (ANSI) to PNG/GIF")
    ap.add_argument("input", help="input .txt, or - for stdin")
    ap.add_argument("-o", "--output", help="output file (default: <input>.png/.gif)")
    ap.add_argument("--gif", action="store_true", help="animated GIF (command, pause, then output)")
    ap.add_argument("--delay", type=float, default=0.7, help="GIF: seconds between a command and its output")
    ap.add_argument("--size", type=int, default=15, help="font size (default 15)")
    ap.add_argument("--light", action="store_true", help="light theme")
    ap.add_argument("--terminal", choices=THEME_NAMES, metavar="NAME",
                    help="terminal palette to reproduce: " + ", ".join(THEME_NAMES))
    ap.add_argument("--palette", metavar="FILE",
                    help="import a real terminal config (Windows Terminal .json, iTerm "
                         ".itermcolors, Kitty .conf, or Xresources)")
    ap.add_argument("--bold-mode", choices=("weight", "bright", "both"), default="weight",
                    help="how bold renders: weight (bold font), bright (brighten base colors), or both")
    ap.add_argument("--no-dots", dest="dots", action="store_false",
                    help="hide the top-left window dots")
    a = ap.parse_args()

    if a.input == "-":
        text, stem = sys.stdin.read(), "out"
    else:
        with open(a.input, encoding="utf-8", errors="replace") as f:
            text = f.read()
        stem = a.input.rsplit(".", 1)[0]

    if a.palette:
        th = load_palette(a.palette)
    else:
        th = resolve_theme(a.terminal or ("light" if a.light else "dark"))
        if uses_indexed_color(text):
            print("hint: output uses palette-indexed colors, whose exact look depends on the "
                  "terminal. Pass --terminal <name> / --palette <file>, or capture in truecolor "
                  "(COLORTERM=truecolor) for a palette-independent, exact result.", file=sys.stderr)
    lines = parse_ansi(text.rstrip("\n"), th["fg"], th["pal"])
    if a.gif:
        out = a.output or stem + ".gif"
        size = render_gif(lines, out, a.size, th, a.delay, a.bold_mode, a.dots)
    else:
        out = a.output or stem + ".png"
        size = render_png(lines, out, a.size, th, a.bold_mode, a.dots)
    print(f"wrote {out} {size}")


def _selfcheck():
    import os, tempfile
    df = THEMES["dark"]["fg"]
    # ANSI parsing: green then reset (segments carry a Style)
    ln = parse_ansi("\x1b[32mgreen\x1b[0m plain", df)
    assert ln[0][0][0] == "green" and ln[0][0][1].fg == PAL[32] and ln[0][1][1].fg == df, ln
    # bold: color stays base, bold flag set (bold-mode decides brightening at render)
    ln = parse_ansi("\x1b[1;31mbold\x1b[0m", df)
    assert ln[0][0][1].fg == PAL[31] and ln[0][0][1].bold and ln[0][0][1].fg_idx == 1, ln
    # 256-color cube + truecolor
    assert xterm256(196) == (255, 0, 0), xterm256(196)
    assert parse_ansi("\x1b[38;5;196mx\x1b[0m", df)[0][0][1].fg == (255, 0, 0)
    assert parse_ansi("\x1b[38;2;10;20;30mx\x1b[0m", df)[0][0][1].fg == (10, 20, 30)
    # background color is now captured, not discarded
    st = parse_ansi("\x1b[41mx\x1b[0m", df)[0][0][1]
    assert st.bg == PAL[31] and st.fg == df, st
    st = parse_ansi("\x1b[48;5;21;38;2;1;2;3mx\x1b[0m", df)[0][0][1]
    assert st.fg == (1, 2, 3) and st.bg == xterm256(21), st
    # attributes
    assert parse_ansi("\x1b[7mx\x1b[0m", df)[0][0][1].reverse
    assert parse_ansi("\x1b[4mx\x1b[0m", df)[0][0][1].underline
    assert parse_ansi("\x1b[2mx\x1b[0m", df)[0][0][1].dim
    assert parse_ansi("\x1b[3mx\x1b[0m", df)[0][0][1].italic
    # colon-form SGR (libvte/tmux): fg + bg
    assert parse_ansi("\x1b[38:5:196mx\x1b[0m", df)[0][0][1].fg == (255, 0, 0)
    assert parse_ansi("\x1b[38:2::200:100:50mx\x1b[0m", df)[0][0][1].fg == (200, 100, 50)
    assert parse_ansi("\x1b[48:2:0:1:2:3mx\x1b[0m", df)[0][0][1].bg == (1, 2, 3)
    # reverse resolves to swapped fg/bg
    st = parse_ansi("\x1b[31;7mx\x1b[0m", df)[0][0][1]
    fg, bg = _effective(st, (0, 0, 0), "weight")
    assert fg == (0, 0, 0) and bg == PAL[31], (fg, bg)
    # bold-mode bright brightens a base color; weight does not
    st = parse_ansi("\x1b[1;31mx\x1b[0m", df)[0][0][1]
    assert _effective(st, df, "bright")[0] == PAL[91]
    assert _effective(st, df, "weight")[0] == PAL[31]
    # named terminal palette: base colors and default fg/bg follow the palette
    drac = resolve_theme("dracula")
    assert drac["bg"] == _hex("282A36") and drac["pal"][31] == _hex("FF5555")
    st = parse_ansi("\x1b[31mx\x1b[0m", drac["fg"], drac["pal"])[0][0][1]
    assert st.fg == _hex("FF5555"), st
    assert xterm256(1, drac["pal"]) == _hex("FF5555")  # 256 index 1 follows palette too
    # import real terminal configs (chantier 4)
    wt = _parse_palette('{"foreground":"#AABBCC","background":"#101112","black":"#000000",'
                        '"red":"#FF0000","green":"#00FF00","yellow":"#FFFF00","blue":"#0000FF",'
                        '"purple":"#FF00FF","cyan":"#00FFFF","white":"#FFFFFF","brightBlack":"#111111",'
                        '"brightRed":"#FF1111","brightGreen":"#11FF11","brightYellow":"#FFFF11",'
                        '"brightBlue":"#1111FF","brightPurple":"#FF11FF","brightCyan":"#11FFFF",'
                        '"brightWhite":"#EEEEEE"}', "scheme.json")
    assert wt["pal"][31] == (255, 0, 0) and wt["fg"] == (170, 187, 204) and wt["bg"] == (16, 17, 18)
    xr = _parse_palette("*.color0: #000000\n*.color1: #ff0000\n"
                        + "".join(f"*.color{i}: #010101\n" for i in range(2, 16))
                        + "*.foreground: #cccccc\n*.background: #222222\n")
    assert xr["pal"][31] == (255, 0, 0) and xr["bg"] == (34, 34, 34)
    kt = _parse_palette("color0 #000000\ncolor1 #ff0000\n"
                        + "".join(f"color{i} #020202\n" for i in range(2, 16))
                        + "foreground #dddddd\nbackground #010203\n")
    assert kt["pal"][31] == (255, 0, 0) and kt["bg"] == (1, 2, 3)
    # indexed-color detection (chantier 5): base + 256 index<16 count; cube/truecolor don't
    assert uses_indexed_color("\x1b[31mx\x1b[0m")
    assert uses_indexed_color("\x1b[38;5;9mx") and uses_indexed_color("\x1b[38:5:9mx")
    assert not uses_indexed_color("\x1b[38;2;1;2;3mx")
    assert not uses_indexed_color("\x1b[38;5;200mx") and not uses_indexed_color("plain")
    # non-SGR escapes are stripped, not rendered as text
    ln = parse_ansi("\x1b]0;my title\x07\x1b[2Jkept\x1b[Kmore", df)
    assert "".join(t for t, _ in ln[0]) == "keptmore", ln
    # bare reset \x1b[m
    ln = parse_ansi("\x1b[31mred\x1b[mplain", df)
    assert ln[0][0][1].fg == PAL[31] and ln[0][1][1].fg == df, ln
    # newlines split lines
    assert len(parse_ansi("a\nb\nc", df)) == 3
    # GIF grouping: 2 commands -> command frame + output frame each
    grp = parse_ansi("u@h:~$ cmd1\nout1\nout2\nu@h:~$ cmd2\nout3", df)
    assert _reveal_points(grp) == [1, 3, 4, 5], _reveal_points(grp)
    tmp = os.path.join(tempfile.gettempdir(), "_t2p")
    render_png(parse_ansi("pentest@t:~$ \x1b[1;36mip a\x1b[0m \x1b[41;4mX\x1b[0m", df), tmp + ".png", 15, "dark", "both")
    render_gif(parse_ansi("l1\nl2\nl3", df), tmp + ".gif", 15, "dark", 0.3)
    assert os.path.getsize(tmp + ".png") > 0 and os.path.getsize(tmp + ".gif") > 0
    os.remove(tmp + ".png"); os.remove(tmp + ".gif")
    print("selfcheck OK")


if __name__ == "__main__":
    if len(sys.argv) == 2 and sys.argv[1] == "--selfcheck":
        _selfcheck()
    else:
        main()
