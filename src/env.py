"""Load KEY=VALUE lines from a local .env file into os.environ.

Variables already set in the environment win over the file. Blank lines and
lines starting with # are skipped; values may be wrapped in quotes.
"""

import os


def load_env(path):
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = (s.strip() for s in line.split("=", 1))
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
                value = value[1:-1]
            if key and value and key not in os.environ:
                os.environ[key] = value
