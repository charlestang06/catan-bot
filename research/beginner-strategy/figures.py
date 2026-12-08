"""Rebuild the article's vector illustrations and accessible chart tables."""

from collections import Counter
import csv
import math

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon
from matplotlib.ticker import PercentFormatter
import numpy as np

from analysis import BUY, CHANNEL, COST, PERIODS, RES, ROOT, metrics

DEST = ROOT / "website/strategy-figures"
TEAL = "#087568"
CLAY = "#ad5029"
INK = "#192d33"
GRAY = "#65777b"
LIGHT = "#cad7d5"
GRID = "#e2e9e7"
LAND = dict(
    wood="#d3e0d5",
    brick="#f0cbbd",
    sheep="#e3e9cb",
    wheat="#f2e4b7",
    ore="#d6dbe0",
    desert="#f0e7d5",
)
plt.rcParams.update(
    {
        "font.family": ["DejaVu Sans", "Arial", "sans-serif"],
        "font.size": 10,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.spines.left": False,
        "axes.edgecolor": LIGHT,
        "axes.labelcolor": INK,
        "text.color": INK,
        "xtick.color": GRAY,
        "ytick.color": INK,
        "axes.titleweight": "bold",
        "axes.titlelocation": "left",
        "axes.titlesize": 11,
        "xtick.major.size": 0,
        "ytick.major.size": 0,
        "svg.fonttype": "none",
        "svg.hashsalt": "catan-paper",
    }
)


def canvas(n=1, height=3.0, cols=1):
    return plt.subplots(n, cols, figsize=(7.0, height), layout="constrained", squeeze=False)


def save(fig, name):
    fig.savefig(
        DEST / (name + ".svg"), bbox_inches="tight", pad_inches=0.12, metadata={"Date": None}
    )
    # Keep the mobile charts legible at their actual display size. Stack adjacent
    # panels, including the board and its hand or move annotation.
    axes = fig.axes
    nrows, ncols = axes[0].get_subplotspec().get_gridspec().get_geometry()
    if ncols > 1:
        spec = fig.add_gridspec(nrows * ncols, 1)
        seq = (
            sorted(
                axes,
                key=lambda a: (
                    a.get_subplotspec().colspan.start,
                    a.get_subplotspec().rowspan.start,
                ),
            )
            if name == "price"
            else axes
        )
        for i, ax in enumerate(seq):
            ax.set_subplotspec(spec[i, 0])
    heights = {
        "price": 12.4,
        "fill": 6.8,
        "draft": 6.6,
        "opening-board": 6.8,
        "robber-board": 5.2,
        "closing-board": 5.3,
        "channels": 4.9,
        "first": 3.6,
        "paired": 5.1,
        "trade": 3.3,
        "finish": 7.0,
    }
    fig.set_size_inches(4.15, heights.get(name, fig.get_size_inches()[1] + 0.25))
    if name == "price":
        for i, ax in enumerate(seq):
            ax.set_ylabel(
                RES[i % len(RES)].title(),
                rotation=0,
                ha="right",
                va="center",
                labelpad=8,
                color=INK,
                weight="bold",
            )
    for ax in axes:
        ax.tick_params(labelsize=9.5)
        ax.title.set_fontsize(10)
        ax.xaxis.label.set_size(8.4)
        ax.yaxis.label.set_size(8.4)
    mobile = DEST / (name + "-mobile.svg")
    fig.savefig(mobile, bbox_inches="tight", pad_inches=0.10, metadata={"Date": None})
    plt.close(fig)
    for svg in (DEST / (name + ".svg"), mobile):
        lines = svg.read_text().splitlines()
        svg.write_text("\n".join(line.rstrip() for line in lines) + "\n")


def grid(ax, axis="x"):
    ax.set_axisbelow(True)
    ax.grid(axis=axis, color=GRID, linewidth=0.7)


