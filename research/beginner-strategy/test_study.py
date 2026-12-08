"""Focused checks for the frozen opening interventions and market denominators."""

from types import SimpleNamespace as Obj
import unittest

from pairs import paper_choice
from project import DATA, audit, digest
from analysis import HUMAN, estimates, opening_tables, paired_tables, readlines


class Interventions(unittest.TestCase):
    def test_fourth_player_swaps_entire_pairs(self):
        setup = [[0, "BUILD_ROAD", 0, 0, None] for _ in range(16)]
        setup[6:10] = [
            [3, "BUILD_SETTLEMENT", 10, 10, None],
            [3, "BUILD_ROAD", 31, 31, None],
            [3, "BUILD_SETTLEMENT", 20, 20, None],
            [3, "BUILD_ROAD", 45, 45, None],
        ]
        board = {
            "tiles": [{"resource": "WOOD"}, {"resource": "BRICK"}, {"resource": "ORE"}],
            "tile_vertices": [[10], [10], [20]],
        }
        row = {"seat": 3, "paper": {"setup": setup, "board": board}}
        self.assertEqual((True, [20, 45, 10, 31]), paper_choice(row))
        board["tile_vertices"][1].append(20)
        board["tile_vertices"][0].append(20)
        self.assertEqual((False, None), paper_choice(row))

    def test_first_pick_counts_dice_multiplicities_and_keeps_stock_tie(self):
        from colonist_rl.beginner_recorder import first_pick
        from colonist_rl.contracts import Action

        tiles = [
            Obj(id=0, number=6, resource="BRICK"),
            Obj(id=1, number=2, resource="WOOD"),
            Obj(id=2, number=8, resource="WOOD"),
            Obj(id=3, number=10, resource="ORE"),
        ]
        view = Obj(
            player_id=0,
            buildings=[Obj(vertex=0, owner=0)],
            robber_tile=99,
            board=Obj(tiles=tiles, tile_vertices=[[0], [1], [2], [3]]),
            legal_actions=[Action("BUILD_SETTLEMENT", target=i) for i in (1, 2, 3)],
        )
        # Both wood grants need the first site's 6; keep the stock site on that tie.
        self.assertEqual(view.legal_actions[1], first_pick(view, view.legal_actions[1]))
        self.assertEqual(view.legal_actions[0], first_pick(view, view.legal_actions[2]))

    def test_full_offer_logs_match_referee(self):
        rows = readlines(DATA / "observed.jsonl.gz")
        self.assertEqual(64, len(rows))
        for r in rows:
            audit(r)
        row = next(r for r in rows if r["focal_offers_accepted"])
        deal = next(d for d in row["paper"]["deals"] if d["owner"] == row["seat"] and d["payment"])
        deal["payment"][1][0] += 1
        with self.assertRaises(AssertionError):
            audit(row)

    def test_fourth_seat_championship_counts(self):
        drafts = {g["id"]: g for g in readlines(HUMAN / "champs-s35-d1-openings.jsonl.gz")}
        human = readlines(HUMAN / "champs-s35-d1.jsonl.gz")[1:]
        tables, _ = opening_tables([], [], human, drafts)
        rows = tables["grant_order"]
        self.assertEqual(sum(r["games"] for r in rows), 105)
        exclusive = [
            r for r in rows if r["actual_order_funds_road"] != r["reverse_order_funds_road"]
        ]
        self.assertEqual([r["games"] for r in exclusive], [50, 2])

    def test_prices_count_trades_and_boards_separately(self):
        points = [(1, 2), (1, 2), (2, 1), (2, 1), (3, 0.5), (3, 0.5), (4, 1), (4, 1)]
        key = ("V13", "wood", "1–5")
        boards = {("V13", "1–5"): {1, 2, 3, 4, 5}}
        [r] = estimates({key: points}, boards, boards)
        self.assertEqual((r["observations"], r["boards"], r["boards_still_playing"]), (8, 4, 5))
        self.assertEqual(r["mean"], 1.125)
        self.assertTrue(r["draw"])
        self.assertLess(r["low"], r["mean"])
        self.assertGreater(r["high"], r["mean"])
        [sparse] = estimates({key: points[:-1]}, boards, boards)
        self.assertFalse(sparse["draw"])

    def test_seats_boards_and_shared_continuations(self):
        old = readlines(DATA / "released.jsonl.gz")
        obs = readlines(DATA / "observed.jsonl.gz")
        pairs = readlines(DATA / "pairs.jsonl.gz")
        self.assertEqual((752, 64, 128), (len(old), len(obs), len(pairs)))
        self.assertFalse({r["board_seed"] for r in old} & {r["board_seed"] for r in obs})
        self.assertFalse({r["board_seed"] for r in old + obs} & {r["board"] for r in pairs})
        for r in pairs:
            self.assertTrue(r["stock"]["terminated"] and r["alternative"]["terminated"])
            self.assertEqual(r["keys"][0] == r["keys"][1], not r["changed"])
            if not r["changed"]:
                self.assertEqual(r["stock"], r["alternative"])
        tables = paired_tables(pairs)
        for arm in ("stock", "alternative"):
            self.assertEqual(sum(row[arm] for row in tables["first_hand"]), 64)
        for row in tables["paired"]:
            self.assertEqual(row["alternative"] - row["stock"], row["gains"] - row["losses"])
        [enrolled] = readlines(DATA / "enrollment.jsonl.gz")
        for stage in enrolled["stages"]:
            identity = enrolled["identities"][stage["identity"]]
            self.assertEqual(
                digest({"identity": identity, "spec": stage["spec"]}), stage["manifest_sha256"]
            )
        keys = {key for stage in enrolled["stages"] for key in stage["blocks"].values()}
        self.assertTrue(all(key in keys for r in pairs for key in r["keys"]))


if __name__ == "__main__":
    unittest.main()
