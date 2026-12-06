#!/usr/bin/env python
import os
import sys
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parent.parent
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))


def _force_test_isolation(argv):
    if len(argv) > 1 and argv[1] == "test":
        os.environ.update(
            {
                "EVENT_BUS": "memory",
                "DB_ENGINE": "sqlite",
                "SQLITE_PATH": ":memory:",
            }
        )


def main():
    _force_test_isolation(sys.argv)
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    from django.core.management import execute_from_command_line

    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
