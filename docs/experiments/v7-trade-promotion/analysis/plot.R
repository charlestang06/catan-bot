# From this directory: Rscript --vanilla plot.R
args <- commandArgs(trailingOnly = TRUE)
source_file <- if (length(args) >= 1) args[1] else "confirmation.json"
stem <- if (length(args) >= 2) args[2] else "win-differences"
extract <- function(query) {
  out <- system2("jq", c("-er", shQuote(query), shQuote(source_file)), stdout = TRUE)
  stopifnot(length(out) == 1L, is.null(attr(out, "status")))
  as.numeric(strsplit(out, "\t", fixed = TRUE)[[1]])
}
keys <- c("learned_minus_default", "candidate_minus_default", "candidate_minus_learned")
rows <- t(vapply(keys, function(key) {
  extract(sprintf(".comparisons.%s | [.delta, .whole_board.bonferroni_ci[]] | @tsv", key)) * 100
}, numeric(3)))
names <- c("Learned vs.\nprotected", "Destination-aware\nvs. protected", "Destination-aware\nvs. learned")
floors <- c(4, 4, 2)
cols <- c("#005C60", "#455B8B", "#455B8B")
y <- c(3, 2, 1)
ticks <- pretty(range(c(0, rows[,2:3], floors)), n = 7)
limits <- range(ticks)
width <- diff(limits)
boards <- extract(".boards")
seats <- extract(".games_per_arm")
pdf(paste0(stem, ".pdf"), width = 9.8, height = 4.8, useDingbats = FALSE, timestamp = FALSE)
par(mar = c(4.6, 10.5, 5.1, 10.1), mgp = c(1.9, .48, 0), xaxs = "i", yaxs = "i")
plot(NA, xlim = limits, ylim = c(.45, 3.55), axes = FALSE, xlab = "", ylab = "")
abline(v = ticks, col = "#E1E7E9", lwd = .8)
abline(v = 0, col = "#3B4E52", lwd = 1.2)
for (i in seq_along(y)) {
  yy <- y[i]
  lo <- rows[i,2]
  hi <- rows[i,3]
  segments(lo, yy, hi, yy, col = cols[i], lwd = 2)
  segments(c(lo,hi), yy-.055, c(lo,hi), yy+.055, col = cols[i], lwd = 1.1)
  points(rows[i,1], yy, pch = 19, col = cols[i], cex = 1.3)
  points(floors[i], yy-.17, pch = 2, col = "#9B570C", cex = 1.0, lwd = 1.7)
  text(limits[1] - .045 * width, yy, names[i], adj = 1, xpd = NA, cex = .94)
  text(limits[2] + .04 * width, yy,
       sprintf("%+.2f  [%+.2f, %+.2f]", rows[i,1], lo, hi),
       adj = 0, xpd = NA, cex = .88, col = cols[i])
}
axis(1, at = ticks, labels = ifelse(ticks == 0, "0", sprintf("%+g", ticks)),
     col = "#68797C", col.axis = "#243B3D", lwd.ticks = .7)
mtext("Paired difference in full-game win rate (percentage points)", side = 1, line = 2.0, cex = .97)
mtext("Does domestic trading improve v7?", side = 3, line = 3.65, cex = 1.35, font = 2)
mtext(sprintf("%d fresh boards, all four seats. %s games per policy against matched opponents.",
              boards, format(seats, big.mark = ",", scientific = FALSE)),
      side = 3, line = 2.4, cex = .84)
legend("top", inset = c(0,-.19), xpd = NA, horiz = TRUE, bty = "n", cex = .81,
       legend = c("Win difference and simultaneous 95% interval", "Required observed gain"),
       lty = c(1,0), pch = c(19,2), col = c("#36595A","#9B570C"))
dev.off()
status <- system2("pdftoppm", c("-r", "145", "-png", "-singlefile",
                                shQuote(paste0(stem, ".pdf")), shQuote(stem)))
stopifnot(status == 0)
