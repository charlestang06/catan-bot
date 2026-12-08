"""Archived imports and commands should resolve the current implementation."""

import importlib
import subprocess
import sys


def test_archived_imports_share_module_and_class_identity():
    old = importlib.import_module("colonist_rl.adapters.observation_io")
    new = importlib.import_module("catan_bot.adapters.observation_io")
    assert old is new
    assert importlib.import_module("colonist_rl.contracts").Action is new.Action


def test_archived_research_module_command():
    result = subprocess.run(
        [sys.executable, "-m", "colonist_rl.v9_research", "--help"],
        capture_output=True, text=True, check=True,
    )
    assert "--manifest" in result.stdout
