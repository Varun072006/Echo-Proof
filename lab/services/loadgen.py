"""Continuous real HTTP load generator targeting sandbox gateway."""

from __future__ import annotations

import os
import time

import httpx

TARGET_URL = os.environ.get("TARGET_URL", "http://gateway:8001/api/order")
RPS = float(os.environ.get("LOADGEN_RPS", "2.0"))
INTERVAL = 1.0 / max(0.2, RPS)


def main() -> None:
    print(f"Starting loadgen target={TARGET_URL} rps={RPS}", flush=True)
    with httpx.Client(timeout=4.0) as client:
        while True:
            t0 = time.monotonic()
            try:
                resp = client.get(TARGET_URL)
                if resp.status_code >= 500:
                    print(f"loadgen status={resp.status_code}", flush=True)
            except Exception as exc:
                print(f"loadgen error={type(exc).__name__}", flush=True)
            elapsed = time.monotonic() - t0
            time.sleep(max(0.05, INTERVAL - elapsed))


if __name__ == "__main__":
    main()