def bars(ax, labels, values, color=TEAL, suffix="", maximum=None):
    y = np.arange(len(labels))
    ax.barh(y, values, height=0.49, color=color)
    ax.set_yticks(y, labels)
    ax.invert_yaxis()
    lim = maximum or max(1, max(values) * 1.21)
    ax.set_xlim(0, lim)
    for i, v in enumerate(values):
        ax.text(min(v + lim * 0.018, lim * 0.97), i, f"{v:g}{suffix}", va="center", fontsize=9)
    ax.spines["bottom"].set_visible(False)
    ax.set_xticks([])


def write_csv(path, records):
    if not records:
        raise ValueError(path)
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(records[0]), lineterminator="\n")
        w.writeheader()
        for r in records:
            w.writerow(
                {
                    k: round(float(v), 6) if isinstance(v, (np.floating, float)) else v
                    for k, v in r.items()
                }
            )


def board_axes(ax, board):
    coords = board["vertices"]
    for tile, vertices in zip(board["tiles"], board["tile_vertices"]):
        poly = np.array([coords[v] for v in vertices], float)
        poly[:, 0] *= math.sqrt(3)
        c = poly.mean(0)
        resource = tile["resource"].lower()
        ax.add_patch(Polygon(poly, fc=LAND[resource], ec="white", lw=1.3))
        ax.text(
            *c,
            str(tile["number"]) if tile["number"] else "·",
            ha="center",
            va="center",
            color=GRAY,
            fontsize=8,
        )
    ax.autoscale()
    ax.set_aspect("equal")
    ax.axis("off")
    return lambda v: (coords[v][0] * math.sqrt(3), coords[v][1])


def opening(ex):
    board, draft = ex
    fig, axes = canvas(height=3.75, cols=2)
    picks = [p for p in draft["picks"] if p["seat"] == 4]
    for ax, second, hand in zip(axes[0], ("A", "B"), ("3 wheat", "1 wood · 1 brick · 1 sheep")):
        for x, y, r, n in board["tiles"]:
            vertices = [
                ((x + dx) * math.sqrt(3), -y - dy)
                for dx, dy in [(0, -2), (1, -1), (1, 1), (0, 2), (-1, 1), (-1, -1)]
            ]
            ax.add_patch(Polygon(vertices, fc=LAND[r], ec="white", lw=1.2))
            ax.text(
                x * math.sqrt(3),
                -y,
                f"{r}\n{n}" if n else "desert",
                ha="center",
                va="center",
                fontsize=7.2,
            )
        for tag, pick in zip(("A", "B"), picks):
            x, y = pick["vertex"]
            mx, my = pick["road"]  # Replay edge key is the sum of its endpoints.
            color = TEAL if tag == second else INK
            ax.plot(
                [x * math.sqrt(3), (mx - x) * math.sqrt(3)],
                [-y, y - my],
                color=color,
                lw=3,
                solid_capstyle="round",
                zorder=3,
            )
            ax.scatter(x * math.sqrt(3), -y, s=200, c=color, zorder=4)
            ax.text(
                x * math.sqrt(3),
                -y,
                tag,
                color="white",
                ha="center",
                va="center",
                weight="bold",
                fontsize=9,
                zorder=5,
            )
        first = "B" if second == "A" else "A"
        ax.set_title(f"Place {first} first, then {second}", fontsize=12)
        ax.text(
            0.5,
            -0.04,
            hand,
            transform=ax.transAxes,
            ha="center",
            va="top",
            weight="bold",
            fontsize=11,
            color=TEAL,
        )
        ax.autoscale()
        ax.axis("off")
        ax.set_aspect("equal")
    assert draft["seat_four"]["actual_grant"] == {"wood": 1, "brick": 1, "sheep": 1} and draft[
        "seat_four"
    ]["reverse_grant"] == {"wheat": 3}
    save(fig, "opening-board")
    return [
        dict(site=tag, vertex=str(p["vertex"]), road_edge=str(p["road"]), placing_second_grants=txt)
        for tag, p, txt in zip(("A", "B"), picks, ("3 wheat", "1 wood, 1 brick, 1 sheep"))
    ]


