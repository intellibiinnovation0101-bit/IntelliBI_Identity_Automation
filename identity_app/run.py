"""Starts IntelliBI Identity:  python run.py   (HTTPS on port 8640 when certs/identity.crt + .key exist; see docs/)."""
from __future__ import annotations

import argparse
import logging
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import uvicorn  # noqa: E402

from identity.config import load_settings  # noqa: E402
from identity.server import create_app  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=None)
    ap.add_argument("--port", type=int, default=None)
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    s = load_settings(a.config)
    cert, key = s.path(s.tls_cert), s.path(s.tls_key)
    https = bool(s.tls_cert and os.path.exists(cert) and os.path.exists(key))
    if not https:
        s.cookie_secure = False
        logging.warning("No certificate found: serving plain HTTP (never use this on the office network).")
    uvicorn.run(create_app(s), host=s.host, port=a.port or s.port, ssl_certfile=cert if https else None, ssl_keyfile=key if https else None, log_level="info")


if __name__ == "__main__":
    main()
