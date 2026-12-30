"""One-time setup: write server/config.json with a fresh random auth_token.

Run from the repo root:  python3 scripts/make_config.py
Refuses to overwrite an existing config.json unless --force is passed.
"""
import json
import secrets
import sys
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parent.parent / "server"
CONFIG_PATH = SERVER_DIR / "config.json"


def main() -> int:
    force = "--force" in sys.argv
    if CONFIG_PATH.exists() and not force:
        print(f"{CONFIG_PATH} already exists; pass --force to overwrite")
        return 1
    cfg = {
        "host": "127.0.0.1",
        "port": 18900,
        "auth_token": secrets.token_urlsafe(32),
        "workspace_roots": [str(Path.home() / "Projects")],
    }
    CONFIG_PATH.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
    CONFIG_PATH.chmod(0o600)
    print(f"wrote {CONFIG_PATH} (auth_token generated, {len(cfg['auth_token'])} chars)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())