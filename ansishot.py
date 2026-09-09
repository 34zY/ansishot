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


def load_font(size):
    for p in FONT_CANDIDATES:
        try:
            return ImageFont.truetype(p, size)
        except OSError:
            continue
    return ImageFont.load_default()


def xterm256(n):
    """Map an xterm 256-color index to an (r, g, b) tuple."""
    if n < 16:                                  # 0-7 normal (30-37), 8-15 bright (90-97)
        return PAL[(30 if n < 8 else 90) + (n % 8)]
    if n <= 231:                                # 6x6x6 color cube
        n -= 16
        steps = (0, 95, 135, 175, 215, 255)
        return steps[n // 36], steps[(n % 36) // 6], steps[n % 6]
    c = 8 + (n - 232) * 10                       # grayscale ramp
    return c, c, c


def _sgr_simple(c, fg, bold, default_fg):
    """Apply a single non-extended SGR code, return (fg, bold)."""
    if c == 0:
        return default_fg, False
    if c == 1:
        return fg, True
    if c == 22:
        return fg, False
    if c == 39:
        return default_fg, bold
    if 30 <= c <= 37:
        return (PAL[c + 60] if bold else PAL[c]), bold  # bold -> bright variant
    if 90 <= c <= 97:
        return PAL[c], bold
    return fg, bold


def _sgr_colon(tok, fg, bold, default_fg):
    """Apply a colon-form SGR token, e.g. '38:5:196' or '38:2::200:100:50'."""
    sub = tok.split(":")
    try:
        if sub[0] == "38" and len(sub) >= 3:
            if sub[1] == "5":
                return xterm256(int(sub[2])), bold
            if sub[1] == "2":
                nums = [int(x) for x in sub[2:] if x != ""]  # colorspace field optional
                if len(nums) >= 3:
                    return tuple(nums[-3:]), bold
        elif sub[0] not in ("38", "48"):        # e.g. underline '4:3' -> simple code
            return _sgr_simple(int(sub[0]), fg, bold, default_fg)
    except ValueError:
        pass
    return fg, bold                              # 48 (bg) and malformed: ignore


def _apply_sgr(params, fg, bold, default_fg):
    """Update (fg, bold) from an SGR parameter string (';' and ':' forms, 16/256/truecolor)."""
    tokens = params.split(";") if params else ["0"]
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if ":" in tok:                           # self-contained colon-form token
            fg, bold = _sgr_colon(tok, fg, bold, default_fg)
            i += 1
            continue
        try:
            c = int(tok) if tok else 0
        except ValueError:
            i += 1
            continue
        if c == 38 and i + 1 < len(tokens):      # ';'-form extended foreground
            if tokens[i + 1] == "5" and i + 2 < len(tokens):
                fg = xterm256(int(tokens[i + 2])); i += 3; continue
            if tokens[i + 1] == "2" and i + 4 < len(tokens):
                fg = (int(tokens[i + 2]), int(tokens[i + 3]), int(tokens[i + 4])); i += 5; continue
        elif c == 48 and i + 1 < len(tokens):    # ';'-form extended background: consume, ignore
            i += 3 if tokens[i + 1] == "5" else 5 if tokens[i + 1] == "2" else 1
            continue
        fg, bold = _sgr_simple(c, fg, bold, default_fg)
        i += 1
    return fg, bold


def parse_ansi(text, default_fg):
    """Return list of lines; each line = list of (text, (r,g,b)) segments."""
    text = text.replace("\r", "")
    lines, cur, fg, bold, pos = [], [], default_fg, False, 0
    for m in ANSI.finditer(text):
        chunk = text[pos:m.start()]
        pos = m.end()
        parts = chunk.split("\n")
        for i, part in enumerate(parts):
            if part:
                cur.append((part, fg))
            if i < len(parts) - 1:
                lines.append(cur)
                cur = []
        sgr = m.group("sgr")
        if sgr is not None:                      # SGR: apply; any other escape is stripped
            fg, bold = _apply_sgr(sgr, fg, bold, default_fg)
    tail = text[pos:].split("\n")
    for i, part in enumerate(tail):
        if part:
            cur.append((part, fg))
        if i < len(tail) - 1:
            lines.append(cur)
            cur = []
    lines.append(cur)
    return lines


def _canvas(lines, font, char_w, lh, bg):
    maxlen = max((sum(len(t) for t, _ in ln) for ln in lines), default=40)
    W = int(PAD * 2 + char_w * max(maxlen, 30))
    H = PAD * 2 + lh * (len(lines) + 2)
    return Image.new("RGB", (W, H), bg)


def _draw(img, lines, font, char_w, lh):
    d = ImageDraw.Draw(img)
    for i, dot in enumerate([(255, 95, 86), (255, 189, 46), (39, 201, 63)]):
        d.ellipse([PAD + i * 20, PAD // 2, PAD + i * 20 + 12, PAD // 2 + 12], fill=dot)
    y = PAD + lh
    for ln in lines:
        x = PAD
        for text, color in ln:
            d.text((x, y), text, font=font, fill=color)
            x += char_w * len(text)
        y += lh


def render_png(lines, out, size, theme):
    c = THEMES[theme]
    font = load_font(size)
    lh = size + 5
    char_w = ImageDraw.Draw(Image.new("RGB", (1, 1))).textlength("M", font=font) or size * 0.6
    img = _canvas(lines, font, char_w, lh, c["bg"])
    _draw(img, lines, font, char_w, lh)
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


def render_gif(lines, out, size, theme, delay):
    c = THEMES[theme]
    font = load_font(size)
    lh = size + 5
    char_w = ImageDraw.Draw(Image.new("RGB", (1, 1))).textlength("M", font=font) or size * 0.6
    base = _canvas(lines, font, char_w, lh, c["bg"])
    frames, durations = [], []
    for k in _reveal_points(lines):
        f = base.copy()
        _draw(f, lines[:k], font, char_w, lh)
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
    a = ap.parse_args()

    if a.input == "-":
        text, stem = sys.stdin.read(), "out"
    else:
        with open(a.input, encoding="utf-8", errors="replace") as f:
            text = f.read()
        stem = a.input.rsplit(".", 1)[0]

    theme = "light" if a.light else "dark"
    lines = parse_ansi(text.rstrip("\n"), THEMES[theme]["fg"])
    if a.gif:
        out = a.output or stem + ".gif"
        size = render_gif(lines, out, a.size, theme, a.delay)
    else:
        out = a.output or stem + ".png"
        size = render_png(lines, out, a.size, theme)
    print(f"wrote {out} {size}")


def _selfcheck():
    import os, tempfile
    df = THEMES["dark"]["fg"]
    # ANSI parsing: green then reset
    ln = parse_ansi("\x1b[32mgreen\x1b[0m plain", df)
    assert ln[0][0] == ("green", PAL[32]) and ln[0][1][1] == df, ln
    # bold red -> bright red
    ln = parse_ansi("\x1b[1;31mbold\x1b[0m", df)
    assert ln[0][0][1] == PAL[91], ln
    # 256-color cube + truecolor
    assert xterm256(196) == (255, 0, 0), xterm256(196)
    ln = parse_ansi("\x1b[38;5;196mred256\x1b[0m", df)
    assert ln[0][0][1] == (255, 0, 0), ln
    ln = parse_ansi("\x1b[38;2;10;20;30mtrue\x1b[0m", df)
    assert ln[0][0][1] == (10, 20, 30), ln
    # background codes are consumed, not mistaken for fg
    ln = parse_ansi("\x1b[48;5;21;38;2;1;2;3mx\x1b[0m", df)
    assert ln[0][0][1] == (1, 2, 3), ln
    # colon-form SGR (libvte/tmux): 256 and truecolor, with/without colorspace field
    assert parse_ansi("\x1b[38:5:196mx\x1b[0m", df)[0][0][1] == (255, 0, 0)
    assert parse_ansi("\x1b[38:2::200:100:50mx\x1b[0m", df)[0][0][1] == (200, 100, 50)
    assert parse_ansi("\x1b[38:2:0:1:2:3mx\x1b[0m", df)[0][0][1] == (1, 2, 3)
    # non-SGR escapes are stripped, not rendered as text
    ln = parse_ansi("\x1b]0;my title\x07\x1b[2Jkept\x1b[Kmore", df)
    assert "".join(t for t, _ in ln[0]) == "keptmore", ln
    # bare reset \x1b[m
    ln = parse_ansi("\x1b[31mred\x1b[mplain", df)
    assert ln[0][0][1] == PAL[31] and ln[0][1][1] == df, ln
    # newlines split lines
    ln = parse_ansi("a\nb\nc", df)
    assert len(ln) == 3, ln
    # GIF grouping: 2 commands -> command frame + output frame each
    grp = parse_ansi("u@h:~$ cmd1\nout1\nout2\nu@h:~$ cmd2\nout3", df)
    assert _reveal_points(grp) == [1, 3, 4, 5], _reveal_points(grp)
    tmp = os.path.join(tempfile.gettempdir(), "_t2p")
    render_png(parse_ansi("pentest@t:~$ \x1b[36mip a\x1b[0m", df), tmp + ".png", 15, "dark")
    render_gif(parse_ansi("l1\nl2\nl3", df), tmp + ".gif", 15, "dark", 0.3)
    assert os.path.getsize(tmp + ".png") > 0 and os.path.getsize(tmp + ".gif") > 0
    os.remove(tmp + ".png"); os.remove(tmp + ".gif")
    print("selfcheck OK")


if __name__ == "__main__":
    if len(sys.argv) == 2 and sys.argv[1] == "--selfcheck":
        _selfcheck()
    else:
        main()
