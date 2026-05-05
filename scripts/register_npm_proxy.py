from __future__ import annotations

from pathlib import Path

DOMAIN = "pf.rsquared.kr"
FORWARD_HOST = "plotforge"
FORWARD_PORT = 8000
CONF_PATH = Path("/opt/npm/data/nginx/proxy_host/plotforge_pf.conf")

CONF_TEMPLATE = f"""# ------------------------------------------------------------
# {DOMAIN} - PlotForge
# Managed manually by Hermes for Nginx Proxy Manager include loading.
# Add SSL later in NPM UI once DNS is live.
# ------------------------------------------------------------

server {{
  listen 80;
  listen [::]:80;
  server_name {DOMAIN};

  include conf.d/include/letsencrypt-acme-challenge.conf;
  include conf.d/include/block-exploits.conf;

  access_log /data/logs/proxy-host-plotforge_access.log proxy;
  error_log /data/logs/proxy-host-plotforge_error.log warn;

  location / {{
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection $http_connection;
    proxy_http_version 1.1;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Scheme $scheme;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_pass http://{FORWARD_HOST}:{FORWARD_PORT};
  }}
}}
"""


def main() -> None:
    CONF_PATH.write_text(CONF_TEMPLATE, encoding="utf-8")
    print(f"wrote {CONF_PATH}")


if __name__ == "__main__":
    main()
