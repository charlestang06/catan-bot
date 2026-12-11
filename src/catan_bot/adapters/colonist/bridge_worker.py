"""The file-based restart handshake shared by the bridge and its worker."""

from pathlib import Path

ENDPOINT_ENV = "CATAN_BOT_BRIDGE_ENDPOINT"
DIRECTORY_ENV = "CATAN_BOT_BRIDGE_DIRECTORY"
REPEAT_ENV = "CATAN_BOT_BRIDGE_REPEAT"
RELOAD_EXIT = 75
QUEUED_EXIT = 76


class WorkerCheckpoint:
    def __init__(self, directory: Path):
        self.request = directory / "reload"
        self.match = directory / "match"
        self.archive = directory / "archive.json"
