from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path

DB_PATH = Path("/opt/npm/data/database.sqlite")
DOMAIN = "pf.rsqaured.kr"
FORWARD_HOST = "127.0.0.1"
FORWARD_PORT = 8781


def main() -> None:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT id FROM proxy_host WHERE is_deleted = 0 AND domain_names = ?", (json.dumps([DOMAIN]),))
    row = cur.fetchone()
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    if row:
        cur.execute(
            """
            UPDATE proxy_host
            SET modified_on = ?, forward_host = ?, forward_port = ?, forward_scheme = 'http', enabled = 1,
                ssl_forced = 0, block_exploits = 1, allow_websocket_upgrade = 1, access_list_id = 0,
                certificate_id = 0, caching_enabled = 0, hsts_enabled = 0, hsts_subdomains = 0,
                meta = ?, locations = '[]', advanced_config = '', trust_forwarded_proto = 0
            WHERE id = ?
            """,
            (now, FORWARD_HOST, FORWARD_PORT, json.dumps({"nginx_online": False, "nginx_err": None}), row[0]),
        )
        print(f"updated proxy_host id={row[0]} for {DOMAIN}")
    else:
        cur.execute(
            """
            INSERT INTO proxy_host (
                created_on, modified_on, owner_user_id, is_deleted, domain_names,
                forward_host, forward_port, access_list_id, certificate_id, ssl_forced,
                caching_enabled, block_exploits, advanced_config, meta,
                allow_websocket_upgrade, http2_support, forward_scheme, enabled,
                locations, hsts_enabled, hsts_subdomains, trust_forwarded_proto
            ) VALUES (?, ?, 1, 0, ?, ?, ?, 0, 0, 0, 0, 1, '', ?, 1, 0, 'http', 1, '[]', 0, 0, 0)
            """,
            (now, now, json.dumps([DOMAIN]), FORWARD_HOST, FORWARD_PORT, json.dumps({"nginx_online": False, "nginx_err": None})),
        )
        print(f"inserted proxy_host id={cur.lastrowid} for {DOMAIN}")
    conn.commit()
    conn.close()


if __name__ == "__main__":
    main()
