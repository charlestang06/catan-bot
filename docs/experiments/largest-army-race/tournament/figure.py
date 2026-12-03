"""Plot the observed Knight plays and city builds on the championship brick-port board."""

import csv
import gzip
import json
import subprocess
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PLOT = """
args <- commandArgs(trailingOnly=TRUE)
d <- read.delim(args[1])
device <- if (Sys.info()[["sysname"]] == "Darwin") "quartz" else "cairo"
png(args[2], width=1330, height=690, res=155, type=device, bg="white")
par(mfrow=c(2,1), mar=c(.9,4.3,1.4,.7), oma=c(3.8,.5,1.2,.6),
    bty="l", fg="#43515B", col.axis="#3E505A", col.lab="#283845", las=1)
colours <- c("#28698A","#AF4D29")
for (kind in c("knight","city")) {
    max_y <- if (kind=="knight") 3 else 4
    plot(0,0,type="n", xlim=c(0,65), ylim=c(-.1,max_y+.5), yaxs="i", xaxs="i",
         axes=FALSE, ann=FALSE)
    axis(2,at=0:max_y)
    if (kind == "city") axis(1, at=c(1,10,20,30,40,50,62))
    box()
    mtext(if (kind == "knight") "Knights played" else "Cities built", side=2, line=2.6, las=0)
    abline(v=c(30,33,50), lty=3, col="#CCD3D3")
    for (seat in 1:2) {
        turns <- d$turn[d$seat==seat & d$kind==kind]
        lines(c(1,turns,62), c(0,seq_along(turns),length(turns)), type="s",
              col=colours[seat], lwd=2.4, lty=if (seat==1) 2 else 1)
        points(turns, seq_along(turns), pch=if (seat==1) 16 else 17, col=colours[seat], cex=1.1)
    }
    if (kind=="knight") text(50.7,3.22,"Largest Army",pos=4,cex=.84,col=colours[2])
    if (kind=="city") text(61.4,4.13,"Winning city",pos=2,cex=.84,col=colours[2])
}
mtext("Regular turn", side=1, outer=TRUE, line=1.23)
par(fig=c(0,1,0,1), oma=c(0,0,0,0), mar=c(0,0,0,0), new=TRUE)
plot.new()
legend("top", inset=0, horiz=TRUE,bty="n", cex=.94,col=colours,pch=c(16,17),lty=c(2,1),
       lwd=2,legend=c("Seat 1 · brick port","Seat 2 · winner"))
invisible(dev.off())
"""


def main():
    with gzip.open(HERE / "games.jsonl.gz", "rt") as stream:
        board = next(r for r in map(json.loads, stream) if r["brick_events"])
    assert board["winner"] == 2 and board["regular_turns"] == 62
    with tempfile.TemporaryDirectory() as directory:
        table = Path(directory) / "events.tsv"
        with table.open("w", newline="") as stream:
            w = csv.writer(stream, delimiter="\t")
            w.writerow(("turn", "seat", "kind"))
            for row in board["brick_events"]:
                event = row["action"]
                if event[0] in ("play_dev", "build"):
                    w.writerow((row["turn"], event[1], event[2]))
        subprocess.run(
            ["Rscript", "--vanilla", "-", str(table), str(HERE / "brick-port.png")],
            cwd=directory,
            input=PLOT,
            text=True,
            check=True,
        )


if __name__ == "__main__":
    main()