def draft_plot(d):
    fig, axs = canvas(2, 4.45, 2)
    for ax, cohort in zip(axs[0], ("Tournament", "V13")):
        rows = [r for r in d if r["group"] == cohort]
        for key, label, col in [
            ("first_pips", "First settlement", TEAL),
            ("second_pips", "Second settlement", CLAY),
        ]:
            ax.plot(range(1, 5), [r[key] for r in rows], marker="o", color=col, label=label)
        ax.set_title(cohort)
        ax.set(xticks=range(1, 5), xlabel="Draft seat", ylim=(5, 15))
        ax.legend(frameon=False, fontsize=8, loc="upper right")
        grid(ax, "y")
    axs[0, 0].set_ylabel("Mean production dots")
    for ax, cohort in zip(axs[1], ("Tournament", "V13")):
        rows = [r for r in d if r["group"] == cohort]
        for key, label, color in [
            ("resource_types", "Types produced", TEAL),
            ("starting_cards", "Starting cards", CLAY),
        ]:
            ax.plot(range(1, 5), [r[key] for r in rows], marker="o", color=color, label=label)
        ax.set_title(cohort)
        ax.set(xticks=range(1, 5), xlabel="Draft seat", ylim=(0, 5), yticks=[0, 1, 2, 3, 4, 5])
        ax.legend(frameon=False, fontsize=8, loc="lower left")
        grid(ax, "y")
    axs[1, 0].set_ylabel("Mean count")
    save(fig, "draft")


def purchases(d):
    fig, axs = canvas(2, 5.4)
    seq = Counter()
    for r in d["purchases"]:
        seq[r["sequence"]] += r["games"]
    top = seq.most_common(5)
    ax = axs[0, 0]
    bars(ax, [k.replace("Development card", "Dev. card") for k, n in top], [n for k, n in top])
    ax.set_title("First two paid purchases · games out of 752")
    ax = axs[1, 0]
    for build, col in [("Settlement", TEAL), ("City", CLAY)]:
        rows = [r for r in d["timing"] if r["build"] == build]
        vals = [
            sum(r["games"] for r in rows if r["personal_turn"] == i) / 752 for i in range(1, 21)
        ]
        ax.plot(range(1, 21), vals, c=col, lw=2.5, label=build)
        ax.text(20.3, vals[-1], build, color=col, va="center", weight="bold")
    ax.set_title("Games with at least one new settlement or city")
    ax.set(
        ylim=(0, 1), xlim=(1, 24), xlabel="V13’s own turn after setup", xticks=[1, 5, 10, 15, 20]
    )
    ax.yaxis.set_major_formatter(PercentFormatter(1))
    grid(ax, "y")
    save(fig, "purchases")


