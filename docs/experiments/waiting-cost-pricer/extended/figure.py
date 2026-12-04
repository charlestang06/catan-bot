"""Plot the near-term and eventual effects on the same fresh decision positions."""

import csv
import json
import subprocess
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent

PLOT = """
args <- commandArgs(trailingOnly=TRUE)
d <- read.delim(args[1])
device <- if (Sys.info()[["sysname"]] == "Darwin") "quartz" else "cairo"
png(args[2], width=1440, height=710, res=160, type=device, bg="white")
par(mfrow=c(1,2), mar=c(4.0,4.1,2.5,0.8), oma=c(2.1,0.6,0,0.6), las=1,
    family="sans", bty="l", fg="#364551", col.axis="#3E505A", col.lab="#283845")
colours <- ifelse(d$buy == 1, "#B14E25B8", "#24628293")
shapes <- ifelse(d$buy == 1, 17, 16)
for (panel in c("points", "wins")) {
    y <- d[[panel]]
    yrange <- range(c(0, y))
    xrange <- range(c(0, 1/32, d$forecast))
    ylabel <- if (panel == "points") "Observed card-first gain (VP)" else "Card-first win-rate gain (percentage points)"
    title <- if (panel == "points") "Points over three turn ends" else "Eventual wins"
    plot(d$forecast, y, type="n", xlim=xrange + c(-.04,.04), ylim=extendrange(yrange, f=.08),
         xlab="Predicted card-first gain (VP)", ylab=ylabel, main=title, cex.main=1.04)
    abline(h=0, col="#B3BEC1", lwd=0.9)
    abline(v=1/32, col="#969FA2", lwd=0.9, lty=3)
    if (panel == "points") abline(0, 1, col="#969FA2", lty=2)
    points(d$forecast, y, pch=shapes, col=colours, cex=1.20)
}
par(xpd=NA, fig=c(0,1,0,1), new=TRUE, mar=c(0,0,0,0), oma=c(0,0,0,0))
plot.new()
legend("bottom", inset=0.012, horiz=TRUE, bty="n",
       legend=c("Pricer chose settlement", "Pricer chose card"),
       pch=c(16,17), col=c("#246282","#B14E25"), cex=.87)
invisible(dev.off())
"""


def main():
    rows = json.loads((HERE / "horizon/summary.json").read_bytes())["roots"]
    with tempfile.TemporaryDirectory() as directory:
        table = Path(directory) / "positions.txt"
        with table.open("w", newline="") as stream:
            writer = csv.writer(stream, delimiter="\t")
            writer.writerow(("forecast", "points", "wins", "buy"))
            for r in rows:
                writer.writerow(
                    (
                        r["forecast_margin"],
                        r["realized_margin"],
                        100 * r["win_change"],
                        int(r["buy"]),
                    )
                )
        subprocess.run(
            ["Rscript", "--vanilla", "-", str(table), str(HERE / "positions.png")],
            input=PLOT,
            text=True,
            check=True,
            cwd=directory,
        )


if __name__ == "__main__":
    main()
