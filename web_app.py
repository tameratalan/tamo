"""Film Sahnesi — web surumu (masaustu GUI ile ayni islevler)."""

from __future__ import annotations

import asyncio
import json
import socket
import threading
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from account_creator import create_accounts, save_hesaplar
from accounts_loader import load_accounts_full, mask_email
from bot.single_action import run_batch_accounts, run_single_action
from core.async_utils import should_stop
from core.log_bus import LOG_BUS, LogEntry
from core.rank_store import load_snapshot, save_snapshot
from core.state import STATE
from config import FALLBACK_ACCOUNTS_FILE, resolve_accounts_path
from hit_engine import HitEngine, HitJob
from rank_checker import RankResult, scan_all_keywords

BASE_DIR = Path(__file__).resolve().parent
WEB_DIR = BASE_DIR / "web"
CONFIG_PATH = BASE_DIR / "web_config.json"
def accounts_path() -> Path:
    return resolve_accounts_path()

DEFAULT_KEYWORDS = [
    "retinol krem",
    "yüz kremi",
    "yaşlanma karşıtı krem",
    "retinol",
]

app = FastAPI(title="Film Sahnesi Web", docs_url=None, redoc_url=None)
app.mount("/static", StaticFiles(directory=WEB_DIR / "static"), name="static")

_engine = HitEngine()
_lock = threading.Lock()
_worker: threading.Thread | None = None


@dataclass
class WebConfig:
    product_url: str = ""
    store_url: str = ""
    keywords: list[str] = field(default_factory=lambda: list(DEFAULT_KEYWORDS))
    total_hits: int = 50
    max_pages: int = 20
    parallel: int = 5
    split_by_keyword: bool = False
    skip_rank_precheck: bool = True
    headless: bool = True
    question: str = "Urun orijinal mi?"
    batch_question: str = ""
    batch_parallel: int = 10
    batch_limit: int = 500
    batch_turbo: bool = True
    batch_favorite: bool = False
    batch_cart: bool = False
    batch_store_follow: bool = False
    batch_question_enabled: bool = False
    create_count: int = 2
    create_parallel: int = 1


@dataclass
class AppStatus:
    job: str = "idle"
    running: bool = False
    message: str = "Hazir"
    hit_ok: int = 0
    hit_fail: int = 0
    hit_total: int = 0
    hit_waves: int = 0
    keyword_stats: dict[str, dict[str, int]] = field(default_factory=dict)
    batch_counts: dict[str, int] = field(default_factory=lambda: {
        "favorite": 0, "cart": 0, "store_follow": 0, "question": 0,
    })
    rank_results: list[dict] = field(default_factory=list)
    rank_initial: int | None = None
    rank_live: int | None = None
    rank_keyword: str = ""
    account_count: int = 0
    token_count: int = 0


_config = WebConfig()
_status = AppStatus()
_batch_seen: set[tuple[int, str, str]] = set()


def _load_config() -> WebConfig:
    if not CONFIG_PATH.exists():
        return WebConfig()
    try:
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        cfg = WebConfig()
        for k, v in data.items():
            if hasattr(cfg, k):
                setattr(cfg, k, v)
        if len(cfg.keywords) < 4:
            cfg.keywords = (cfg.keywords + DEFAULT_KEYWORDS)[:4]
        return cfg
    except Exception:
        return WebConfig()


