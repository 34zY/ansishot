---
description: Render a terminal .txt (ANSI colors) to PNG or animated GIF
argument-hint: <input.txt> [-o out] [--gif] [--delay 0.7] [--size 15] [--light]
---

Render the terminal output the user named to an image using the bundled script:

```
python "${CLAUDE_PLUGIN_ROOT}/ansishot.py" $ARGUMENTS
```

Then show the produced file to the user.

Notes:
- PNG by default; add `--gif` for an animated GIF (the command appears, then its
  whole output after `--delay` seconds).
- If the output has no color, the capture stripped ANSI. Tell the user to capture
  with `script -qc '<cmd>' out.txt` (or force color: `ip -c=always`, `ls --color=always`).
