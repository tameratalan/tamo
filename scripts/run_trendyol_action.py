#!/usr/bin/env python3
"""TamoHit -> Film Sahnesi favori / sepet / soru / magaza takip koprusu."""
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
from bot.single_action import run_batch_accounts, run_single_action
from core.log_bus import LOG_BUS
from core.state import STATE

VALID = frozenset({"question", "favorite", "cart", "store_follow"})


def _start_log_pump() -> threading.Event:
    """LOG_BUS girdilerini canli olarak stdout'a aktarir (Go tarafi okur)."""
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
        # kalanlari bosalt
        entries = LOG_BUS.snapshot(500)
        while seen < len(entries):
            e = entries[seen]
            print(f"LOG:[{e.ts}] {e.level} #{e.bot_id} {e.message}", flush=True)
            seen += 1

    threading.Thread(target=pump, daemon=True).start()
    return stop


def main() -> int:
    if len(sys.argv) < 2:
        print("Kullanim: run_trendyol_action.py job.json", file=sys.stderr)
        return 2
    cfg = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    acc_path = Path(cfg.get("accounts_file") or ROOT / "hesaplar.txt")
    accounts = load_accounts_full(acc_path)
    if not accounts:
        print("ERROR: token hesap yok", file=sys.stderr)
        return 1

    STATE.reset_stop()
    LOG_BUS.clear()
    log_stop = _start_log_pump()
    try:
        return _run(cfg, accounts)
    finally:
        log_stop.set()
        time.sleep(0.4)


def _run(cfg: dict, accounts: list) -> int:
    mode = str(cfg.get("mode") or "batch").strip().lower()
    headless = bool(cfg.get("headless", True))
    question_text = str(cfg.get("question_text") or "").strip() or "Urun orijinal mi?"
    store_url = str(cfg.get("store_url") or "").strip()
    product_url = str(cfg.get("product_url") or "").strip()

    if mode == "tool":
        action = str(cfg.get("action") or "").strip()
        if action not in VALID:
            print(f"ERROR: gecersiz aksiyon: {action}", file=sys.stderr)
            return 2
        if action == "store_follow":
            url = store_url
            if not url:
                print("ERROR: magaza linki gerekli", file=sys.stderr)
                return 2
        else:
            url = product_url
            if not url:
                print("ERROR: urun linki gerekli", file=sys.stderr)
                return 2
        if action == "question" and not str(cfg.get("question_text") or "").strip():
            print("ERROR: soru metni gerekli", file=sys.stderr)
            return 2
        email, pwd, token = accounts[0]
        ok = asyncio.run(
            run_single_action(
                url,
                email,
                pwd,
                action,
                question_text=question_text,
                headless=headless,
                token=token,
            )
        )
        stats = {action: 1 if ok else 0, "ok": 1 if ok else 0}
        print("STATS:" + json.dumps(stats))
        return 0 if ok else 1

    actions = [a for a in cfg.get("actions") or [] if a in VALID]
    if not actions:
        print("ERROR: en az bir aksiyon secin", file=sys.stderr)
        return 2
    product_actions = [a for a in actions if a != "store_follow"]
    if product_actions and not product_url:
        print("ERROR: urun linki gerekli", file=sys.stderr)
        return 2
    if "store_follow" in actions and not store_url:
        print("ERROR: magaza linki gerekli", file=sys.stderr)
        return 2
    if "question" in actions and not str(cfg.get("question_text") or "").strip():
        print("ERROR: toplu soru metni gerekli", file=sys.stderr)
        return 2

    run_url = product_url if product_actions else store_url
    parallel = int(cfg.get("parallel", 3))
    batch_limit = int(cfg.get("batch_limit", 0))
    turbo = bool(cfg.get("turbo", False))
    results = asyncio.run(
        run_batch_accounts(
            run_url,
            accounts,
            actions,
            store_url=store_url,
            question_text=question_text,
            headless=headless,
            parallel=max(1, min(30, parallel)),
            turbo=turbo,
            batch_limit=batch_limit if batch_limit > 0 else None,
        )
    )
    counts = {
        "favorite": sum(1 for r in results if r.get("results", {}).get("favorite")),
        "cart": sum(1 for r in results if r.get("results", {}).get("cart")),
        "store_follow": sum(1 for r in results if r.get("results", {}).get("store_follow")),
        "question": sum(1 for r in results if r.get("results", {}).get("question")),
        "accounts": len(results),
        "ok": sum(
            1
            for r in results
            if any(r.get("results", {}).values())
        ),
    }
    print("STATS:" + json.dumps(counts))
    return 0 if counts["ok"] > 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
