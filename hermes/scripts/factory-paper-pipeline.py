#!/usr/bin/env python3
"""Paper pipeline for a Hermes no-agent cron job.

Hermes runs no-agent scripts only from ``$HERMES_HOME/scripts/``.
``factory hermes sync --apply`` copies this file there and replaces
``__FACTORY_ROOT__`` with the checkout path. The script forces paper mode
and never passes ``--live``.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

BAKED_ROOT = "__FACTORY_ROOT__"


def resolve_root() -> Path:
    if BAKED_ROOT.startswith("__") and BAKED_ROOT.endswith("__"):
        raw = os.environ.get("FACTORY_ROOT", "")
    else:
        raw = os.environ.get("FACTORY_ROOT", BAKED_ROOT)
    root = Path(raw).expanduser()
    if not raw or not (root / "pyproject.toml").is_file():
        print(
            "factory-paper-pipeline: set FACTORY_ROOT to the factory checkout, "
            "or run `factory hermes sync --apply` so this script has a baked path.",
            file=sys.stderr,
        )
        raise SystemExit(1)
    return root


def main() -> int:
    root = resolve_root()
    os.chdir(root)
    sys.path.insert(0, str(root))
    os.environ["FACTORY_LIVE"] = "0"
    os.environ["FACTORY_DB"] = str(root / "data" / "factory.db")
    from factory.cli import main as factory_main

    argv = ["pipeline", "--limit", "8"]
    if os.environ.get("FACTORY_OFFLINE") == "1":
        argv = ["pipeline", "--offline"]
    return factory_main(argv)


if __name__ == "__main__":
    raise SystemExit(main())
