"""Write the two small manuscript excerpts that depend on the completed paired panel."""

from statistics import mean, median
from analysis import DATA, RES, ROOT, paired_tables, readlines


def main():
    runs = readlines(DATA / "pairs.jsonl.gz")
    table = paired_tables(runs)["paired"]
    results = {(r["seat"], r["outcome"]): r for r in table}
    site = ROOT / "website"

    def result(seat, metric):
        r = results[seat, metric]
        return f"{r['alternative']} of 64 games, compared with {r['stock']} for ordinary V13"

    def interval(r):
        return f"{r['delta_pp']:+.1f} percentage points (95% interval {r['low_pp']:+.1f} to {r['high_pp']:+.1f})".replace(
            "-", "−"
        )

    first = results[1, "Won the game"]
    four = results[4, "Won the game"]
    bought = results[1, "Purchased on turn one"]
    built = results[4, "Scoring build by turn four"]
    changed_first = [r for r in runs if r["seat"] == 0 and r["changed"]]
    dots = [mean(r[arm]["second_pips"] for r in changed_first) for arm in ("stock", "alternative")]
    example = next(r for r in runs if r["seat"] == 3 and r["changed"])

    def hand(arm):
        return ", ".join(f"{n} {k}" for n, k in zip(example[arm]["grant"], RES) if n)

    (site / "strategy-opening-results.inc").write_text(
        f"**First seat bought sooner.** Choosing for immediate affordability changed the eighth pick on {first['changed']} boards. "
        f"V13 bought something on its first turn in {result(1, 'Purchased on turn one')}. "
        f"The paired increase was {interval(bought)}. On the boards where the pick changed, the ordinary return site "
        f"averaged {dots[0]:.1f} production dots and the alternative averaged {dots[1]:.1f}. "
        f"V13 won {first['alternative']} games with the alternative and {first['stock']} with its ordinary opening, "
        f"a difference of {interval(first)}.\n\n"
        f"**Fourth seat gained road materials.** Reversing the two sites changed {four['changed']} starting hands. "
        f"It gave V13 both road materials in {result(4, 'Wood + brick grant')}. "
        f"By turn four, {built['alternative']} of 64 games had a new settlement or city under each rule. "
        f"The swap brought one board across that milestone and cost it on one other. "
        f"The alternative won {four['alternative']} games and ordinary V13 won {four['stock']}, "
        f"a difference of {interval(four)}. On the first board where the swap applied, "
        f"the ordinary starting hand was **{hand('stock')}**. The same sites in reverse gave **{hand('alternative')}**.\n"
    )
    changed = sum(r["changed"] for r in runs)
    lines = [
        f"**Completed opening panel.** All 128 board-and-seat pairs resolved. The alternative changed {changed} "
        f"openings and reused the identical stock continuation in the other {128 - changed}. The ordinary four-seat "
        "runner also played seats two and three, which are outside the paired analysis. On boards where the treatment changed a move, "
        "the following timings compare actual runs. Game wall time includes the recorder. The decision column is the median "
        "of the per-game 95th-percentile focal decision time measured by the original evaluator, before the recorder and "
        "opening override. Each cell lists ordinary V13 first and the alternative second. Clock readings were taken during concurrent jobs.",
        "",
        "| Draft seat | Changed pairs | Median game time | Median decision p95 | Games with a worker fallback |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for s in (0, 3):
        subset = [r for r in runs if r["changed"] and r["seat"] == s]

        def values(k):
            return [median(r[arm][k] for r in subset) for arm in ("stock", "alternative")]

        wall = values("wall_seconds")
        lat = values("latency")
        bad = [sum(r[a]["worker_fallback"] for r in subset) for a in ("stock", "alternative")]
        lines.append(
            f"| {s + 1} | {len(subset)} | {wall[0]:.1f} / {wall[1]:.1f} s | {lat[0]:.1f} / {lat[1]:.1f} ms | {bad[0]} / {bad[1]} |"
        )
    (site / "strategy-panel-audit.inc").write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
