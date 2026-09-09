"""Tests for ansishot core (ANSI parsing, palette, attributes, GIF grouping, rendering)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from ansishot import (PAL, THEMES, PALETTES, parse_ansi, xterm256, _reveal_points,
                      _effective, resolve_theme, _parse_palette, uses_indexed_color,
                      render_png, render_gif)

DF = THEMES["dark"]["fg"]

_WT = ('{"foreground":"#AABBCC","background":"#101112","black":"#000000","red":"#FF0000",'
       '"green":"#00FF00","yellow":"#FFFF00","blue":"#0000FF","purple":"#FF00FF","cyan":"#00FFFF",'
       '"white":"#FFFFFF","brightBlack":"#111111","brightRed":"#FF1111","brightGreen":"#11FF11",'
       '"brightYellow":"#FFFF11","brightBlue":"#1111FF","brightPurple":"#FF11FF",'
       '"brightCyan":"#11FFFF","brightWhite":"#EEEEEE"}')

_ITERM = """<?xml version="1.0"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>Ansi 1 Color</key><dict>
<key>Red Component</key><real>1.0</real>
<key>Green Component</key><real>0.0</real>
<key>Blue Component</key><real>0.0</real></dict>
%s</dict></plist>""" % "".join(
    f"<key>Ansi {i} Color</key><dict><key>Red Component</key><real>0.0</real>"
    f"<key>Green Component</key><real>0.0</real><key>Blue Component</key><real>0.0</real></dict>"
    for i in list(range(0, 1)) + list(range(2, 16)))


def _style(s):
    """First segment's Style for a single-segment sample."""
    return parse_ansi(s, DF)[0][0][1]


def test_ansi_16_and_reset():
    ln = parse_ansi("\x1b[32mgreen\x1b[0m plain", DF)
    assert ln[0][0][0] == "green" and ln[0][0][1].fg == PAL[32]
    assert ln[0][1][1].fg == DF  # after reset -> default fg


def test_bold_keeps_base_color_and_flag():
    # bold no longer brightens at parse time; render decides via bold-mode
    st = _style("\x1b[1;31mbold\x1b[0m")
    assert st.fg == PAL[31] and st.bold and st.fg_idx == 1


def test_xterm256_cube_and_gray():
    assert xterm256(196) == (255, 0, 0)
    assert xterm256(15) == PAL[97]
    r = xterm256(244)
    assert r[0] == r[1] == r[2]


def test_256_and_truecolor_parse():
    assert _style("\x1b[38;5;196mx\x1b[0m").fg == (255, 0, 0)
    assert _style("\x1b[38;2;10;20;30mx\x1b[0m").fg == (10, 20, 30)


def test_background_captured():
    assert _style("\x1b[41mx\x1b[0m").bg == PAL[31]
    st = _style("\x1b[48;5;21;38;2;1;2;3mx\x1b[0m")
    assert st.fg == (1, 2, 3) and st.bg == xterm256(21)
    assert _style("\x1b[100mx\x1b[0m").bg == PAL[90]  # bright bg


def test_attributes():
    assert _style("\x1b[7mx\x1b[0m").reverse
    assert _style("\x1b[4mx\x1b[0m").underline
    assert _style("\x1b[2mx\x1b[0m").dim
    assert _style("\x1b[3mx\x1b[0m").italic
    assert _style("\x1b[9mx\x1b[0m").strike
    # 24 turns underline back off
    assert not _style("\x1b[4;24mx\x1b[0m").underline


def test_colon_form_sgr_fg_and_bg():
    assert _style("\x1b[38:5:196mx\x1b[0m").fg == (255, 0, 0)
    assert _style("\x1b[38:2::200:100:50mx\x1b[0m").fg == (200, 100, 50)
    assert _style("\x1b[48:2:0:1:2:3mx\x1b[0m").bg == (1, 2, 3)


def test_effective_reverse_swaps():
    st = _style("\x1b[31;7mx\x1b[0m")
    fg, bg = _effective(st, (0, 0, 0), "weight")
    assert fg == (0, 0, 0) and bg == PAL[31]


def test_effective_bold_mode():
    st = _style("\x1b[1;31mx\x1b[0m")
    assert _effective(st, DF, "bright")[0] == PAL[91]   # brightened
    assert _effective(st, DF, "weight")[0] == PAL[31]   # unchanged


def test_named_palette_changes_colors():
    drac = resolve_theme("dracula")
    assert drac["pal"][31] == PALETTES["dracula"]["pal"][31]
    st = parse_ansi("\x1b[31mx\x1b[0m", drac["fg"], drac["pal"])[0][0][1]
    assert st.fg == drac["pal"][31]
    assert xterm256(1, drac["pal"]) == drac["pal"][31]