def _save_config() -> None:
    CONFIG_PATH.write_text(
        json.dumps(asdict(_config), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _local_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"


def _keywords_clean() -> list[str]:
    return [k.strip() for k in _config.keywords if k.strip()]


def _load_accounts() -> list[tuple[str, str, str | None]]:
    path = accounts_path()
    if path.exists():
        return load_accounts_full(path)
    return []


def _token_accounts() -> list[tuple[str, str, str | None]]:
    return [(e, p, t) for e, p, t in _load_accounts() if (t or "").strip()]


def _entry_dict(entry: LogEntry) -> dict:
    msg = entry.message
    low = msg.lower()
    is_hit = "hit ok" in low or "hit tamamlandi" in low
    return {
        "ts": entry.ts,
        "level": entry.level,
        "message": msg,
        "is_hit": is_hit,
    }


def _rank_to_dict(r: RankResult) -> dict:
    return {
        "keyword": r.keyword,
        "found": r.found,
        "page": r.page,
        "position_on_page": r.position_on_page,
        "estimated_rank": r.estimated_rank,
        "pages_scanned": r.pages_scanned,
        "summary": r.summary(),
    }


def _refresh_account_counts() -> None:
    accs = _load_accounts()
    _status.account_count = len(accs)
    _status.token_count = sum(1 for _e, _p, t in accs if t)


def _refresh_batch_counts_from_log() -> None:
    markers = {
        "favorite": "Favoriye eklendi",
        "cart": "Sepete eklendi",
        "store_follow": "Magaza takip edildi",
        "question": "Soru gonderildi",
    }
    for entry in LOG_BUS.snapshot(500):
        for action, marker in markers.items():
            if marker not in entry.message:
                continue
            key = (entry.bot_id, entry.ts, entry.message)
            if key in _batch_seen:
                continue
            _batch_seen.add(key)
            _status.batch_counts[action] = _status.batch_counts.get(action, 0) + 1


def _sync_rank_from_logs() -> None:
    for entry in LOG_BUS.snapshot(500):
        msg = entry.message
        if not msg.startswith("SIRA|"):
            continue
        parts = msg.split("|")
        if len(parts) < 5:
            continue
        phase, kw, rank_s, found_s = parts[1], parts[2], parts[3], parts[4]
        try:
            rank = int(rank_s)
        except ValueError:
            rank = 0
        found = found_s == "1"
        if kw:
            _status.rank_keyword = kw
        if phase == "initial":
            _status.rank_initial = rank if found and rank > 0 else -1
        elif phase == "live" and found and rank > 0:
            _status.rank_live = rank


def _sync_hit_status() -> None:
    s = _engine.stats
    _status.hit_ok = s.get("ok", 0)
    _status.hit_fail = s.get("fail", 0)
    _status.hit_waves = s.get("waves", 0)
    _status.hit_total = _config.total_hits if _config.total_hits > 0 else s.get("total", 0)
    _status.keyword_stats = dict(_engine.keyword_stats)


def _status_dict() -> dict:
    with _lock:
        if _status.job == "hit" and _status.running:
            _sync_hit_status()
            _sync_rank_from_logs()
        if _status.job == "batch" and _status.running:
            _refresh_batch_counts_from_log()
        _refresh_account_counts()
        return {
            "type": "status",
            "job": _status.job,
            "running": _status.running,
            "message": _status.message,
            "hit_ok": _status.hit_ok,
            "hit_fail": _status.hit_fail,
            "hit_total": _status.hit_total,
            "hit_waves": _status.hit_waves,
            "keyword_stats": _status.keyword_stats,
            "batch_counts": _status.batch_counts,
            "rank_results": _status.rank_results,
            "rank_initial": _status.rank_initial,
            "rank_live": _status.rank_live,
            "rank_keyword": _status.rank_keyword,
            "account_count": _status.account_count,
            "token_count": _status.token_count,
            "config": asdict(_config),
        }


def _busy() -> bool:
    with _lock:
        return _status.running


def _set_running(job: str, message: str) -> None:
    with _lock:
        _status.job = job
        _status.running = True
        _status.message = message


def _set_idle(message: str = "Hazir") -> None:
    with _lock:
        _status.running = False
        _status.job = "idle"
        _status.message = message


def _require_idle() -> None:
    if _busy():
        raise HTTPException(409, "Baska bir islem calisiyor")


def _run_thread(fn) -> None:
    global _worker
    _worker = threading.Thread(target=fn, daemon=True)
    _worker.start()


class ConfigBody(BaseModel):
    product_url: str | None = None
    store_url: str | None = None
    keywords: list[str] | None = None
    total_hits: int | None = None
    max_pages: int | None = None
    parallel: int | None = None
    split_by_keyword: bool | None = None
    skip_rank_precheck: bool | None = None
    headless: bool | None = None
    question: str | None = None
    batch_question: str | None = None
    batch_parallel: int | None = None
    batch_limit: int | None = None
    batch_turbo: bool | None = None
    batch_favorite: bool | None = None
    batch_cart: bool | None = None
    batch_store_follow: bool | None = None
    batch_question_enabled: bool | None = None
    create_count: int | None = None
    create_parallel: int | None = None


class AccountsBody(BaseModel):
    text: str


class ToolBody(BaseModel):
    action: str = Field(..., pattern="^(question|favorite|cart|store_follow)$")


class BatchBody(BaseModel):
    pass


class CreateAccountsBody(BaseModel):
    count: int = 2
    parallel: int = 1


def _merge_config_body(body: ConfigBody) -> None:
    data = body.model_dump(exclude_none=True)
    for k, v in data.items():
        if hasattr(_config, k):
            setattr(_config, k, v)
    if body.keywords is not None:
        _config.keywords = (body.keywords + [""] * 4)[:4]


def _validate_hit_config() -> str | None:
    if not _config.product_url.strip():
        return "Urun linki girin (Hedefler sekmesi)"
    if not _keywords_clean():
        return "En az bir anahtar kelime girin (Hedefler)"
    if not _token_accounts():
        return "Token'li hesap yok (Hesaplar sekmesi — email:token)"
    return None


def _build_hit_job() -> HitJob:
    err = _validate_hit_config()
    if err:
        raise ValueError(err)
    url = _config.product_url.strip()
    kws = _keywords_clean()
    accounts = _token_accounts()
    return HitJob(
        product_url=url,
        keywords=kws,
        max_pages=max(1, min(30, _config.max_pages)),
        headless=_config.headless,
        accounts=accounts,
        parallel=max(1, min(100, _config.parallel)),
        total_hits=max(0, _config.total_hits),
        delay_between=0.5,
        split_by_keyword=_config.split_by_keyword,
        skip_rank_precheck=_config.skip_rank_precheck,
    )


def _job_hit() -> None:
    try:
        job = _build_hit_job()
        asyncio.run(_engine.run(job))
        _sync_hit_status()
        msg = f"Bitti: {_status.hit_ok} OK / {_status.hit_fail} FAIL"
        _set_idle(msg if not STATE.is_stopped() else "Durduruldu")
    except ValueError as exc:
        LOG_BUS.emit("ERROR", 0, str(exc))
        _set_idle("Hata")
    except Exception as exc:
        LOG_BUS.emit("ERROR", 0, f"Hit hatasi: {exc}")
        _set_idle("Hata")
    finally:
        with _lock:
            _status.running = False


def _job_rank() -> None:
    try:
        url = _config.product_url.strip()
        kws = _keywords_clean()
        if not url or not kws:
            raise ValueError("Urun linki ve kelime gerekli")
        results = asyncio.run(
            scan_all_keywords(url, kws, max_pages=_config.max_pages, headless=_config.headless)
        )
        _status.rank_results = [_rank_to_dict(r) for r in results]
        save_snapshot(url, results)
        for r in results:
            level = "SUCCESS" if r.found else "WARNING"
            LOG_BUS.emit(level, 0, r.summary())
        _set_idle("Siralama tamam")
    except Exception as exc:
        LOG_BUS.emit("ERROR", 0, f"Siralama hatasi: {exc}")
        _set_idle("Hata")
    finally:
        with _lock:
            _status.running = False


def _job_tool(action: str) -> None:
    try:
        if action == "store_follow":
            url = _config.store_url.strip()
            if not url:
                raise ValueError("Magaza linki girin (Hedefler)")
        else:
            url = _config.product_url.strip()
            if not url:
                raise ValueError("Urun linki girin (Hedefler)")
        accounts = _token_accounts()
        if not accounts:
            raise ValueError("Token'li hesap yok")
        email, pwd, token = accounts[0]
        q = _config.question.strip() or "Urun orijinal mi?"
        if action == "question" and not _config.question.strip():
            raise ValueError("Soru metni girin")
        ok = asyncio.run(
            run_single_action(
                url, email, pwd, action,
                question_text=q,
                headless=_config.headless,
                token=token,
            )
        )
        labels = {
            "question": ("Soru gonderildi", "Soru basarisiz"),
            "favorite": ("Favoriye eklendi", "Favorileme basarisiz"),
            "cart": ("Sepete eklendi", "Sepete ekleme basarisiz"),
            "store_follow": ("Magaza takip edildi", "Magaza takip basarisiz"),
        }
        _set_idle(labels[action][0 if ok else 1])
    except Exception as exc:
        LOG_BUS.emit("ERROR", 0, str(exc))
        _set_idle("Hata")
    finally:
        with _lock:
            _status.running = False


def _job_batch() -> None:
    try:
        actions: list[str] = []
        if _config.batch_favorite:
            actions.append("favorite")
        if _config.batch_cart:
            actions.append("cart")
        if _config.batch_store_follow:
            actions.append("store_follow")
        if _config.batch_question_enabled:
            actions.append("question")
        if not actions:
            raise ValueError("En az bir toplu aksiyon secin")

        product_url = _config.product_url.strip()
        store_url = _config.store_url.strip()
        product_actions = [a for a in actions if a != "store_follow"]
        if product_actions and not product_url:
            raise ValueError("Urun linki gerekli")
        if "store_follow" in actions and not store_url:
            raise ValueError("Magaza linki gerekli")
        if "question" in actions and not _config.batch_question.strip():
            raise ValueError("Toplu soru metni girin")

        accounts = _token_accounts()
        if not accounts:
            raise ValueError("Token'li hesap yok")

        run_url = product_url if product_actions else store_url
        results = asyncio.run(
            run_batch_accounts(
                run_url,
                accounts,
                actions,
                store_url=store_url,
                question_text=_config.batch_question.strip(),
                headless=_config.headless,
                parallel=max(1, min(30, _config.batch_parallel)),
                turbo=_config.batch_turbo,
                batch_limit=max(1, min(5000, _config.batch_limit)),
            )
        )
        counts = {
            "favorite": sum(1 for r in results if r.get("results", {}).get("favorite")),
            "cart": sum(1 for r in results if r.get("results", {}).get("cart")),
            "store_follow": sum(1 for r in results if r.get("results", {}).get("store_follow")),
            "question": sum(1 for r in results if r.get("results", {}).get("question")),
        }
        _status.batch_counts = counts
        _set_idle(
            f"Toplu bitti — Fav {counts['favorite']} · Sepet {counts['cart']} · "
            f"Mag {counts['store_follow']} · Soru {counts['question']}"
        )
    except Exception as exc:
        LOG_BUS.emit("ERROR", 0, str(exc))
        _set_idle("Hata")
    finally:
        with _lock:
            _status.running = False


def _job_create_accounts(count: int, parallel: int) -> None:
    try:
        accs = asyncio.run(
            create_accounts(
                count=count,
                headless=_config.headless,
                parallel=max(1, parallel),
                save_path=FALLBACK_ACCOUNTS_FILE,
            )
        )
        if accs:
            save_hesaplar(FALLBACK_ACCOUNTS_FILE, accs)
        all_accs = load_accounts_full(FALLBACK_ACCOUNTS_FILE)
        LOG_BUS.emit("INFO", 0, f"hesaplar.txt kaydedildi ({len(all_accs)} hesap)")
        _set_idle(f"{len(accs)} yeni hesap olusturuldu")
    except Exception as exc:
        LOG_BUS.emit("ERROR", 0, f"Hesap olusturma hatasi: {exc}")
        _set_idle("Hata")
    finally:
        with _lock:
            _status.running = False


@app.on_event("startup")
async def startup() -> None:
    global _config
    _config = _load_config()
    _refresh_account_counts()
    snap = load_snapshot()
    if snap and snap.results:
        _status.rank_results = [_rank_to_dict(r) for r in snap.results]


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(WEB_DIR / "index.html")


@app.get("/api/status")
async def api_status() -> dict:
    return _status_dict()


@app.get("/api/config")
async def api_get_config() -> dict:
    return asdict(_config)


@app.put("/api/config")
async def api_put_config(body: ConfigBody) -> dict:
    _merge_config_body(body)
    _save_config()
    return asdict(_config)


@app.get("/api/health")
async def api_health() -> dict:
    return {"ok": True, "running": _status.running, "job": _status.job}


@app.get("/api/accounts")
async def api_get_accounts() -> dict:
    path = accounts_path()
    accs = _load_accounts()
    token_n = sum(1 for _e, _p, t in accs if t)
    if path.exists() and len(accs) > 80:
        text = (
            f"# Sabit kaynak: {path}\n"
            f"# {len(accs)} hesap ({token_n} token) — dosyayi Finder'da duzenleyin\n"
        )
    elif path.exists():
        text = path.read_text(encoding="utf-8")
    else:
        text = ""
    return {
        "text": text,
        "count": len(accs),
        "token_count": token_n,
        "source_path": str(path),
    }


@app.put("/api/accounts")
async def api_put_accounts(body: AccountsBody) -> dict:
    path = accounts_path()
    if path.exists() and path.stat().st_size > 500_000:
        raise HTTPException(
            status_code=403,
            detail="Sabit hesap dosyasi — web'den yazilmaz; dosyayi dogrudan duzenleyin",
        )
    path.write_text(body.text, encoding="utf-8")
    _refresh_account_counts()
    return {"saved": True, "count": _status.account_count, "token_count": _status.token_count}


@app.post("/api/stop")
async def api_stop() -> dict:
    STATE.request_stop()
    LOG_BUS.emit("WARNING", 0, ">>> DUR <<<")
    return {"stopped": True}


@app.post("/api/hit/start")
async def api_hit_start(body: ConfigBody | None = None) -> dict:
    _require_idle()
    if body:
        _merge_config_body(body)
    _save_config()
    err = _validate_hit_config()
    if err:
        raise HTTPException(status_code=400, detail=err)
    STATE.reset_stop()
    LOG_BUS.clear()
    _engine.reset()
    _status.hit_ok = _status.hit_fail = _status.hit_waves = 0
    _status.keyword_stats = {}
    _status.rank_initial = None
    _status.rank_live = None
    _status.rank_keyword = next((k for k in _keywords_clean()), "")
    _set_running("hit", "Hit calisiyor...")
    LOG_BUS.emit("INFO", 0, f"Organik hit baslatildi — {_config.total_hits} hit")
    _run_thread(_job_hit)
    return {"started": True}


@app.post("/api/rank/scan")
async def api_rank_scan() -> dict:
    _require_idle()
    _save_config()
    STATE.reset_stop()
    LOG_BUS.clear()
    _set_running("rank", "Sira taranıyor...")
    _run_thread(_job_rank)
    return {"started": True}


@app.post("/api/tools/run")
async def api_tool_run(body: ToolBody) -> dict:
    _require_idle()
    _save_config()
    STATE.reset_stop()
    LOG_BUS.clear()
    labels = {"question": "Soru", "favorite": "Favori", "cart": "Sepet", "store_follow": "Magaza takip"}
    _set_running("tool", f"{labels.get(body.action, body.action)} calisiyor...")
    LOG_BUS.emit("INFO", 0, f"{labels.get(body.action, body.action)} baslatildi")
    _run_thread(lambda: _job_tool(body.action))
    return {"started": True}


@app.post("/api/batch/start")
async def api_batch_start() -> dict:
    _require_idle()
    _save_config()
    STATE.reset_stop()
    LOG_BUS.clear()
    _batch_seen.clear()
    _status.batch_counts = {"favorite": 0, "cart": 0, "store_follow": 0, "question": 0}
    _set_running("batch", "Toplu islem calisiyor...")
    LOG_BUS.emit("INFO", 0, "Toplu hesap aksiyonu basladi")
    _run_thread(_job_batch)
    return {"started": True}


@app.post("/api/accounts/create")
async def api_create_accounts(body: CreateAccountsBody) -> dict:
    _require_idle()
    count = max(1, min(50, body.count))
    parallel = max(1, min(10, body.parallel))
    STATE.reset_stop()
    LOG_BUS.clear()
    _set_running("create", f"{count} hesap olusturuluyor...")
    _run_thread(lambda: _job_create_accounts(count, parallel))
    return {"started": True, "count": count}


@app.get("/api/logs/stream")
async def log_stream() -> StreamingResponse:
    async def generate():
        last_count = 0
        while True:
            entries = LOG_BUS.snapshot(500)
            if len(entries) > last_count:
                for entry in entries[last_count:]:
                    payload = json.dumps(_entry_dict(entry), ensure_ascii=False)
                    yield f"data: {payload}\n\n"
                last_count = len(entries)
            payload = json.dumps(_status_dict(), ensure_ascii=False)
            yield f"data: {payload}\n\n"
            await asyncio.sleep(0.35)

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


def _pick_port(preferred: int) -> int:
    """8787 Cursor tarafindan kullanilabiliyor — bos port sec."""
    for port in [preferred, *range(preferred + 1, preferred + 12)]:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind(("0.0.0.0", port))
                return port
            except OSError:
                continue
    return preferred


def main() -> None:
    import os

    import uvicorn

    preferred = int(os.environ.get("WEB_DEMO_PORT", "8788"))
    port = _pick_port(preferred)
    ip = _local_ip()
    print()
    print("=" * 52)
    print("  FILM SAHNESI — WEB")
    print("=" * 52)
    print(f"  Tarayici      : http://127.0.0.1:{port}")
    print(f"  Ayni ag       : http://{ip}:{port}")
    if port != preferred:
        print(f"  Not           : {preferred} mesgul — {port} kullaniliyor")
    print("=" * 52)
    print()
    uvicorn.run(app, host="0.0.0.0", port=port, log_level="warning")


if __name__ == "__main__":
    main()
