# Run from this study directory. Uses base R graphics, jq and pdftoppm.
read_values <- function(path, filter) {
  fields <- system2("jq", c("-er", shQuote(filter), shQuote(path)), stdout = TRUE)
  stopifnot(length(fields) == 1L, is.null(attr(fields, "status")))
  as.numeric(strsplit(fields, "\t", fixed = TRUE)[[1]])
}

main <- "gameplay/confirmation/summary.json"
extra <- "affordable-forecast/confirmation-comparison.json"
contrasts <- c("learned_minus_v5", "full_minus_learned", "full_minus_v5", "full_minus_terms", "full_minus_prior")
primary <- lapply(contrasts, function(pair) {
  filter <- sprintf(".contrasts.%s | [.boards, .delta, .whole_board_ci95[]] | @tsv", pair)
  read_values(main, filter)
})
secondary <- lapply(c("full", "learned"), function(ref) {
  filter <- sprintf(".boards as $n | .conditioned_minus.%s | [$n, .win_difference, .board_ci95[]] | @tsv", ref)
  read_values(extra, filter)
})
data <- do.call(rbind, c(primary, secondary))
labels <- c("Learned price scorer vs. v5", "History + build value vs. learned scorer", "History + build value vs. v5",
            "History vs. terms only", "History vs. constant probabilities",
            "Affordability-conditioned vs. history", "Affordability-conditioned vs. learned")
groups <- c("Full confirmation", "Forecast inputs with build value fixed",
            "Exploratory affordability test")
y <- c(9.0, 8.25, 7.5, 5.55, 4.8, 2.6, 1.85)
cols <- rep(c("#005D69", "#4D6296", "#92531E"), times = c(3, 2, 2))
est <- data[, 2] * 100
lo <- data[, 3] * 100
hi <- data[, 4] * 100
stopifnot(all(lo <= est), all(est <= hi), identical(as.integer(data[, 1]), c(525L,525L,525L,128L,128L,64L,64L)))
span <- max(2, ceiling(max(abs(c(lo, hi))) / 2) * 2)
limits <- c(-span, span)
ticks <- pretty(limits, n = 5)
ticks <- ticks[ticks >= limits[1] & ticks <= limits[2]]

vector_file <- tempfile(fileext = ".pdf")
pdf(vector_file, width = 10.4, height = 5.55, useDingbats = FALSE)
par(mar = c(3.5, 19, 2.8, 8.1), mgp = c(1.8, 0.45, 0), family = "sans", xaxs = "i", yaxs = "i")
plot(NA, xlim = limits, ylim = c(0.9,10), axes = FALSE, xlab = "", ylab = "")
abline(v = ticks, col = "#E2E6E8", lwd = 0.75)
abline(v = 0, col = "#536066", lwd = 1.35)
segments(lo, y, hi, y, col = cols, lwd = 2)
segments(lo, y-0.12, lo, y+0.12, col = cols, lwd = 1.5)
segments(hi, y-0.12, hi, y+0.12, col = cols, lwd = 1.5)
points(est, y, pch = 19, col = cols, cex = 1.12)
axis(1, at = ticks, labels = ifelse(ticks == 0, "0", sprintf("%+g", ticks)),
     lwd = 0, lwd.ticks = 0.6, tck = -0.011, cex.axis = 0.84)
mtext("Difference in paired win rate (percentage points)", side = 1, line = 2, cex = 0.91)
left <- par("usr")[1] - 0.05 * diff(limits)
right <- par("usr")[2] + 0.035 * diff(limits)
text(left, y, labels, adj = 1, xpd = NA, cex = 0.83, col = "#263237")
text(left, c(9.78,6.35,3.4), sprintf("%s  (%d boards)", groups, c(525,128,64)), adj = 1,
     xpd = NA, font = 2, cex = 0.86, col = "#14282E")
text(right, y, sprintf("%+.1f  [%+.1f, %+.1f]", est, lo, hi), adj = 0,
     xpd = NA, cex = 0.80, col = "#263237")
mtext("Paired full-game wins", side = 3, line = 1.35, font = 2, cex = 1.25)
mtext("95% intervals resample whole boards with all four seats.", side = 3,
      line = 0.05, cex = 0.79, col = "#44545A")
dev.off()
status <- system2("pdftoppm", c("-r", "145", "-png", "-singlefile", shQuote(vector_file), "win-effects"))
stopifnot(status == 0L)
unlink(vector_file)
