"""The file-based restart handshake shared by the bridge and its worker."""

from pathlib import Path

ENDPOINT_ENV = "CATAN_BOT_BRIDGE_ENDPOINT"
DIRECTORY_ENV = "CATAN_BOT_BRIDGE_DIRECTORY"
REPEAT_ENV = "CATAN_BOT_BRIDGE_REPEAT"
RETRY_ENV = "CATAN_BOT_BRIDGE_RETRY"
RELOAD_EXIT = 75
QUEUED_EXIT = 76
BLOCKED_INPUT_EXIT = 77
REQUEUE_RETRY_EXIT = 78
ATTACH_RETRY_EXIT = 79


class WorkerCheckpoint:
    def __init__(self, directory: Path):
        self.request = directory / "reload"
        self.match = directory / "match"
        self.archive = directory / "archive.json"
        self.completed_match = directory / "completed-match"
        self.queued = directory / "queued"
        self.review = directory / "review"

    @staticmethod
    def write(path: Path, value: str):
        staged = path.with_suffix(".tmp")
        staged.write_text(value)
        staged.replace(path)
