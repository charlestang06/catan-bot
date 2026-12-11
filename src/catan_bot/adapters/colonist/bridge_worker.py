"""The file-based restart handshake shared by the bridge and its worker."""

from pathlib import Path

ENDPOINT_ENV = "CATAN_BOT_BRIDGE_ENDPOINT"
DIRECTORY_ENV = "CATAN_BOT_BRIDGE_DIRECTORY"
RELOAD_EXIT = 75


class WorkerCheckpoint:
    def __init__(self, directory: Path):
        self.request = directory / "reload"
        self.match = directory / "match"
        self.archive = directory / "archive.json"
