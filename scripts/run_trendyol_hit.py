#!/usr/bin/env python3
"""TamoHit -> Film Sahnesi organik hit koprusu."""
from __future__ import annotations

import asyncio
import json
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from accounts_loader import load_accounts_full
from config import resolve_accounts_path
from core.log_bus import LOG_BUS
from core.state import STATE
from hit_engine import HitEngine, HitJob


def _start_log_pump() -> threading.Event:
    stop = threading.Event()

    def pump() -> None:
        seen = 0
        while not stop.is_set():
            entries = LOG_BUS.snapshot(500)
            while seen < len(entries):
                e = entries[seen]
                print(f"LOG:[{e.ts}] {e.level} #{e.bot_id} {e.message}", flush=True)
                seen += 1
            time.sleep(0.25)
        entries = LOG_BUS.snapshot(500)
        while seen < len(entries):
            e = entries[seen]
            print(f"LOG:[{e.ts}] {e.level} #{e.bot_id} {e.message}", flush=True)
            seen += 1

    threading.Thread(target=pump, daemon=True).start()
    return stop


def main() -> int:
    if len(sys.argv) < 2:
        print("Kullanim: run_trendyol_hit.py job.json", file=sys.stderr)
        return 2
    cfg = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    acc_path = Path(cfg["accounts_file"]) if cfg.get("accounts_file") else resolve_accounts_path()
    accounts = load_accounts_full(acc_path)
    if not accounts:
        print("ERROR: token hesap yok", file=sys.stderr)
        return 1
    kws = [k.strip() for k in cfg.get("keywords", []) if k and str(k).strip()]
    job = HitJob(
        product_url=str(cfg["product_url"]).strip(),
        keywords=kws,
        max_pages=int(cfg.get("max_pages", 15)),
        headless=bool(cfg.get("headless", True)),
        accounts=accounts,
        parallel=int(cfg.get("parallel", 3)),
        total_hits=int(cfg.get("total_hits", 5)),
        skip_rank_precheck=bool(cfg.get("skip_rank_precheck", True)),
    )
    STATE.reset_stop()
    LOG_BUS.clear()
    log_stop = _start_log_pump()
    try:
        stats = asyncio.run(HitEngine().run(job))
    finally:
        log_stop.set()
        time.sleep(0.4)
    print("STATS:" + json.dumps(stats))
    return 0 if stats.get("ok", 0) > 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
