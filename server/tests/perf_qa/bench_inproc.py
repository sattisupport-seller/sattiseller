"""QA-PERF: замер эндпоинтов в процессе (TestClient, без lifespan/планировщика) с подсчётом SQL-запросов.

Холодный замер — перед каждым вызовом reportcache.clear() (сбрасывает и снимок магазина, и кэш ответов).
Тёплый — повтор того же запроса (снимок и кэш ответа на минуту живы).
Медленные (> SLOW_S на первом холодном вызове) повторяются меньше раз.

Запуск из папки server (после gen_shop.py):
    $env:DATABASE_URL='sqlite:///C:/.../perf.db'
    .venv\\Scripts\\python.exe tests/perf_qa/bench_inproc.py --shop C:/.../shop.json --reps 5 --out C:/.../inproc.json
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import threading
import time
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("SATTI_IP_REQUESTS_PER_MINUTE", "0")

SLOW_S = 5.0


def pct(values: list[float], p: float) -> float:
    if not values:
        return float("nan")
    s = sorted(values)
    k = max(0, min(len(s) - 1, int(round(p / 100 * (len(s) - 1)))))
    return s[k]


class RssPeak:
    """Пиковая память процесса (RSS) во время вызова — опрос каждые 20 мс."""

    def __init__(self) -> None:
        import psutil

        self.proc = psutil.Process()
        self.peak = 0
        self._stop = threading.Event()

    def __enter__(self):
        self.base = self.proc.memory_info().rss
        self.peak = self.base
        self._t = threading.Thread(target=self._run, daemon=True)
        self._t.start()
        return self

    def _run(self):
        while not self._stop.is_set():
            self.peak = max(self.peak, self.proc.memory_info().rss)
            time.sleep(0.02)

    def __exit__(self, *exc):
        self._stop.set()
        self._t.join()
        self.peak = max(self.peak, self.proc.memory_info().rss)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--shop", required=True)
    ap.add_argument("--reps", type=int, default=5)
    ap.add_argument("--only", default=None, help="подстрока имени эндпоинта")
    ap.add_argument("--skip", default="", help="подстроки имён через запятую — пропустить")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    from fastapi.testclient import TestClient
    from sqlalchemy import event, select

    from app import reportcache
    from app.db import SessionLocal, engine
    from app.main import app
    from app.models import Order, Product

    info = json.loads(Path(args.shop).read_text(encoding="utf-8"))
    sid = info["shop_id"]
    h = {"Authorization": f"Bearer {info['access_token']}"}
    with SessionLocal() as db:
        pid = db.scalar(select(Product.id).where(Product.shop_id == sid, Product.sku == "SKU00001"))
        oid = db.scalar(select(Order.id).where(Order.shop_id == sid).order_by(Order.created_at.desc()).limit(1))

    counter = {"n": 0}

    @event.listens_for(engine, "before_cursor_execute")
    def _count(*_a, **_k):  # noqa: ANN001
        counter["n"] += 1

    today = date.today()
    year = f"{(today - timedelta(days=365)).isoformat()}..{today.isoformat()}"
    eps = [
        ("overview today", f"/v1/shops/{sid}/overview?period=today"),
        ("overview 7d", f"/v1/shops/{sid}/overview?period=7d"),
        ("overview 30d", f"/v1/shops/{sid}/overview?period=30d"),
        ("overview this_month", f"/v1/shops/{sid}/overview?period=this_month"),
        ("overview 90d", f"/v1/shops/{sid}/overview?period=90d"),
        ("overview 365d (диапазон)", f"/v1/shops/{sid}/overview?period={year}"),
        ("profit-breakdown 30d", f"/v1/shops/{sid}/profit-breakdown?period=30d"),
        ("money (инсайты)", f"/v1/shops/{sid}/money"),
        ("orders 30d стр.1", f"/v1/shops/{sid}/orders?period=30d&limit=50"),
        ("orders 365d курсор 1000", f"/v1/shops/{sid}/orders?period={year}&limit=50&cursor=1000"),
        ("orders 90d поиск", f"/v1/shops/{sid}/orders?period=90d&q=7000123"),
        ("products 30d profit_asc", f"/v1/shops/{sid}/products?period=30d&sort=profit_asc&limit=50"),
        ("products 365d курсор 500", f"/v1/shops/{sid}/products?period={year}&limit=50&cursor=500"),
        ("products/missing-costs", f"/v1/shops/{sid}/products/missing-costs"),
        ("product detail", f"/v1/shops/{sid}/products/{pid}?period=30d"),
        ("order detail", f"/v1/shops/{sid}/orders/{oid}"),
        ("stock list", f"/v1/shops/{sid}/stock"),
        ("stock alerts", f"/v1/shops/{sid}/stock/alerts"),
        ("stock row", f"/v1/shops/{sid}/products/{pid}/stock"),
        ("export profit.xlsx 30d", f"/v1/shops/{sid}/exports/profit.xlsx?period=30d"),
        ("export profit.xlsx 365d", f"/v1/shops/{sid}/exports/profit.xlsx?period={year}"),
        ("me/export (zip)", "/v1/me/export"),
    ]
    if args.only:
        eps = [e for e in eps if args.only in e[0]]
    skip = [x for x in args.skip.split(",") if x]
    eps = [e for e in eps if not any(x in e[0] for x in skip)]

    client = TestClient(app)
    results = []
    for name, url in eps:
        row = {"name": name, "url": url.replace(sid, "{shop}")}
        cold, warm, qc_cold, qc_warm = [], [], [], []
        reps = args.reps
        peak_mb = 0.0
        for i in range(reps):
            reportcache.clear()
            counter["n"] = 0
            with RssPeak() as m:
                t0 = time.perf_counter()
                r = client.get(url, headers=h)
                dt = time.perf_counter() - t0
            peak_mb = max(peak_mb, (m.peak - m.base) / 2 ** 20)
            row["status"] = r.status_code
            row["bytes"] = len(r.content)
            cold.append(dt)
            qc_cold.append(counter["n"])
            if "export" in name and i == 0:
                row["rss_delta_mb"] = round((m.peak - m.base) / 2 ** 20, 1)
            # тёплый: тот же запрос сразу после холодного
            counter["n"] = 0
            t0 = time.perf_counter()
            client.get(url, headers=h)
            warm.append(time.perf_counter() - t0)
            qc_warm.append(counter["n"])
            if dt > SLOW_S and i >= 0:
                break  # тяжёлый — одного повтора достаточно
            if "me/export" in name:
                break  # лимит 3 выгрузки в сутки
        row.update(n=len(cold), cold_p50=pct(cold, 50), cold_p95=pct(cold, 95), warm_p50=pct(warm, 50),
                   warm_p95=pct(warm, 95), queries_cold=max(qc_cold), queries_warm=max(qc_warm),
                   rss_peak_delta_mb=round(peak_mb, 1))
        results.append(row)
        print(f"{name:32s} {row['status']} n={row['n']} cold p50={row['cold_p50']*1000:8.0f} ms "
              f"p95={row['cold_p95']*1000:8.0f} | warm p50={row['warm_p50']*1000:7.0f} p95={row['warm_p95']*1000:7.0f} "
              f"| q cold={row['queries_cold']} warm={row['queries_warm']} | {row['bytes']} B | +RSS {row['rss_peak_delta_mb']} MB",
              flush=True)
    if args.out:
        Path(args.out).write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
