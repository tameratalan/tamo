#!/usr/bin/env python3
"""CLI: kart tikla vs URL fallback (core.fallback_test)."""
from __future__ import annotations

import asyncio
import json
import sys
from dataclasses import asdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from accounts_loader import load_accounts_full, mask_email
from config import resolve_accounts_path
from core.fallback_test import run_fallback_test


def _load_target() -> tuple[str, str]:
    cfg = ROOT / "web_config.json"
    if cfg.is_file():
        data = json.loads(cfg.read_text(encoding="utf-8"))
        url = (data.get("product_url") or "").strip()
        kws = [k.strip() for k in data.get("keywords") or [] if k and str(k).strip()]
        if url and kws:
            return url, kws[0]
    return (
        "https://www.trendyol.com/dr-snail/retinol-krem-50ml-p-1160916361",
        "retinol krem",
    )


async def main() -> int:
    headless = "--visible" not in sys.argv
    url, keyword = _load_target()
    accs = load_accounts_full(resolve_accounts_path())
    row = next(((e, p, t) for e, p, t in accs if (t or "").strip()), None)
    if not row:
        print("Token hesap yok")
        return 1
    email, _p, token = row
    print(f"Fallback test | {mask_email(email)} | {keyword}\n")
    results = []
    for mode in ("card_click", "url_goto"):
        print(f"--- {mode} ---")
        r = await run_fallback_test(
            mode=mode,
            product_url=url,
            keyword=keyword,
            email=email,
            token=token,
            headless=headless,
        )
        results.append(asdict(r))
        print(r.summary(), "\n")
    out = ROOT / "data" / "url_fallback_test.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Rapor: {out}")
    return 0 if all(x.get("ok") for x in results) else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))