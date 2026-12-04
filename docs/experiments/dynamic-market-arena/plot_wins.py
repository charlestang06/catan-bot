"""Render the published paired win estimates using base R graphics."""

import argparse
import csv
import io
import json
import subprocess
from pathlib import Path

PLOT = """
d <- read.delim(file("stdin"), stringsAsFactors=FALSE)
png(commandArgs(trailingOnly=TRUE)[1], width=1380, height=865, res=150)
par(mar=c(4.4, 14, 3.7, 8.2), family="sans", fg="#182733", col.axis="#3d5261")
limit <- max(5, ceiling(max(abs(c(d$lo, d$hi))) / 5) * 5)
y <- c(10.2, 8.8, 7.8, 6.8, 5.8, 3.4, 2.4, 1.4)
plot.new()
plot.window(c(-limit, limit), c(0.7, 11.5), xaxs="i", yaxs="i")
ticks <- pretty(c(-limit, limit), n=6)
ticks <- ticks[ticks >= -limit & ticks <= limit]
for (bounds in list(c(0.7, 3.85), c(5.4, 10.65))) {
    segments(ticks, bounds[1], ticks, bounds[2], col="#e6ecef", lwd=0.8)
    segments(0, bounds[1], 0, bounds[2], col="#566975", lwd=1.3)
}
dep <- function(x) grconvertX(x, from="ndc", to="user")
par(xpd=NA)
text(dep(0.035), 12.3, "Change in win rate with the full dynamic trader", adj=0, cex=1.28, font=2)
text(dep(0.035), 11.15, "Compared with released V9", adj=0, font=2, cex=0.92)
text(dep(0.035), 4.55, "Compared with a restricted dynamic trader", adj=0, font=2, cex=0.92)
text(dep(0.035), y, d$label, adj=0, cex=0.86)
text(dep(0.965), 11.15, "Estimate [95% interval]", adj=1, cex=0.77, col="#3d5261")
colors <- c("#066958", rep("#477586", 4), rep("#555f91", 3))
segments(d$lo, y, d$hi, y, col=colors, lwd=2)
segments(d$lo, y-0.105, d$lo, y+0.105, col=colors, lwd=1.3)
segments(d$hi, y-0.105, d$hi, y+0.105, col=colors, lwd=1.3)
points(d$est, y, pch=19, cex=c(1.15, rep(0.88, 7)), col=colors)
fmt <- function(x) ifelse(abs(x) < 0.05, "0.0", sprintf("%+.1f", x))
text(dep(0.965), y, paste0(fmt(d$est), "  [", fmt(d$lo), ", ", fmt(d$hi), "]"),
     adj=1, cex=0.81)
axis(1, at=ticks, las=1, lwd=0, lwd.ticks=1, cex.axis=0.85)
mtext("Paired difference in win rate (percentage points)", 1, line=2.6, cex=0.87)
dev.off()
"""


def rows(primary, restrictions):
    def estimate(label, group):
        metric = group["metrics"]["win"]
        return (label, *(v * 100 for v in (metric["difference_per_game"], *metric["paired_95"])))

    yield estimate("All opponents (512 boards)", primary["overall"])
    for key, label in (
        ("v9", "Three released V9 opponents"),
        ("dynamic", "Three dynamic opponents"),
        ("tournament", "Three tournament-trained opponents"),
        ("mixed", "Mixed opponents"),
    ):
        yield estimate(label, primary["field"][key])
    for key, label in (
        ("first_invited", "First invited seat only"),
        ("one_submission", "One submission per turn"),
        ("one_requested_card", "One requested card per offer"),
    ):
        yield estimate(label, restrictions["comparisons"][key]["overall"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("primary", type=Path)
    parser.add_argument("restrictions", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    stream = io.StringIO()
    table = csv.writer(stream, delimiter="\t", lineterminator="\n")
    table.writerow(("label", "est", "lo", "hi"))
    table.writerows(
        rows(json.loads(args.primary.read_text()), json.loads(args.restrictions.read_text()))
    )
    subprocess.run(
        ["Rscript", "--vanilla", "-e", PLOT, str(args.output)],
        input=stream.getvalue(),
        text=True,
        check=True,
    )
