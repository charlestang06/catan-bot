"""Start the native worker for a JSettlers desktop or browser Practice seat."""
import os
import sys

from . import compact256_runtime as runtime

PRACTICE_PIN = "3dbfdc89e6960fdded77fe20cb0923ee84c90f4a0469dc34d05e43171523d009"


def installed_package(base):
    return base.with_name(base.name + "-practice-bank")


def practice_command():
    base = runtime._configuration()
    package = installed_package(base)
    if package.exists() or package.is_symlink():
        runtime._verified_identity(package, PRACTICE_PIN)
        print(f"Practice Compact256 manifest {PRACTICE_PIN}", file=sys.stderr, flush=True)
    else:
        # Existing stock installations can still play before the Practice worker is installed.
        print("Using stock Compact256 port search. Install the Practice bank-search worker for menu-aware search.",
              file=sys.stderr, flush=True)
        runtime.compact_identity(base)
        package = base
    return runtime.worker_command(package)


if __name__ == "__main__":
    argv = practice_command()
    os.execv(argv[0], argv)
