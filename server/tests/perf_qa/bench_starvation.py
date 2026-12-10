"""QA-PERF: влияние одного тяжёлого запроса (по умолчанию /stock) на остальные запросы того же процесса uvicorn.

Пока идёт тяжёлый запрос, раз в секунду меряем /v1/health и тёплый /overview?period=7d.
Запуск: .venv\\Scripts\\python.exe tests/perf_qa/bench_starvation.py --shop C:/.../shop.json --heavy stock
"""

from __future__ import annotations

import argparse
import json
import threading
import time
from pathlib import Path

import httpx


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--shop", required=True)
    ap.add_argument("--base", default="http://127.0.0.1:8010")
    ap.add_argument("--heavy", default="stock")
    args = ap.parse_args()
    info = json.loads(Path(args.shop).read_text(encoding="utf-8"))
    h = {"Authorization": f"Bearer {info['access_token']}"}
    sid = info["shop_id"]
    with httpx.Client(base_url=args.base, headers=h, timeout=600) as c:
        c.get(f"/v1/shops/{sid}/overview?period=7d")  # прогрев
        t0 = time.perf_counter()
        c.get("/v1/health")
        base_health = time.perf_counter() - t0
        t0 = time.perf_counter()
        c.get(f"/v1/shops/{sid}/overview?period=7d")
        base_ov = time.perf_counter() - t0
        done = {"t": None, "status": None}

        def heavy():
            t = time.perf_counter()
            with httpx.Client(base_url=args.base, headers=h, timeout=600) as c2:
                r = c2.get(f"/v1/shops/{sid}/{args.heavy}")
            done["t"], done["status"] = time.perf_counter() - t, r.status_code

        th = threading.Thread(target=heavy)
        th.start()
        health, ov = [], []
        while th.is_alive():
            time.sleep(1)
            t = time.perf_counter()
            c.get("/v1/health")
            health.append(time.perf_counter() - t)
            t = time.perf_counter()
            c.get(f"/v1/shops/{sid}/overview?period=7d")
            ov.append(time.perf_counter() - t)
        th.join()
    mx = lambda v: max(v) * 1000 if v else 0  # noqa: E731
    md = lambda v: sorted(v)[len(v) // 2] * 1000 if v else 0  # noqa: E731
    print(f"тяжёлый /{args.heavy}: {done['t']:.1f} с, код {done['status']}")
    print(f"до: health {base_health*1000:.0f} мс, overview(тёплый) {base_ov*1000:.0f} мс")
    print(f"во время ({len(health)} замеров): health медиана {md(health):.0f} / макс {mx(health):.0f} мс; "
          f"overview медиана {md(ov):.0f} / макс {mx(ov):.0f} мс")


if __name__ == "__main__":
    main()
