"""Render the public street network around settlement 31 on the archived board."""

import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from study import H, load_case

HERE = Path(__file__).resolve().parent
INK = "#18343c"
MUTED = "#4e696a"
BLUE = "#176487"
ORANGE = "#aa4b1e"
GREY = "#c9d5d1"


def main():
    row = load_case()
    (driver, _, _), _ = H["capture"](row)
    view = driver.view
    assert view.board.edges[39] == (30, 31) and view.board.edges[41] == (11, 32)
    img = Image.new("RGB", (1100, 540), "#f6f8f6")
    draw = ImageDraw.Draw(img)

    def label(loc, words, n, color=INK, anchor=None):
        draw.text(loc, words, font=ImageFont.load_default(size=n), fill=color, anchor=anchor)

    label((38, 23), "How a road choice changed the race for site 31", 31)
    label(
        (40, 67),
        "Same board, hands, dice and stolen wood. Seat 3 chose different resources from Year of Plenty.",
        18,
        MUTED,
    )
    for panel, edge in enumerate((7, 39)):
        x0 = 37 + panel * 538
        draw.rounded_rectangle(
            [x0, 106, x0 + 489, 440], radius=13, fill="#ffffff", outline="#cfdbd7", width=2
        )
        label((x0 + 18, 120), f"Focal seat 1 bought road {edge}", 22)
        label(
            (x0 + 18, 153),
            "Rival requested two sheep."
            if edge == 7
            else "Rival requested one wood and one sheep.",
            17,
            MUTED,
        )
        # Apply the archived lattice's equilateral-hex metric and crop to this region.
        canvas = Image.new("RGB", (452, 202), "#f5f8f7")
        d = ImageDraw.Draw(canvas)

        def xy(i):
            x, y = view.board.vertices[i]
            return (round(225 + (x - 2) * math.sqrt(3) * 58), round(83 + (7 - y) * 58))

        for e, (a, b) in enumerate(view.board.edges):
            c = GREY
            w = 3
            if e == 41:
                c, w = ORANGE, 8
            if e == edge:
                c, w = BLUE, 8
            d.line((xy(a), xy(b)), fill=c, width=w)
        for i in (30, 31, 32):
            x, y = xy(i)
            c = BLUE if i != 32 else ORANGE
            fill = c if i == 32 and edge == 39 else "#fff"
            d.ellipse([x - 16, y - 16, x + 16, y + 16], fill=fill, outline=c, width=3)
            d.text(
                (x, y),
                str(i),
                fill="white" if fill == c else c,
                font=ImageFont.load_default(size=17),
                anchor="mm",
            )
        d.text(
            (xy(30)[0], xy(30)[1] + 22),
            "remembered",
            fill=BLUE,
            font=ImageFont.load_default(size=14),
            anchor="mt",
        )
        d.text(
            (xy(31)[0], xy(31)[1] + 20),
            "proposed",
            fill=BLUE,
            font=ImageFont.load_default(size=14),
            anchor="mt",
        )
        d.text(
            (xy(32)[0], xy(32)[1] + 22),
            "open" if edge == 7 else "settled on turn 45",
            fill=ORANGE,
            font=ImageFont.load_default(size=14),
            anchor="mt",
        )
        img.paste(canvas, (x0 + 18, 181))
        label(
            (x0 + 18, 397),
            "Road 7 was elsewhere on the board."
            if edge == 7
            else "Road 39 joined two incompatible settlement sites.",
            17,
        )
    draw.line((42, 479, 75, 479), fill=BLUE, width=6)
    label((85, 467), "Focal road or destination", 17)
    draw.line((346, 479, 379, 479), fill=ORANGE, width=6)
    label((389, 467), "Rival road 41 and potential block", 17)
    label(
        (42, 506),
        "A building at 30 or 32 closes 31 under the settlement distance rule. The lines show actual board adjacency.",
        16,
        MUTED,
    )
    img.save(HERE / "site31.png")


if __name__ == "__main__":
    main()
