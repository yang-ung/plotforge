"""List or restore earlier copies of one account's saved works.

Stop the app first (`docker compose stop plotforge`): a running app keeps its data in memory
and would write it back over the restored copy on the next save. Then, inside the image:

    docker compose run --rm plotforge python scripts/restore_history.py owner@example.com
    docker compose run --rm plotforge python scripts/restore_history.py owner@example.com 42

Use `-` instead of an email for the single-user data (login off).
"""

from __future__ import annotations

import sys

from plotforge import storage


def _owner(who: str) -> str:
    if who == "-":
        return storage.SINGLE_USER
    path = storage.database_path()
    if not path or not path.exists():
        sys.exit("No database found. Is the data directory mounted?")
    with storage.transaction(path) as connection:
        row = connection.execute("SELECT id FROM users WHERE email = ?", (who.strip().lower(),)).fetchone()
    if row is None:
        sys.exit(f"No account with email {who}")
    return row["id"]


def main(argv: list[str]) -> None:
    if not argv:
        sys.exit(__doc__)
    owner = _owner(argv[0])
    if len(argv) == 1:
        for entry in storage.history(owner):
            print(f"{entry['id']:>6}  {entry['saved_at']}  {entry['size']:>10,} bytes")
        return
    if storage.restore_history(owner, int(argv[1])) is None:
        sys.exit(f"No copy {argv[1]} for {argv[0]}")
    print("Restored. Start the app again: docker compose start plotforge")


if __name__ == "__main__":
    main(sys.argv[1:])
