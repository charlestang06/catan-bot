"""Add fixed-assignment resume and timing diagnostics to the pinned native Arena."""

import sys
from pathlib import Path


def main():
    path = Path(sys.argv[1]) / "Arena/TableDuel.cs"
    text = path.read_text()
    substitutions = [
        ("                var queue = new ConcurrentQueue<int>(Enumerable.Range(0, settings.MaxGames));", """
                var games = Enumerable.Range(0, settings.MaxGames);
                if (Environment.GetEnvironmentVariable("BENCH_TABLE_GAMES") is string selection)
                {
                    var selected = selection.Split(',').Select(s => int.Parse(s, CultureInfo.InvariantCulture)).ToHashSet();
                    if (selected.Count == 0 || selected.Any(i => i < 1 || i > settings.MaxGames))
                        throw new ArgumentException("BENCH_TABLE_GAMES requires one-based original assignment IDs");
                    games = games.Where(i => selected.Contains(i + 1));
                }
                var queue = new ConcurrentQueue<int>(games);"""),
        ("        private sealed record GameResult(GameState State,", """
        private sealed record GameResult(List<long>[] Latency, GameState State,"""),
        ("            var stopwatch = Stopwatch.StartNew();", """
            var times = Enumerable.Range(0, Seats).Select(_ => new List<long>()).ToArray();
            var stopwatch = Stopwatch.StartNew();"""),
        ("                Action action = agents[acting].Act(state, cancellation);", """
                long started = Stopwatch.GetTimestamp();
                Action action = agents[acting].Act(state, cancellation);
                times[acting].Add((long)Stopwatch.GetElapsedTime(started).TotalMicroseconds);"""),
        ("            return new GameResult(state, ", "            return new GameResult(times, state, "),
        ("                // The game's slot in its map's group;", """
                var latency = result.Latency.Select(calls => {
                    calls.Sort();
                    return new { count = calls.Count, sum_us = calls.Sum(),
                        p95_us = calls.Count == 0 ? (long?)null : calls[(95 * calls.Count + 99) / 100 - 1],
                        max_us = calls.Count == 0 ? (long?)null : calls[^1] };
                });
                Write("bench-latency " + System.Text.Json.JsonSerializer.Serialize(new { assignment = game + 1, latency }));

                // The game's slot in its map's group;"""),
    ]
    for before, after in substitutions:
        if text.count(before) != 1:
            raise ValueError(f"Unexpected upstream source: {before!r}")
        text = text.replace(before, after)
    path.write_text(text)


if __name__ == "__main__":
    main()
