# Regenerate from the study directory with base R, jq and pdftoppm.
extract <- function(path, contrast, estimate) {
  query <- sprintf(".contrasts.%s | [.%s, .whole_board_ci95[]] | @tsv", contrast, estimate)
  result <- system2("jq", c("-er", shQuote(query), shQuote(path)), stdout = TRUE)
  stopifnot(length(result) == 1L, is.null(attr(result, "status")))
  as.numeric(strsplit(result, "\t", fixed = TRUE)[[1]]) * 100
}

folders <- c("gameplay/confirmation", "default/confirmation", "default/replication", "default/combined")
names <- c("Archived v5", "Published v6, first block", "Published v6, replication", "Published v6, combined")
sizes <- c(192, 64, 128, 192)
y <- c(4, 3, 2, 1)
rows <- list()
for (i in seq_along(folders)) {
  archived <- i == 1
  keys <- if (archived) c("learned_vs_v5", "gate_vs_learned") else c("learned_minus_default", "pass_minus_learned")
  field <- if (archived) "difference" else "delta"
  file <- file.path(folders[i], "summary.json")
  for (k in seq_along(keys)) {
    est <- extract(file, keys[k], field)
    rows[[length(rows) + 1L]] <- c(i, k, est)
  }
}
data <- do.call(rbind, rows)
stopifnot(all(data[, 4] <= data[, 3]), all(data[, 3] <= data[, 5]))
limits <- range(0, data[, 4:5])
ticks <- pretty(limits, n = 6)
cols <- c("#00646D", "#A04C22")
file <- tempfile(fileext = ".pdf")
pdf(file, width = 10, height = 4.8, useDingbats = FALSE)
par(mar = c(4.1, 13, 4.6, 8), mgp = c(1.9, .5, 0), xaxs = "i", yaxs = "i")
plot(NA, xlim = range(ticks), ylim = c(.6, 4.55), xlab = "", ylab = "", axes = FALSE)
abline(v = ticks, col = "#DFE5E8", lwd = .8)
abline(v = 0, col = "#59666D", lwd = 1.2)
abline(h = 1.5, col = "#C8D1D6", lty = 3)
for (i in seq_len(nrow(data))) {
  d <- data[i, ]; k <- d[2]; yy <- y[d[1]] + c(.14, -.14)[k]
  segments(d[4], yy, d[5], yy, col = cols[k], lwd = 1.8)
  segments(d[4], yy-.05, d[4], yy+.05, col = cols[k])
  segments(d[5], yy-.05, d[5], yy+.05, col = cols[k])
  points(d[3], yy, pch = c(19, 17)[k], col = cols[k], cex = 1.1)
  text(max(ticks) + .04 * diff(range(ticks)), yy, sprintf("%+.1f  [%+.1f, %+.1f]",d[3],d[4],d[5]),
       xpd = NA, adj = 0, cex = .85, col = cols[k])
}
for (i in seq_along(folders)) {
  text(min(ticks)-.04*diff(range(ticks)), y[i], sprintf("%s\n%d boards", names[i], sizes[i]),
       xpd = NA, adj = 1, cex = .9)
}
axis(1, at = ticks, labels = ifelse(ticks == 0, "0", sprintf("%+g", ticks)), lwd = 0, lwd.ticks = .6)
mtext("Paired difference in win rate (percentage points)", 1, line = 2.35, cex = .95)
mtext("What changed the planner's full-game win rate?", 3, line = 3.2, cex = 1.26, font = 2)
mtext("95% intervals retain all four seats on each board. The last row combines the two v6 blocks.",
      3, line = 1.95, cex = .81)
legend("top", legend = c("Learned offers vs. protected pricing", "Pass rule vs. learned offers"),
       pch = c(19, 17), col = cols, horiz = TRUE, xpd = NA, inset = c(0, -.115), bty = "n", cex = .81)
dev.off()
status <- system2("pdftoppm", c("-r", "145", "-png", "-singlefile", shQuote(file), "win-effects"))
stopifnot(status == 0)
unlink(file)
