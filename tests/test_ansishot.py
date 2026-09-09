"""Tests for ansishot core (ANSI parsing, palette, attributes, GIF grouping, rendering)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from ansishot import (PAL, THEMES, parse_ansi, xterm256, _reveal_points,
                      _effective, render_png, render_gif)

DF = THEMES["dark"]["fg"]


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