def test_import_windows_terminal():
    th = _parse_palette(_WT, "scheme.json")
    assert th["pal"][31] == (255, 0, 0)      # red
    assert th["pal"][35] == (255, 0, 255)    # purple -> index 5
    assert th["fg"] == (170, 187, 204) and th["bg"] == (16, 17, 18)


def test_import_iterm():
    th = _parse_palette(_ITERM, "theme.itermcolors")
    assert th["pal"][31] == (255, 0, 0)      # Ansi 1 Color -> red


def test_import_xresources():
    raw = ("*.color0: #000000\n*.color1: #ff0000\n"
           + "".join(f"*.color{i}: #010101\n" for i in range(2, 16))
           + "*.foreground: #cccccc\n*.background: #222222\n")
    th = _parse_palette(raw)
    assert th["pal"][31] == (255, 0, 0) and th["bg"] == (34, 34, 34)


def test_import_kitty():
    raw = ("color0 #000000\ncolor1 #ff0000\n"
           + "".join(f"color{i} #020202\n" for i in range(2, 16))
           + "foreground #dddddd\nbackground #010203\n")
    th = _parse_palette(raw)
    assert th["pal"][31] == (255, 0, 0) and th["bg"] == (1, 2, 3)


def test_uses_indexed_color():
    assert uses_indexed_color("\x1b[31mx\x1b[0m")          # base 16
    assert uses_indexed_color("\x1b[42mx\x1b[0m")          # base bg
    assert uses_indexed_color("\x1b[38;5;9mx")             # 256 index < 16
    assert uses_indexed_color("\x1b[38:5:9mx")             # colon form
    assert not uses_indexed_color("\x1b[38;2;1;2;3mx")     # truecolor
    assert not uses_indexed_color("\x1b[38;5;200mx")       # 256 cube
    assert not uses_indexed_color("plain text")


def test_non_sgr_escapes_stripped():
    ln = parse_ansi("\x1b]0;title\x07\x1b[2Jkept\x1b[Kmore", DF)
    assert "".join(t for t, _ in ln[0]) == "keptmore"


def test_bare_reset():
    ln = parse_ansi("\x1b[31mred\x1b[mplain", DF)
    assert ln[0][0][1].fg == PAL[31] and ln[0][1][1].fg == DF


def test_malformed_sgr_does_not_crash():
    assert parse_ansi("\x1b[;;mx", DF)[0][0][0] == "x"


def test_newlines_split_lines():
    assert len(parse_ansi("a\nb\nc", DF)) == 3


def test_gif_grouping_by_command():
    lines = parse_ansi("u@h:~$ cmd1\nout1\nout2\nu@h:~$ cmd2\nout3", DF)
    assert _reveal_points(lines) == [1, 3, 4, 5]


def test_gif_grouping_no_command_single_frame():
    assert _reveal_points(parse_ansi("just\ntext\nlines", DF)) == [3]


def test_render_png_and_gif_produce_files(tmp_path):
    lines = parse_ansi("pentest@t:~$ ip a\n\x1b[1;36minet\x1b[0m \x1b[41;4;7mX\x1b[0m", DF)
    p, g = tmp_path / "o.png", tmp_path / "o.gif"
    render_png(lines, str(p), 15, "dark", "both")
    render_gif(lines, str(g), 15, "dark", 0.3)
    assert p.stat().st_size > 0 and g.stat().st_size > 0


def test_dots_optional(tmp_path):
    from PIL import Image
    from ansishot import PAD
    lines = parse_ansi("hello", DF)
    on, off = tmp_path / "on.png", tmp_path / "off.png"
    render_png(lines, str(on), 15, "dark", "weight", dots=True)
    render_png(lines, str(off), 15, "dark", "weight", dots=False)
    a = Image.open(on).convert("RGB").getpixel((PAD + 6, PAD // 2 + 6))
    b = Image.open(off).convert("RGB").getpixel((PAD + 6, PAD // 2 + 6))
    assert a != b  # dot present vs absent at the first circle's center


def test_pixel_fidelity_truecolor_background(tmp_path):
    from PIL import Image
    from ansishot import PAD
    size = 16
    lines = parse_ansi("\x1b[48;2;10;120;200m          \x1b[0m", DF)  # spaces on a truecolor bg
    p = tmp_path / "bg.png"
    render_png(lines, str(p), size, "dark")
    im = Image.open(p).convert("RGB")
    lh = size + 5
    px = im.getpixel((PAD + 20, PAD + lh + lh // 2))  # inside the first line's bg rect
    assert px == (10, 120, 200), px