def open_pair(d):
    fig, axm = canvas(height=3.0)
    ax = axm[0, 0]
    rows = d["first_hand"]
    y = np.arange(len(rows))
    ax.barh(y + 0.14, [r["stock"] for r in rows], height=0.24, color=GRAY, label="Ordinary V13")
    ax.barh(
        y - 0.14,
        [r["alternative"] for r in rows],
        height=0.24,
        color=TEAL,
        label="Last-pick tactic",
    )
    for i, r in enumerate(rows):
        for off, k in ((0.14, "stock"), (-0.14, "alternative")):
            ax.text(r[k] + 0.7, i + off, str(r[k]), va="center", fontsize=8)
    ax.set_yticks(
        y,
        [
            "Starting hand\ncovers cost",
            "First roll\ncovers shortfall",
            "Exchange needed",
            "Steal or exchange\nneeded",
            "No paid purchase",
        ],
    )
    ax.invert_yaxis()
    ax.set(xlim=(0, 66), xlabel="Games out of 64 in each opening")
    first_buys = next(
        r for r in d["paired"] if r["seat"] == 1 and r["outcome"] == "Purchased on turn one"
    )
    ax.set_title(f"Turn-one purchases · {first_buys['stock']} vs {first_buys['alternative']}")
    ax.legend(frameon=False, fontsize=9, ncols=2, loc="upper center", bbox_to_anchor=(0.5, -0.19))
    grid(ax)
    save(fig, "first")
    fig, axs = canvas(2, 4.4)
    lower = min(-10, 10 * math.floor(min(r["low_pp"] for r in d["paired"]) / 10))
    upper = max(20, 10 * math.ceil(max(r["high_pp"] for r in d["paired"]) / 10))
    for seat, ax in zip((1, 4), axs[:, 0]):
        keys = (
            ["Hand before rolling", "Purchased on turn one", "Won the game"]
            if seat == 1
            else ["Wood + brick grant", "Scoring build by turn four", "Won the game"]
        )
        rows = [
            next(r for r in d["paired"] if r["seat"] == seat and r["outcome"] == k) for k in keys
        ]
        ax.axvline(0, c=GRAY, lw=1)
        for y, r in enumerate(rows):
            ax.plot([r["low_pp"], r["high_pp"]], [y, y], lw=3, c=LIGHT)
            ax.plot(r["delta_pp"], y, "o", c=TEAL)
        ax.set_yticks(range(3), keys)
        ax.invert_yaxis()
        ax.set_xlim(lower - 2, upper + 2)
        ax.set_title(f"Seat {seat} · {rows[0]['changed']} of 64 openings changed")
        grid(ax)
    axs[-1, 0].set_xlabel("Percentage-point change · 95% paired board interval")
    save(fig, "paired")


def opening_rates(rows):
    """Show the same 64 boards under each opening rule, followed through turn four."""
    by_outcome = {(row["seat"], row["outcome"]): row for row in rows}
    for seat, filename, labels, opening_outcome, title in (
        (
            1,
            "first-seat-rates",
            ("Usual pick", "Buy-ready pick"),
            "Purchased on turn one",
            "Bought on turn one",
        ),
        (
            4,
            "fourth-seat-rates",
            ("Usual order", "Road-ready order"),
            "Wood + brick grant",
            "Started with wood and brick",
        ),
    ):
        fig, axes = canvas(2, 3.7)
        fig.get_layout_engine().set(hspace=0.18)
        for ax, (outcome, heading) in zip(
            axes[:, 0],
            (
                (opening_outcome, title),
                ("Scoring build by turn four", "Added a settlement or city by turn four"),
            ),
        ):
            row = by_outcome[seat, outcome]
            rates = [round(row[key], 1) for key in ("stock_pct", "alternative_pct")]
            bars(ax, labels, rates, color=[GRAY, TEAL], suffix="%", maximum=100)
            ax.set_title(heading)
            delta = row["delta_pp"]
            if delta:
                direction = "Up" if delta > 0 else "Down"
                note = f"{direction} {abs(delta):.1f} percentage points"
            else:
                note = "Same rate with either opening"
            ax.set_xlabel(note, loc="left")
        save(fig, filename)


