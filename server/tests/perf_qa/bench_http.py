"""QA-PERF: замер по HTTP против запущенного uvicorn — последовательно и с параллельностью (по умолчанию 5).

Запуск (сервер уже поднят на :8010 с той же базой):
    .venv\\Scripts\\python.exe tests/perf_qa/bench_http.py --shop C:/.../shop.json --base http://127.0.0.1:8010 --n 20 --conc 5
Кэш сервера здесь не сбрасывается: первый запрос — холодный (после старта), остальные — тёплые
(снимок магазина живёт 5 минут, ответы — минуту).
"""

from __future__ import annotations

import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx


def pct(values, p):
    s = sorted(values)
    return s[max(0, min(len(s) - 1, int(round(p / 100 * (len(s) - 1)))))]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--shop", required=True)
    ap.add_argument("--base", default="http://127.0.0.1:8010")
    ap.add_argument("--n", type=int, default=20)
    ap.add_argument("--conc", type=int, default=5)
    ap.add_argument("--paths", default="overview?period=7d,overview?period=30d,profit-breakdown?period=30d,"
                                       "orders?period=30d&limit=50,products?period=30d&limit=50,products/missing-costs")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    info = json.loads(Path(args.shop).read_text(encoding="utf-8"))
    h = {"Authorization": f"Bearer {info['access_token']}"}
    sid = info["shop_id"]
    res = []
    with httpx.Client(base_url=args.base, headers=h, timeout=600) as c:
        for path in args.paths.split(","):
            url = f"/v1/shops/{sid}/{path}"
            t0 = time.perf_counter()
            r = c.get(url)
            first = time.perf_counter() - t0
            seq = []
            for _ in range(args.n):
                t0 = time.perf_counter()
                c.get(url)
                seq.append(time.perf_counter() - t0)

            def one(_):
                t = time.perf_counter()
                rr = c.get(url)
                return time.perf_counter() - t, rr.status_code

            with ThreadPoolExecutor(args.conc) as ex:
                par = list(ex.map(one, range(args.n)))
            lat = [x for x, _ in par]
            errs = sum(1 for _, s in par if s != 200)
            row = {"path": path, "status": r.status_code, "first_s": first, "seq_p50": pct(seq, 50),
                   "seq_p95": pct(seq, 95), "conc": args.conc, "par_p50": pct(lat, 50), "par_p95": pct(lat, 95),
                   "errors": errs}
            res.append(row)
            print(f"{path:40s} {r.status_code} first={first*1000:7.0f} ms | seq p50={row['seq_p50']*1000:6.0f} "
                  f"p95={row['seq_p95']*1000:6.0f} | x{args.conc} p50={row['par_p50']*1000:6.0f} "
                  f"p95={row['par_p95']*1000:6.0f} err={errs}", flush=True)
    if args.out:
        Path(args.out).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
