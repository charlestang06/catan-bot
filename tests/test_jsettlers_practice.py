"""Exercise the installed desktop backend with the same worker used by Practice."""

import gzip
import hashlib
import json
import os
import runpy
import shutil
import subprocess
import sys
from itertools import pairwise
from pathlib import Path
from zipfile import ZipFile

import pytest

V10_PRACTICE_BASE = "v9-neural-economic-value+robber-forecast+discard-value+v10-opening-market+v10-race+v10-contingent-market"


def test_published_native_source_and_game_receipts():
    studies = Path(__file__).resolve().parents[1] / "docs/experiments"
    original = studies / "dynamic-market-arena/native"
    report = runpy.run_path(str(original / "audit.py"))["report"]
    for path, opponent in (
        (original, "v9-dynamic"),
        (studies / "negotiated-pricing/native", "v9-negotiated"),
    ):
        receipt = json.loads((path / "receipt.json").read_text())
        actual = report(
            gzip.decompress((path / "public-replay.jsonl.gz").read_bytes()),
            gzip.decompress((path / "server.log.gz").read_bytes()),
            receipt["source"],
            opponent=opponent,
        )
        assert json.loads(json.dumps(actual)) == receipt
    published = json.loads((original / "receipt.json").read_text())["source"]["files"]
    with ZipFile(original.parent / "reference/purchase-market-v1-native-sources.zip") as archive:
        assert sorted(archive.namelist()) == sorted(published)
        assert all(
            hashlib.sha256(archive.read(path)).hexdigest() == digest
            for path, digest in published.items()
        )


@pytest.fixture(scope="module")
def practice_client(tmp_path_factory):
    tmp_path = tmp_path_factory.mktemp("jsettlers-classes")
    root = Path(__file__).resolve().parents[1]
    jar = Path(os.environ.get("JSETTLERS_JAR", root / "runs/jsettlers/jsettlers-2.6.10-full.jar"))
    if not jar.is_file() or not shutil.which("javac") or not shutil.which("java"):
        pytest.skip("requires the optional JSettlers2 desktop client and a JDK")
    adapter = root / "integrations/jsettlers"
    subprocess.run(
        [
            "javac",
            "--release",
            "8",
            "-cp",
            str(jar),
            "-d",
            str(tmp_path),
            *sorted((adapter / "java/colonist/jsettlers").glob("*.java")),
            adapter / "test/soc/robot/PracticePlannerTest.java",
            adapter / "test/soc/server/PracticeReplayTest.java",
            adapter / "test/colonist/jsettlers/MarketRepliesTest.java",
            adapter / "test/colonist/jsettlers/ForecastMessagesTest.java",
        ],
        check=True,
    )
    return root, os.pathsep.join(map(str, (tmp_path, jar)))


def test_hand_forecast_native_receipts(practice_client):
    _, classpath = practice_client
    subprocess.run(["java", "-cp", classpath, "colonist.jsettlers.ForecastMessagesTest"], check=True)


def test_dynamic_quote_native_receipts(practice_client):
    _, classpath = practice_client
    subprocess.run(["java", "-cp", classpath, "colonist.jsettlers.MarketRepliesTest"], check=True)


@pytest.mark.gameplay
@pytest.mark.parametrize("opponent", ["v9-directed", "v9-robber-neural-value"])
def test_directed_v9_learns_a_native_recipient_reply_once(practice_client, opponent):
    root, classpath = practice_client
    result = subprocess.run(
        [
            "java",
            f"-Dcatan.python={sys.executable}",
            "-cp",
            classpath,
            "soc.robot.PracticePlannerTest",
            "directed-reply",
        ],
        cwd=root,
        env={
            **os.environ,
            "PYTHONPATH": str(root / "src"),
            "CATAN_PRACTICE_OPPONENT": opponent,
            "CATAN_TRACE": "true",
        },
        capture_output=True,
        text=True,
        timeout=120,
        check=True,
    )
    assert "fell back" not in result.stderr
    replies = [s for s in result.stderr.splitlines() if s.startswith("Catan Practice trade reply")]
    assert len(replies) == 1 and replies[0].endswith("proposer=0 recipient=1 outcome=reject")