def race_robber(d, ex):
    fig, axs = canvas(2, height=4.7)
    labels = ["Rival already connected", "One more rival road", "No rival within one road"]
    bars(axs[0, 0], labels, [r["settlements"] for r in d["claims"]])
    axs[0, 0].set_title("When V13 built · 1,591 archived settlements")
    ax = axs[1, 0]
    ax.set_title("When V13 waited · new games")
    groups = ["direct", "one road", "farther"]
    for i, g in enumerate(groups):
        rows = [r for r in d["risk"] if r["rival_distance"] == g]
        counts = {r["status"]: r["opportunities"] for r in rows}
        total = sum(counts.values()) - counts["Game ended"]
        left = 0
        for status, label, color in (
            ("Claimed", "Taken", CLAY),
            ("Blocked next door", "Blocked next door", TEAL),
            ("Still open", "Open", GRID),
        ):
            n = counts[status]
            width = 100 * n / total
            ax.barh(i, width, left=left, color=color, height=0.53, label=label if i == 0 else None)
            if n:
                ax.text(
                    left + width / 2,
                    i,
                    str(n),
                    ha="center",
                    va="center",
                    color=INK if status == "Still open" else "white",
                    weight="bold",
                    fontsize=9,
                )
            left += width
    ax.set_yticks(range(3), labels)
    ax.set(xlim=(0, 100), xlabel="Outcome before V13’s next turn")
    ax.invert_yaxis()
    ax.xaxis.set_major_formatter(PercentFormatter(100))
    grid(ax)
    ax.legend(
        ncols=3,
        frameon=False,
        fontsize=8,
        loc="upper center",
        bbox_to_anchor=(0.5, -0.33),
        columnspacing=1.25,
        handlelength=1,
    )
    save(fig, "race")
    fig, axs = canvas(height=2.15)
    ax = axs[0, 0]
    for i, g in enumerate(("Sole leader", "Tied leaders")):
        rows = [r for r in d["robber"] if r["leader"] == g]
        tot = sum(r["decisions"] for r in rows)
        r = rows[0]
        ax.barh(i, 100 * r["decisions"] / tot, height=0.45, color=TEAL)
        ax.text(100 * r["decisions"] / tot + 1, i, f"{r['decisions']}/{tot}", va="center")
    ax.set_yticks([0, 1], ["One public leader", "Tied public leaders"])
    ax.invert_yaxis()
    ax.set(xlim=(0, 100), xlabel="Chose a public leader when a lower scorer was eligible")
    ax.xaxis.set_major_formatter(PercentFormatter(100))
    grid(ax)
    save(fig, "robber")
    game, s, board, m = ex["robber"]
    fig, axs = canvas(height=3.2, cols=2)
    ax, other = axs[0]
    xy = board_axes(ax, board)
    for v, owner, level in m["buildings"]:
        ax.scatter(
            *xy(v),
            s=35 * level,
            marker="s" if level == 2 else "o",
            color=TEAL if owner == s else INK,
            zorder=4,
            edgecolor="white",
            linewidth=0.6,
        )
    ds = []
    target = m["v"]
    for tile in sorted({t for t, _ in m["options"]}):
        corners = board["tile_vertices"][tile]
        pip = pips_for(board["tiles"][tile]["number"])
        own = sum(level for v, owner, level in m["buildings"] if v in corners and owner == s) * pip
        rival = (
            sum(level for v, owner, level in m["buildings"] if v in corners and owner != s) * pip
        )
        ds.append(
            dict(
                tile=tile,
                resource=board["tiles"][tile]["resource"],
                number=board["tiles"][tile]["number"],
                own=own,
                rivals=rival,
                chosen=tile == target,
            )
        )
    comp = next(
        q
        for q in sorted(ds, key=lambda q: (-q["rivals"], q["own"], q["tile"]))
        if q["tile"] != target
    )
    selection = [next(q for q in ds if q["chosen"]), comp]
    for tag, r in zip(("A", "B"), selection):
        poly = np.array([xy(v) for v in board["tile_vertices"][r["tile"]]])
        ax.add_patch(Polygon(poly, fill=False, ec=CLAY, lw=2.5))
        ax.text(
            *poly.mean(0),
            tag,
            ha="center",
            va="center",
            weight="bold",
            color="white",
            bbox=dict(facecolor=CLAY, edgecolor="none", pad=1),
        )
    other.axis("off")
    other.text(0, 0.86, "Cards blocked per 36 rolls", weight="bold", fontsize=11)
    for y, tag, r in zip((0.62, 0.31), ("A · V13’s move", "B · another legal tile"), selection):
        other.text(0, y, tag, color=CLAY, weight="bold")
        other.text(0, y - 0.13, f"{r['rivals']} rival  ·  {r['own']} own")
    other.text(0, 0.04, "Circles are settlements. Squares are cities.", fontsize=7.7)
    save(fig, "robber-board")
    return ds


def pips_for(n):
    return max(0, 6 - abs(7 - n)) if n else 0


