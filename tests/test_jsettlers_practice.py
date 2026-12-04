"""Exercise the installed desktop backend with the same worker used by Practice."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest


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
        ],
        check=True,
    )
    return root, os.pathsep.join(map(str, (tmp_path, jar)))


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
        env={**os.environ, "PYTHONPATH": str(root / "src")},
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
