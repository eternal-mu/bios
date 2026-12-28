# SPDX-License-Identifier: MPL-2.0
"""Reads a line of text back off a picture of the screen, against the same brand font the image draws with (gen_boot.font_bytes)."""
import gen_boot

WIDTH, HEIGHT = 320, 224      # the screen; a core's picture may carry a border round it (Beetle Saturn: 330 by 240)
_FONT = gen_boot.font_bytes()
GLYPHS = {tuple(_FONT[i:i + 8]): chr(0x20 + i // 8) for i in range(0, len(_FONT), 8)}


def read_line(shot, y):
    """The text whose top pixel row is `y` in a (width, height, BGRA) picture, "" for a blank row, None for pixels that are no line of text.
    A line is centred, so its cells start at a multiple of 8 or 4 past one."""
    stride, height, pixels = shot
    left, top = (stride - WIDTH) // 2, (height - HEIGHT) // 2

    def at(x, row):
        i = ((top + row) * stride + left + x) * 4
        return pixels[i:i + 3]

    back = at(0, y)      # the row's own edge: the startup's ground is lit at the top and flat where text goes
    rows = [[at(x, y + r) != back for x in range(WIDTH)] for r in range(8)]
    width = WIDTH
    for start in (0, 4):
        line = []
        for x in range(start, width - 7, 8):
            cell = tuple(sum(0x80 >> c for c in range(8) if rows[r][x + c]) for r in range(8))
            if cell not in GLYPHS:
                break
            line.append(GLYPHS[cell])
        else:
            if not any(rows[r][x] for r in range(8) for x in list(range(start)) + list(range(width - 8 + start, width))):
                return "".join(line).strip()
    return None