def prices(d, kind):
    cohorts = ["Tournament", "V13"] if kind == "price" else ["V13"]
    fig, axs = canvas(5, 6.15 if kind == "price" else 5.3, len(cohorts))
    for j, g in enumerate(cohorts):
        for i, resource in enumerate(RES):
            ax = axs[i, j]
            rows = {
                r["rounds"]: r for r in d[kind] if r["group"] == g and r["resource"] == resource
            }

            def values(k):
                return np.array(
                    [rows[t][k] if t in rows and rows[t]["draw"] else np.nan for t in PERIODS]
                )

            col = TEAL if g == "V13" else GRAY
            ax.fill_between(
                range(5), values("low"), values("high"), color=col, alpha=0.15, linewidth=0
            )
            ax.plot(range(5), values("mean"), marker="o", c=col, ms=4)
            ax.set_xlim(-0.16, 4.16)
            count_labels = [f"n={rows[t]['observations']}" for t in PERIODS]
            if i == 4:
                count_labels = [f"{t}\n{n}" for t, n in zip(PERIODS, count_labels)]
            ax.set_xticks(range(5), count_labels, fontsize=7)
            if kind == "price":
                ax.axhline(1, c=LIGHT, ls="--", lw=0.8)
                ax.set_ylim(0.45, 2.60)
                ax.set_yticks([1, 2])
            else:
                ax.set_ylim(0, 1)
                ax.set_yticks([0, 0.5, 1], ["0%", "50%", "100%"])
            if kind == "price" and resource in ("wood", "ore"):
                ax.annotate(
                    f"{values('mean')[0]:.2f}",
                    (0, values("mean")[0]),
                    xytext=(4, 7),
                    textcoords="offset points",
                    fontsize=8,
                    color=col,
                    weight="bold",
                )
            if kind == "fill" and resource in ("wheat", "ore"):
                ax.annotate(
                    f"{values('mean')[2]:.0%}",
                    (2, values("mean")[2]),
                    xytext=(6, 5),
                    textcoords="offset points",
                    fontsize=8,
                    color=col,
                    weight="bold",
                )
            if not j:
                ax.set_ylabel(
                    resource.title(),
                    rotation=0,
                    ha="right",
                    va="center",
                    labelpad=8,
                    color=INK,
                    weight="bold",
                )
            if i == 0:
                ax.set_title(
                    g
                    + " · "
                    + (
                        "cards paid per card received"
                        if kind == "price"
                        else "offers securing the requested resource"
                    ),
                    fontsize=10,
                )
            if i == 4:
                ax.set_xlabel("Round after setup")
    save(fig, kind)


def channel_plot(rows):
    fig, axs = canvas(1, 2.75, 2)
    for ax, access in zip(axs[0], ("No port", "Port")):
        bottom = np.zeros(5)
        cols = [TEAL, "#69a49a", CLAY, "#c5a78a"]
        for cat, col in zip(CHANNEL, cols):
            nums = [
                sum(
                    r["exchanges"]
                    for r in rows
                    if r["rounds"] == t and r["access"] == access and r["channel"] == cat
                )
                for t in PERIODS
            ]
            ax.bar(range(5), nums, bottom=bottom, color=col, width=0.7, label=cat)
            bottom += nums
        ax.set_title("V13 held " + ("a port" if access == "Port" else "no port"))
        ax.set_xticks(range(5), PERIODS, fontsize=8)
        ax.set_xlabel("Round after setup")
        grid(ax, "y")
    axs[0, 0].set_ylabel("Completed exchanges")
    axs[0, 1].legend(frameon=False, fontsize=8)
    high = max(a.get_ylim()[1] for a in axs[0])
    [a.set_ylim(0, high) for a in axs[0]]
    save(fig, "channels")


def hand_text(v):
    return ", ".join(f"{n} {r}" for r, n in zip(RES, v) if n) or "empty"


