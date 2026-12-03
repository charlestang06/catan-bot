"""Check the advertised release and independently summarize its public derivative.

Run with Python 3.9+ using only the standard library. Writes aggregate JSON to stdout.
No authentication, platform gameplay endpoints, or raw player histories are used.
"""

import csv
import hashlib
import io
import json
from collections import Counter
from datetime import datetime, timezone
from urllib.error import HTTPError
from urllib.request import Request, urlopen


API = "https://api.github.com/repos/"
FORK = "theocaplan-del/Catan-dataset"
PARENT = "OrgadYron/catan_43k_games_dataset"
ORIGINAL = "Catan-data/dataset"
DERIVATIVE = "adamliewehr/InfoVisFinalProj"
DERIVATIVE_REVISION = "ea49bbc63132a9d850ef9105a3d26db6fff7c097"
METADATA_LIMIT = 1024 * 1024
CSV_LIMIT = 16 * 1024 * 1024


def request(url, method="GET", limit=METADATA_LIMIT):
    req = Request(url, method=method, headers={"User-Agent": "Catan-publication-availability-audit/1.0"})
    try:
        with urlopen(req, timeout=30) as response:
            raw = response.read(limit + 1)
            if len(raw) > limit:
                raise ValueError(f"{url} exceeds {limit} bytes")
            return response.status, raw
    except HTTPError as exc:
        with exc:
            return exc.code, b""


def catalog(repo):
    url = f"{API}{repo}/releases"
    status, data = request(url)
    releases = json.loads(data) if status == 200 else []
    page = f"https://github.com/{repo}/releases"
    page_status, html = request(page)
    from html import unescape
    visible_empty = "aren’t any releases" in unescape(html.decode()).replace("'", "’")
    return {"url": url, "status": status, "html_page": page,
            "html_status": page_status, "html_reports_empty": visible_empty if page_status == 200 else None,
            "releases_on_first_page": len(releases) if status == 200 else None,
            "assets_on_first_page": [item["browser_download_url"] for release in releases for item in release["assets"]]}


def summarize_derivative():
    upstream = DERIVATIVE_REVISION
    path = "data/cleaned_games.csv"
    file_url = f"https://raw.githubusercontent.com/{DERIVATIVE}/{upstream}/{path}"
    status, raw = request(file_url, limit=CSV_LIMIT)
    if status != 200 or len(raw) != 12192359:
        raise ValueError(f"Unexpected derivative response (HTTP {status}, {len(raw)} bytes)")
    git_blob = hashlib.sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest()
    if git_blob != "3b23d1c231694d550d1350c63f97d7e2d280a12a":
        raise ValueError("Downloaded content differs from the named Git blob")
    reader = csv.DictReader(io.TextIOWrapper(io.BytesIO(raw), encoding="utf-8-sig", newline=""))
    identifiers = set()
    turn_counts = []
    ranked_seats = Counter()
    win_vp = Counter()
    with_trade = Counter()
    with_build = Counter()
    for row in reader:
        identifiers.add(row["game_id"])
        turn_counts.append(int(row["totalTurnCount"]))
        present_ranks = sum(bool(row[f"rank{rank}_total_vp"]) for rank in range(1, 5))
        ranked_seats[present_ranks] += 1
        win_vp[int(row["rank1_total_vp"])] += 1
        for field in ("proposedTrades", "successfulTrades"):
            with_trade[field] += any(int(row[f"rank{rank}_{field}"]) > 0 for rank in range(1, 5))
        with_build["one_or_more_cities_at_end"] += any(int(row[f"rank{rank}_cities"]) > 0 for rank in range(1, 5))
    return {"source": f"https://github.com/{DERIVATIVE}/blob/{upstream}/{path}", "fetch_url": file_url, "commit": upstream,
            "file": path, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(), "git_blob_sha1": git_blob,
            "rows": len(turn_counts), "unique_game_ids": len(identifiers), "columns": reader.fieldnames,
            "rows_by_number_of_populated_finish_ranks": dict(sorted(ranked_seats.items())),
            "rank1_vp_histogram": dict(sorted(win_vp.items())),
            "turn_count_range": [min(turn_counts), max(turn_counts)], "rows_with_nonzero_trade_total": dict(with_trade),
            "rows_with_end_state_build": dict(with_build),
            "scope": "Full-game totals indexed by finish rank. The file has no draft seat, action order, offer terms, reply labels, or tournament fields."}


def main():
    readme_url = f"https://raw.githubusercontent.com/{PARENT}/main/README.md"
    readme_status, readme = request(readme_url)
    advertised = "https://github.com/Catan-data/dataset/releases/latest"
    if readme_status != 200 or advertised.encode() not in readme or b"research and educational purposes only" not in readme:
        raise ValueError("README or its advertised release target changed; recheck manually")
    result = {
        "checked_utc": datetime.now(timezone.utc).isoformat(),
        "advertised_github_readme": {"url": readme_url, "sha256": hashlib.sha256(readme).hexdigest(),
            "n_claimed": 43947, "use": "research and education only", "tournament_ids_documented": False,
            "claimed_events": ["building placed", "bank trade", "player trade", "development play/buy", "robber move", "winner"],
            "release_landing_page": advertised, "release_landing_page_status": request(advertised, method="HEAD")[0]},
        "catalogs": [catalog(repo) for repo in [ORIGINAL, PARENT, FORK]],
        "published_summaries": summarize_derivative(),
        "provenance": {
            "uploader_claim": "Finished four-player Colonist matches from top players. No tournament schedule, event IDs, match-time rank threshold or verified cohort identified.",
            "uploader_post": "https://www.reddit.com/r/Catan/comments/1qed7tu/i_analyzed_50000_games_of_catan_and_built_a_site/",
            "quality_concern": "One commenter questioned authenticity based on plotting a game. No identifiable trace or test accompanies their claim.",
            "quality_comment": "https://www.reddit.com/r/Catan/comments/1qed7tu/comment/op33tkj/",
            "downstream_validation": "Project reports filtering approximately 6–7% for player count, incomplete records or VP checks; it describes an error reported in the old README end-state section.",
            "downstream_readme": "https://github.com/adamliewehr/InfoVisFinalProj",
            "unresolved_release_report": "https://github.com/OrgadYron/catan_43k_games_dataset/pull/1",
            "historical_digest_citation": "https://hexn.brsm.dev/papers/StMarie2026-TwoPlayerCatan.pdf#page=14",
            "raw_sha256_reported_by_st_marie_not_verified": "fd8960ea49eec5c72cd281a9d77c58060f22b154a5181e6fca680b56deedf8a6",
            "raw_files_inspected": 0, "verified_tournament_games": 0,
            "raw_rules_seat_tournament_distributions": None,
        },
    }
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