@pytest.mark.gameplay
@pytest.mark.parametrize(
    ("args", "model", "pricing"),
    [
        (("--dynamic-trading",), "v9-neural-economic-value+robber-forecast+discard-value", "v1"),
        (("--v9",), "v9-neural-economic-value+robber-forecast+discard-value", "v1"),
        (("--v9-dynamic-control",), "public-planner-v9", "v1"),
        (("--dynamic-v1",), "public-planner-v9", "v1"),
        (("--negotiated-pricing",), "public-planner-v9", "v2"),
        (("--v9-discard-heuristic",), "v9-neural-economic-value+robber-forecast", "v1"),
        (("--v9-discard-value",), "v9-neural-economic-value+robber-forecast+discard-value", "v1"),
        (("--v9-discard-search",), "v9-neural-economic-value+robber-forecast+discard-search", "v1"),
        (("--learned-contests",), "public-planner-v9+v9-learned-contest", "v1"),
        (("--v10-joke",), "public-planner-v9", "v1+v10-joke"),
    ],
    ids=["explicit", "v9", "original", "direct-price", "negotiated",
         "discard-heuristic", "discard-value", "discard-search", "learned-contests", "v10-joke"],
)
def test_practice_trades_with_two_sellers_then_builds(
    practice_client, tmp_path, args, model, pricing
):
    coalition = args == ("--v10-joke",)
    case = "coalition-city" if coalition else "dynamic-city"
    root, classpath = practice_client
    adapter = tmp_path / "integrations/jsettlers"
    adapter.mkdir(parents=True)
    for name in ("play.sh", "java"):
        (adapter / name).symlink_to(root / "integrations/jsettlers" / name)
    (tmp_path / "src").symlink_to(root / "src")
    java = tmp_path / "java"
    java.write_text(
        f"#!{sys.executable}\n"
        "import os, sys\n"
        "args = sys.argv[1:]\n"
        "assert args[-1] == 'soc.client.PlannerPractice'\n"
        f"args[args.index('-cp') + 1] += {os.pathsep + classpath!r}\n"
        f"args[-1:] = ['soc.robot.PracticePlannerTest', {case!r}]\n"
        f"os.execv({shutil.which('java')!r}, ['java', *args])\n"
    )
    java.chmod(0o755)
    result = subprocess.run(
        [adapter / "play.sh", "--desktop", *args],
        check=False,
        env={
            **os.environ,
            "PATH": os.pathsep.join((str(tmp_path), os.environ["PATH"])),
            "JSETTLERS_JAR": classpath.split(os.pathsep)[-1],
            "CATAN_PYTHON": sys.executable,
            "CATAN_TRACE": "true",
        },
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "fell back" not in result.stderr
    assert f"policy=DesktopMarketPolicy model={model}+purchase-market-{pricing}" in result.stderr
    assert result.stderr.count("OFFER_TRADE") == (3 if coalition else 2)
    assert "BUILD_CITY" in result.stderr
    if coalition:
        assert "V10 Joke carry: focal (seat 0) vs opponent3" in result.stderr
        assert result.stderr.count("ACCEPT_TRADE") == 3
        assert "REJECT_TRADE" in result.stderr
    else:
        assert result.stderr.count("DISCARD_RESOURCE") == 4


@pytest.mark.gameplay
@pytest.mark.parametrize(
    ("args", "expected", "model"),
    [
        ([], "DesktopMarketPolicy", "v9-neural-economic-value+robber-forecast+discard-value+opponent-specific-premium-ladder"),
        (["--v10-ladder"], "DesktopMarketPolicy", "v9-neural-economic-value+robber-forecast+discard-value+multi-offer-premium-ladder"),
        (["--v10-pilot"], "DesktopMarketPolicy", V10_PRACTICE_BASE),
        (["--v9-hand-forecast"], "DesktopMarketPolicy", "v9-neural-economic-value+robber-forecast+discard-value+purchase-market-v1+hand-forecast"),
        (["--v10"], "DesktopMarketPolicy", "v9-neural-economic-value+robber-forecast+discard-value+opponent-specific-premium-ladder"),
        (["--v10-hand-forecast"], "DesktopMarketPolicy", V10_PRACTICE_BASE + "+forecast-hands"),
        (["--v10-joint-hand-forecast"], "DesktopMarketPolicy", V10_PRACTICE_BASE + "+hand-forecast"),
        (["--v10-stock-hands"], "DesktopMarketPolicy", V10_PRACTICE_BASE),
        (["--v10-ladder-forecast"], "DesktopMarketPolicy", "v9-neural-economic-value+robber-forecast+discard-value+multi-offer-premium-ladder+forecast-hands"),
        (["--v8"], "PlannerPolicy", "public-planner-v8"),
        (["--human-trained"], "HumanTournamentPolicy", "human-tournament-v2"),
        (["--v9-directed"], "V9Policy", "public-planner-v9"),
        (["--v9-robber"], "RobberPolicy", "public-planner-v9+robber-forecast"),
        (["--v9-neural-value"], "NeuralValuePolicy", "v9-neural-economic-value"),
        (
            ["--v9-robber-neural-value"],
            "RobberNeuralValuePolicy",
            "v9-neural-economic-value+robber-forecast",
        ),
    ],
)
def test_launcher_selects_the_policy_for_each_practice_opponent(
    practice_client, tmp_path, args, expected, model
):
    root, classpath = practice_client
    adapter = tmp_path / "integrations/jsettlers"
    adapter.mkdir(parents=True)
    for name in ("play.sh", "java"):
        (adapter / name).symlink_to(root / "integrations/jsettlers" / name)
    (tmp_path / "src").symlink_to(root / "src")

    # Replace only the Swing entry point. Compile the real adapter and run three
    # actual seats through the normal Java bridge and its selected Python worker.
    java = tmp_path / "java"
    real_java = shutil.which("java")
    java.write_text(
        f"#!{sys.executable}\n"
        "import os, sys\n"
        "args = sys.argv[1:]\n"
        "assert args[-1] == 'soc.client.PlannerPractice'\n"
        f"args[args.index('-cp') + 1] += {os.pathsep + classpath!r}\n"
        "args[-1:] = ['soc.robot.PracticePlannerTest', 'three-openings']\n"
        f"os.execv({real_java!r}, [{real_java!r}, *args])\n"
    )
    java.chmod(0o755)
    python = sys.executable
    check_stream = not args or args[0].startswith("--v10") or args == ["--v9-hand-forecast"]
    human_trained = args == ["--human-trained"]
    if human_trained:
        # Observe the real model's prediction on the worker's funded JSettlers
        # menu. A legal V8/fallback move by itself would not exercise the fit.
        python = tmp_path / "observed-python"
        python.write_text(
            f"#!{sys.executable}\n"
            "from colonist_rl.adapters import jsettlers\n"
            "from colonist_rl.planner import human_opponent\n"
            "import sys\n"
            "predict = human_opponent.spending_kind\n"
            "def observe(view):\n"
            "    kind = predict(view)\n"
            "    if kind and {a.kind for a in view.legal_actions} == {'END_TURN', 'BUY_DEVELOPMENT_CARD'}:\n"
            "        assert kind in ('END_TURN', 'BUY_DEVELOPMENT_CARD')\n"
            "        print('Practice fixture spending prediction', kind, file=sys.stderr)\n"
            "    return kind\n"
            "human_opponent.spending_kind = observe\n"
            "jsettlers.main()\n"
        )
        python.chmod(0o755)
    elif check_stream:
        # The selected Python model and the Java evidence queue must agree.
        # Missing packets make even a forecast-capable worker use its fallback hands.
        expected_stream = bool(args) and args[0] in {
            "--v9-hand-forecast", "--v10-hand-forecast", "--v10-joint-hand-forecast",
            "--v10-ladder-forecast",
        }
        python = tmp_path / "check-forecast-stream"
        python.write_text(
            f"#!{sys.executable}\n"
            "from colonist_rl.adapters import jsettlers, jsettlers_market\n"
            "import sys\n"
            "choose = jsettlers_market.DesktopMarketPolicy.choose\n"
            "def observed(self, packet):\n"
            f"    assert (len(packet) == 25) == (self.session.forecast is not None) == {expected_stream}\n"
            "    print('Practice fixture verified forecast stream', file=sys.stderr)\n"
            "    return choose(self, packet)\n"
            "jsettlers_market.DesktopMarketPolicy.choose = observed\n"
            "jsettlers.main()\n"
        )
        python.chmod(0o755)
    result = subprocess.run(
        [str(adapter / "play.sh"), "--desktop", *args],
        check=False,
        env={
            **os.environ,
            "PATH": os.pathsep.join((str(tmp_path), os.environ["PATH"])),
            "JSETTLERS_JAR": classpath.split(os.pathsep)[-1],
            "CATAN_PYTHON": str(python),
        },
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr
    assert "fell back to JSettlers" not in result.stderr
    selected = [s for s in result.stderr.splitlines() if s.startswith("Catan Practice seat=")]
    assert len(selected) == 3
    assert all(
        message.startswith(f"Catan Practice seat={seat} policy={expected} model={model}")
        for seat, message in enumerate(selected)
    )
    if human_trained:
        assert "Practice fixture spending prediction" in result.stderr
    elif check_stream:
        assert all(message.endswith(f"model={model}") for message in selected)
        assert "Practice fixture verified forecast stream" in result.stderr


def test_launcher_rejects_unrecognized_options_before_startup():
    launcher = Path(__file__).resolve().parents[1] / "integrations/jsettlers/play.sh"
    result = subprocess.run([launcher, "--unknown"], check=False, capture_output=True, text=True)
    assert result.returncode == 2 and "--human-trained" in result.stderr


@pytest.mark.gameplay
@pytest.mark.parametrize(
    "opponent",
    [
        None,
        "v9-dynamic",
        "v10",
        "v10-pilot",
        "v9-dynamic-control",
        "v9-negotiated",
        "v9-learned-contest",
        "human-trained",
        "v8",
        "v9-directed",
        "v9-robber",
        "v9-neural-value",
        "v9-robber-neural-value",
    ],
)
def test_public_replay_records_completed_human_trade(practice_client, tmp_path, opponent):
    root, classpath = practice_client
    env = os.environ.copy()
    if opponent is None:
        env.pop("CATAN_PRACTICE_OPPONENT", None)
    else:
        env["CATAN_PRACTICE_OPPONENT"] = opponent
    subprocess.run(
        ["java", "-cp", classpath, "soc.server.PracticeReplayTest", str(tmp_path)],
        env=env,
        cwd=root,
        check=True,
        timeout=30,
    )
    (replay,) = tmp_path.glob("practice-*.jsonl")
    rows = [json.loads(line) for line in replay.read_text().splitlines()]
    start = rows[0]
    assert start["type"] == "start" and start["robots"] == [True, False, True, True]
    assert start["practice_opponent"] == (opponent or "v10")
    assert len(start["tiles"]) == 19 and len(start["ports"]) == 9
    assert len({edge for edge, _, _ in start["edges"]}) == 72
    offer, trade = rows[-2:]
    assert [offer["type"], trade["type"]] == ["offer", "trade"]
    assert offer["to"] == [False, False, True, False]
    assert trade["active"] == trade["seat"] == 1 and trade["partner"] == 2
    assert trade["give"] == [0, 0, 0, 0, 1] and trade["get"] == [0, 0, 0, 1, 0]
    assert trade["lengths"] == [0, 0, 0, 0]


@pytest.mark.gameplay
@pytest.mark.parametrize("case", ["pre-roll-roads", "winning-city-trade", "failed-worker-trades"])
def test_practice_decision(practice_client, case, tmp_path):
    root, classpath = practice_client
    worker = tmp_path / "missing-python" if case == "failed-worker-trades" else sys.executable
    result = subprocess.run(
        [
            "java",
            f"-Dcatan.python={worker}",
            "-Dcatan.trace=true",
            "-cp",
            classpath,
            "soc.robot.PracticePlannerTest",
            case,
        ],
        cwd=root,
        env={**os.environ, "PYTHONPATH": str(root / "src"), "CATAN_PRACTICE_OPPONENT": "v8"},
        check=False,
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert ("fell back to JSettlers" in result.stderr) == (case == "failed-worker-trades")
    if case == "winning-city-trade":
        replies = [
            s.split()[3] for s in result.stderr.splitlines() if s.startswith("Catan Agent focal ")
        ]
        assert replies == ["REJECT_TRADE", "ACCEPT_TRADE", "REJECT_TRADE", "REJECT_TRADE"]


@pytest.mark.gameplay
@pytest.mark.parametrize(
    ("opponent", "pinned", "expected_remaining"),
    [
        ("v8", False, 0),
        ("v9-dynamic", False, 0),
        ("v9-dynamic-control", True, 0),
        ("v9-dynamic", True, None),
    ],
)
def test_practice_worker_receives_public_card_and_spending_history(
    practice_client, tmp_path, opponent, pinned, expected_remaining
):
    root, classpath = practice_client
    capture = tmp_path / "view.json"
    worker = tmp_path / "observed-worker"
    worker.write_text(
        f"#!{sys.executable}\n"
        "import json, os\n"
        "from dataclasses import asdict\n"
        "from colonist_rl.adapters import jsettlers\n"
        "trace = jsettlers._Session._trace_hidden_vp\n"
        "def observe(self, view, native):\n"
        "    with open(os.environ['PRACTICE_TEST_CAPTURE'], 'w') as out:\n"
        "        json.dump([view.player_id, view.development, [asdict(e) for e in view.events], "
        "view.development_cards_remaining], out)\n"
        "    return trace(self, view, native)\n"
        "jsettlers._Session._trace_hidden_vp = observe\n"
        "jsettlers.main()\n"
    )
    worker.chmod(0o755)
    run = subprocess.run(
        [
            "java",
            f"-Dcatan.python={worker}",
            *(["-Dcatan.dynamicWorker=archived-worker.py"] if pinned else []),
            "-cp",
            classpath,
            "soc.robot.PracticePlannerTest",
            "development-history",
        ],
        cwd=root,
        env={
            **os.environ,
            "PYTHONPATH": str(root / "src"),
            "CATAN_PRACTICE_OPPONENT": opponent,
            "PRACTICE_TEST_CAPTURE": str(capture),
            "CATAN_TRACE": "true",
        },
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert "Catan public VP estimate turn=" in run.stderr
    assert "seat=0 held=1 VP_per_card=" in run.stderr
    assert "at_least_one_VP=" in run.stderr
    actor, own, events, remaining = json.loads(capture.read_text())
    assert remaining == expected_remaining
    assert (actor, own) == (2, [0, 0, 0, 0, 1])
    assert [e["actor"] for e in events if e["kind"] == "END_TURN"] == [2, 3, 0, 1] * 4
    relevant = [e for e in events if e["kind"] != "END_TURN"]
    assert [(e["kind"], e["actor"]) for e in relevant] == [
        ("BUY_DEVELOPMENT_CARD", 0),
        ("BUY_DEVELOPMENT_CARD", 0),
        ("BUY_DEVELOPMENT_CARD", 2),
        ("PLAY_KNIGHT_CARD", 0),
        ("BUILD_ROAD", 0),
        ("BUILD_SETTLEMENT", 0),
        ("BUILD_CITY", 0),
    ]
    assert all(e["resource"] is None for e in events)
    assert [e["give"] for e in relevant] == [
        [0, 0, 1, 1, 1],
        [0, 0, 1, 1, 1],
        [0, 0, 1, 1, 1],
        [0] * 5,
        [1, 1, 0, 0, 0],
        [1, 1, 1, 1, 0],
        [0, 0, 0, 2, 3],
    ]
    assert all(a["sequence"] < b["sequence"] for a, b in pairwise(events))