def trade_example(ex):
    _, _, d, after, m, _ = ex["trade"]
    _, give, get = d["payment"]
    target = get.index(1)

    def build_status(hand):
        missing = [max(0, cost - h) for cost, h in zip(COST[m["k"]], hand)]
        return "Short " + hand_text(missing) if any(missing) else BUY[m["k"]] + " ready"

    rows = [
        dict(
            choice="Player deal",
            cost=hand_text(give),
            remaining=hand_text(after),
            payment_to_rival=hand_text(give),
            possible="Executed",
            next_build=build_status(after),
        )
    ]
    for ratio, channel in ((2, "Matching port"), (3, "Generic port"), (4, "Bank")):
        options = [
            i
            for i in range(5)
            if i != target
            and d["hand"][i] >= ratio
            and (
                ratio == 4
                or ratio == 3
                and "any" in d["ports"]
                or ratio == 2
                and RES[i].upper() in d["ports"]
            )
        ]
        if options:
            for i in options:
                h = d["hand"].copy()
                h[i] -= ratio
                h[target] += 1
                rows.append(
                    dict(
                        choice=channel,
                        cost=f"{ratio} {RES[i]}",
                        remaining=hand_text(h),
                        payment_to_rival="none",
                        possible="Affordable",
                        next_build=build_status(h),
                    )
                )
        else:
            rows.append(
                dict(
                    choice=channel,
                    cost="—",
                    remaining="—",
                    payment_to_rival="none",
                    possible="Unavailable",
                    next_build="—",
                )
            )
    rows.append(
        dict(
            choice="Wait",
            cost="0",
            remaining=hand_text(d["hand"]),
            payment_to_rival="none",
            possible="Keep current hand",
            next_build=build_status(d["hand"]),
        )
    )
    fig, axs = canvas(height=3.2)
    ax = axs[0, 0]
    opts = [r for r in rows if r["possible"] != "Unavailable"]
    bars(
        ax,
        [r["choice"] + " · " + r["cost"] + "\n" + r["next_build"] for r in opts],
        [sum(give) if r["choice"] == "Player deal" else int(r["cost"].split()[0]) for r in opts],
        color=[TEAL if r["next_build"].endswith("ready") else LIGHT for r in opts],
        maximum=5,
    )
    ax.set_title("Cards spent chasing one " + RES[target])
    save(fig, "trade")
    return rows


