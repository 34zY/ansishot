"""Tests for ansishot core (ANSI parsing, palette, GIF grouping, rendering)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from ansishot import PAL, THEMES, parse_ansi, xterm256, _reveal_points, render_png, render_gif

DF = THEMES["dark"]["fg"]


def test_ansi_16_and_reset():
    ln = parse_ansi("\x1b[32mgreen\x1b[0m plain", DF)
    assert ln[0][0] == ("green", PAL[32])
    assert ln[0][1][1] == DF  # after reset -> default fg


def test_bold_maps_to_bright():
    ln = parse_ansi("\x1b[1;31mbold\x1b[0m", DF)
    assert ln[0][0][1] == PAL[91]


def test_xterm256_cube_and_gray():
    assert xterm256(196) == (255, 0, 0)      # cube corner
    assert xterm256(15) == PAL[97]           # bright white (base 16)
    r = xterm256(244)                         # grayscale ramp
    assert r[0] == r[1] == r[2]


def test_256_and_truecolor_parse():
    assert parse_ansi("\x1b[38;5;196mx\x1b[0m", DF)[0][0][1] == (255, 0, 0)
    assert parse_ansi("\x1b[38;2;10;20;30mx\x1b[0m", DF)[0][0][1] == (10, 20, 30)


def test_background_codes_consumed_not_foreground():
    ln = parse_ansi("\x1b[48;5;21;38;2;1;2;3mx\x1b[0m", DF)
    assert ln[0][0][1] == (1, 2, 3)          # bg ignored, fg still truecolor


def test_colon_form_sgr():
    # libvte/tmux emit colon-delimited SGR
    assert parse_ansi("\x1b[38:5:196mx\x1b[0m", DF)[0][0][1] == (255, 0, 0)
    assert parse_ansi("\x1b[38:2::200:100:50mx\x1b[0m", DF)[0][0][1] == (200, 100, 50)
    assert parse_ansi("\x1b[38:2:0:1:2:3mx\x1b[0m", DF)[0][0][1] == (1, 2, 3)  # colorspace field present


def test_non_sgr_escapes_stripped():
    # OSC title, erase-screen (2J), erase-line (K) must not appear as text
    ln = parse_ansi("\x1b]0;title\x07\x1b[2Jkept\x1b[Kmore", DF)
    assert "".join(t for t, _ in ln[0]) == "keptmore"


def test_bare_reset():
    ln = parse_ansi("\x1b[31mred\x1b[mplain", DF)
    assert ln[0][0][1] == PAL[31] and ln[0][1][1] == DF


def test_malformed_sgr_does_not_crash():
    # garbage params should be skipped, not raise
    assert parse_ansi("\x1b[;;mx", DF)[0][0][0] == "x"


def test_newlines_split_lines():
    assert len(parse_ansi("a\nb\nc", DF)) == 3


def test_gif_grouping_by_command():
    lines = parse_ansi("u@h:~$ cmd1\nout1\nout2\nu@h:~$ cmd2\nout3", DF)
    # command visible (1), + its output block (3), command2 (4), + output (5)
    assert _reveal_points(lines) == [1, 3, 4, 5]


def test_gif_grouping_no_command_single_frame():
    assert _reveal_points(parse_ansi("just\ntext\nlines", DF)) == [3]


def test_render_png_and_gif_produce_files(tmp_path):
    lines = parse_ansi("pentest@t:~$ ip a\n\x1b[36minet 10.0.0.1\x1b[0m", DF)
    p = tmp_path / "o.png"
    g = tmp_path / "o.gif"
    render_png(lines, str(p), 15, "dark")
    render_gif(lines, str(g), 15, "dark", 0.3)
    assert p.stat().st_size > 0 and g.stat().st_size > 0