def finishing(d, ex):
    fig, axs = canvas(height=3.1)
    ax = axs[0, 0]
    for k, col, mark in zip(BUY.values(), (TEAL, CLAY, GRAY, "#61749d"), ("o", "s", "^", "D")):
        vals = []
        for band in ("2–3", "4–5", "6–7", "8+"):
            subset = [r for r in d["spend"] if r["visible_points"] == band]
            vals.append(
                100
                * next(r["purchases"] for r in subset if r["purchase"] == k)
                / sum(r["purchases"] for r in subset)
            )
        ax.plot(range(4), vals, marker=mark, color=col, label=k, lw=2)
    ax.set(
        xticks=range(4),
        xticklabels=["2–3", "4–5", "6–7", "8+"],
        xlabel="V13’s visible points before buying",
        ylabel="Share of paid purchases",
        ylim=(0, 65),
    )
    ax.yaxis.set_major_formatter(PercentFormatter(100))
    ax.legend(frameon=False, ncol=2, fontsize=8)
    grid(ax, "y")
    save(fig, "spend")
    fig, axs = canvas(3, 6.7)
    rows = d["finish"]
    ax = axs[0, 0]
    bars(ax, [r["route"] for r in rows], [r["wins"] for r in rows])
    ax.set_title("Winning turn · 265 V13 wins")
    ax = axs[1, 0]
    rows = d["awards"]
    bars(
        ax,
        [r["award"].title() for r in rows],
        [round(100 * r["changed_holder"] / r["awarded"]) for r in rows],
        suffix="%",
        maximum=100,
        color=CLAY,
    )
    ax.set_title("Games in which an awarded title changed hands")
    ax = axs[2, 0]
    cross = Counter()
    for r in d["last_points"]:
        for level in (9, 10):
            if r["from_points"] < level <= r["to_points"]:
                cross[BUY.get(r["source"], r["source"].replace("_", " ").title())] += 1
    bars(ax, list(cross), list(cross.values()), color=TEAL)
    ax.set_title("Action crossing nine or ten points · new V13 wins")
    save(fig, "finish")
    g, s, seq, tr = ex["closing"]
    fig, axs = canvas(height=3.1, cols=2)
    ax, legend = axs[0]
    board = tr["board"]
    xy = board_axes(ax, board)
    roads = {v[2]: v[0] for v in tr["setup"] if v[1] == "BUILD_ROAD"}
    buildings = {v[2]: [v[0], 1] for v in tr["setup"] if v[1] == "BUILD_SETTLEMENT"}
    last = tr["moves"][-1]["t"]
    for m in tr["moves"]:
        if m["k"] == "BUILD_ROAD":
            roads[m["v"]] = m["a"]
        if m["k"] == "BUILD_SETTLEMENT":
            buildings[m["v"]] = [m["a"], 1]
        if m["k"] == "BUILD_CITY":
            buildings[m["v"]] = [m["a"], 2]
    for edge, owner in roads.items():
        a, b = board["edges"][edge]
        ax.plot(
            *zip(xy(a), xy(b)),
            c=TEAL if owner == s else LIGHT,
            lw=2.6 if owner == s else 1,
            zorder=2,
        )
    for v, (owner, level) in buildings.items():
        ax.scatter(
            *xy(v),
            s=27 * level,
            c=TEAL if owner == s else GRAY,
            marker="s" if level == 2 else "o",
            ec="white",
            lw=0.6,
            zorder=3,
        )
    last_build = next(
        m for m in reversed(tr["moves"]) if m["a"] == s and m["k"] == "BUILD_SETTLEMENT"
    )
    if last_build["t"] == last:
        ax.scatter(*xy(last_build["v"]), s=95, facecolors="none", edgecolors=CLAY, lw=2.2, zorder=5)
    last_moves = [m for m in tr["moves"] if m["a"] == s and m["t"] == last]
    for road in (m for m in last_moves if m["k"] == "BUILD_ROAD"):
        a, b = board["edges"][road["v"]]
        ax.plot(*zip(xy(a), xy(b)), c=CLAY, lw=3.1, zorder=4)
    legend.axis("off")
    legend.text(0, 0.88, "The closing sequence", weight="bold", size=12)
    for i, (t, k, b, a) in enumerate(seq[-3:]):
        legend.text(0, 0.66 - i * 0.20, f"{b} → {a} points", color=TEAL, size=14, weight="bold")
        legend.text(0.02, 0.57 - i * 0.20, BUY.get(k, k.replace("_", " ").title()), size=10)
    legend.text(
        0, 0.16, "Orange marks this turn’s roads\nand the new settlement.", color=CLAY, size=9
    )
    legend.text(0, 0.02, f"Board {g} · seat {s + 1}", fontsize=8, color=GRAY)
    save(fig, "closing-board")
    return [
        dict(
            board=g,
            seat=s + 1,
            table_turn=last,
            order=i + 1,
            action=m["k"],
            target=m.get("v"),
            before=m["true_vp"],
            after=last_moves[i + 1]["true_vp"] if i + 1 < len(last_moves) else seq[-1][3],
            hand_before=hand_text(m["h"]),
            paid=hand_text(m["give"]) if "give" in m else "",
            received=hand_text(m["get"]) if "get" in m else "",
        )
        for i, m in enumerate(last_moves)
    ]


def main():
    DEST.mkdir(exist_ok=True)
    d, ex = metrics()
    d["opening_board"] = opening(ex["opening"])
    draft_plot(d["draft"])
    purchases(d)
    open_pair(d)
    opening_rates(d["paired"])
    d["robber_board"] = race_robber(d, ex)
    prices(d, "price")
    prices(d, "fill")
    channel_plot(d["channels"])
    d["trade_example"] = trade_example(ex)
    d["closing_board"] = finishing(d, ex)
    for name, rows in d.items():
        write_csv(DEST / (name + ".csv"), rows)
    return d, ex


if __name__ == "__main__":
    main()
