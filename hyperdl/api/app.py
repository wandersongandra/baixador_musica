"""Aplicacao FastAPI do Hyper Downloader."""

import os
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles

from hyperdl import APP_NAME, __version__
from hyperdl.api import files as files_api
from hyperdl.api import security
from hyperdl.api.jobs import JobManager, TooManyJobs
from hyperdl.api.schemas import DownloadRequest, SettingsModel, SplitRequest
from hyperdl.core import downloader, splitter
from hyperdl.core.utils import ensure_ffmpeg, ensure_yt_dlp
from hyperdl.settings import settings

WEB_DIR = Path(__file__).resolve().parents[1] / "web" / "static"



@asynccontextmanager
async def lifespan(_app: FastAPI):
    for root in files_api.content_dirs():
        root.mkdir(parents=True, exist_ok=True)
    yield


app = FastAPI(title=f"{APP_NAME} Web", version=__version__, lifespan=lifespan)
security.install(app)
jobs = JobManager()

# Quantos jobs podem executar ao mesmo tempo (os demais ficam "na fila").
MAX_RUNNING = max(1, int(os.environ.get("HYPERDL_MAX_RUNNING", "2")))
_run_slots = threading.BoundedSemaphore(MAX_RUNNING)


def _rel(path: Path | str | None) -> str | None:
    """Caminho relativo a BASE_DIR (sem expor a estrutura do servidor)."""
    if path is None:
        return None
    p = Path(path)
    try:
        return p.resolve().relative_to(files_api.BASE_DIR).as_posix()
    except (ValueError, OSError):
        return str(path)


def _run_queued(job: dict, target, *args):
    """Executa ``target`` respeitando o limite de jobs simultaneos."""
    cancel = job["cancel"]
    while not _run_slots.acquire(timeout=0.5):
        if cancel.is_set():
            job["status"] = "cancelled"
            job["message"] = "Cancelado pelo usuário"
            job["finished"] = time.time()
            return
    try:
        if cancel.is_set():
            job["status"] = "cancelled"
            job["message"] = "Cancelado pelo usuário"
            job["finished"] = time.time()
            return
        target(job, *args)
    finally:
        _run_slots.release()


def _get_job(job_id: str) -> dict:
    job = jobs.get(job_id)
    if job is None:
        raise HTTPException(404, "Job nao encontrado")
    return job


def _update_item(job: dict, url: str, **fields):
    for item in job["items"]:
        if item["url"] == url:
            item.update(fields)
            return
    job["items"].append({"url": url, **fields})


def _run_download_job(job: dict, req: DownloadRequest):
    cancel = job["cancel"]
    job["status"] = "running"
    job["started"] = time.time()

    cfg = downloader.DownloadConfig(
        mode=downloader.DownloadMode(req.mode),
        audio_format=req.audio_format,
        audio_quality=req.audio_quality,
        video_quality=req.video_quality,
        output_dir=files_api.safe_resolve(req.output_dir),
        playlist=req.playlist,
        playlist_items=req.playlist_items,
        sponsorblock=req.sponsorblock,
        embed_metadata=req.embed_metadata,
        embed_thumbnail=req.embed_thumbnail,
        no_overwrites=req.no_overwrites,
        retries=req.retries,
        concurrent=req.concurrent,
        simulate=req.simulate,
    )

    def on_progress(p: downloader.DownloadProgress):
        # Progresso geral pondera o item atual dentro do total do job,
        # em vez de mostrar so o percentual do item (que anda para tras)
        if p.total > 0 and p.status in ("downloading", "processing", "finished"):
            done_items = max(p.index - 1, 0)
            job["progress"] = min(
                100.0, (done_items + p.percent / 100) / p.total * 100
            )
        job["current"] = {
            "index": p.index,
            "total": p.total,
            "status": p.status,
            "title": p.title,
            "percent": p.percent,
            "downloaded": p.downloaded,
            "total_bytes": p.total_bytes,
            "speed": p.speed,
            "eta": p.eta,
            "error": p.error,
        }
        job["message"] = f"[{p.index}/{p.total}] {p.title or p.status}"
        if p.url:
            _update_item(
                job,
                p.url,
                status=p.status,
                title=p.title,
                percent=p.percent,
                error=p.error,
                filename=_rel(p.filename),
            )

    try:
        stats = downloader.download_urls(
            req.urls, cfg, on_progress, lambda: cancel.is_set()
        )
        job["stats"] = {
            "total": stats.total,
            "success": stats.success,
            "failed": stats.failed,
            "skipped": stats.skipped,
            "total_bytes": stats.total_bytes,
            "total_time": stats.total_time,
            "results": [
                {
                    "url": r.url,
                    "success": r.success,
                    "title": r.title,
                    "filename": _rel(r.filename),
                    "error": r.error,
                }
                for r in stats.results
            ],
        }
        if cancel.is_set():
            job["status"] = "cancelled"
            job["message"] = "Cancelado pelo usuário"
        elif stats.failed > 0:
            job["status"] = "completed"
            job["message"] = (
                f"Concluído com {stats.failed} falha(s): "
                f"{stats.success} ok, {stats.skipped} pulados"
            )
        else:
            job["status"] = "completed"
            job["message"] = (
                f"Concluído: {stats.success} ok, {stats.skipped} pulados"
            )
    except Exception as e:
        job["status"] = "failed"
        job["message"] = f"Erro interno: {e}"
    finally:
        if job["status"] == "completed":
            job["progress"] = 100.0
        job["finished"] = time.time()


def _run_split_job(job: dict, filepath: Path, cfg: splitter.SplitConfig):
    cancel = job["cancel"]
    job["status"] = "running"
    job["started"] = time.time()

    def on_progress(pct: float, msg: str):
        job["progress"] = pct
        job["current"] = {"status": "processing", "title": msg, "percent": pct}
        job["message"] = f"Gerando {msg} ({pct:.0f}%)"

    try:
        result = splitter.split_file(
            filepath, cfg, on_progress, lambda: cancel.is_set()
        )
        job["result"] = {
            "input_file": _rel(result.input_file),
            "output_dir": _rel(result.output_dir),
            "tracks": [_rel(t) for t in result.tracks],
            "track_count": result.track_count,
            "segments_found": result.segments_found,
            "total_duration": result.total_duration,
            "error": result.error,
            "elapsed": result.elapsed,
        }
        if cancel.is_set():
            job["status"] = "cancelled"
            job["message"] = "Cancelado pelo usuário"
        elif result.error:
            job["status"] = "failed"
            job["message"] = result.error
        else:
            job["status"] = "completed"
            job["message"] = (
                f"{result.track_count} faixas geradas em {result.elapsed:.1f}s"
            )
    except Exception as e:
        job["status"] = "failed"
        job["message"] = f"Erro interno: {e}"
    finally:
        job["finished"] = time.time()


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "version": __version__,
        "ffmpeg": ensure_ffmpeg(),
        "yt_dlp": ensure_yt_dlp(),
    }


@app.get("/api/defaults")
def defaults():
    return {
        "audio_formats": list(downloader.AUDIO_FORMAT_ORDER),
        "video_quals": list(downloader.VIDEO_QUAL_ORDER),
        "split_formats": list(splitter.FORMAT_CODEC_MAP.keys()),
        "audio_format": downloader.DEFAULT_AUDIO_FMT,
        "audio_quality": downloader.DEFAULT_AUDIO_QUAL,
        "video_quality": downloader.DEFAULT_VIDEO_QUAL,
        "output_dir": str(downloader.DEFAULT_OUTPUT_DIR),
        "split_dir": str(splitter.DEFAULT_OUTPUT_DIR),
        "threshold": splitter.DEFAULT_THRESHOLD,
        "min_silence": splitter.DEFAULT_MIN_SILENCE,
        "min_track": splitter.DEFAULT_MIN_TRACK,
        "lead_in": splitter.DEFAULT_LEAD_IN,
        "lead_out": splitter.DEFAULT_LEAD_OUT,
        "split_fmt": splitter.DEFAULT_FORMAT,
        "split_prefix": splitter.DEFAULT_PREFIX,
        "digits": splitter.DEFAULT_DIGITS,
        "max_upload_mb": files_api.MAX_UPLOAD_MB,
    }


@app.get("/api/settings")
def get_settings():
    return {**SettingsModel().model_dump(), **settings.all()}


@app.put("/api/settings")
def update_settings(payload: SettingsModel):
    settings.update(payload.model_dump(exclude_unset=True))
    return settings.all()


@app.post("/api/download")
def start_download(req: DownloadRequest):
    if not any(u.strip() for u in req.urls):
        raise HTTPException(400, "Informe ao menos uma URL")
    if req.mode not in ("audio", "video"):
        raise HTTPException(400, "Modo invalido: use 'audio' ou 'video'")
    if not ensure_yt_dlp():
        raise HTTPException(503, "yt-dlp nao instalado")
    try:
        job = jobs.create("download", output_dir=req.output_dir)
    except TooManyJobs as e:
        raise HTTPException(429, str(e)) from e
    job["urls"] = list(req.urls)
    job["request"] = req.model_dump()
    thread = threading.Thread(
        target=_run_queued, args=(job, _run_download_job, req), daemon=True
    )
    job["thread"] = thread
    thread.start()
    return {"id": job["id"]}


@app.post("/api/split")
def start_split(req: SplitRequest):
    p = files_api.safe_resolve(req.file)
    if not p.is_file():
        raise HTTPException(400, f"Arquivo nao encontrado: {req.file}")
    if p.suffix.lower() not in splitter.AUDIO_EXTENSIONS:
        raise HTTPException(400, "Formato de audio nao suportado")
    if not ensure_ffmpeg():
        raise HTTPException(503, "FFmpeg nao encontrado no PATH")

    cfg = splitter.SplitConfig(
        output_dir=files_api.safe_resolve(req.output_dir),
        threshold=req.threshold,
        min_silence=req.min_silence,
        min_track=req.min_track,
        lead_in=req.lead_in,
        lead_out=req.lead_out,
        fmt=req.fmt,
        bitrate=req.bitrate,
        prefix=req.prefix,
        digits=req.digits,
        adaptive=req.adaptive,
    )
    try:
        job = jobs.create("split", file=_rel(p), output_dir=req.output_dir)
    except TooManyJobs as e:
        raise HTTPException(429, str(e)) from e
    thread = threading.Thread(
        target=_run_queued, args=(job, _run_split_job, p, cfg), daemon=True
    )
    job["thread"] = thread
    thread.start()
    return {"id": job["id"]}


@app.get("/api/jobs")
def list_jobs():
    return {"jobs": [jobs.public(j) for j in jobs.list()]}


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str):
    return jobs.public(_get_job(job_id))


@app.post("/api/jobs/{job_id}/cancel")
def cancel_job(job_id: str):
    job = _get_job(job_id)
    if job["status"] in ("queued", "running"):
        job["cancel"].set()
        job["message"] = "Cancelando..."
    return {"id": job_id}


@app.delete("/api/jobs/{job_id}")
def delete_job(job_id: str):
    if not jobs.delete(job_id):
        raise HTTPException(404, "Job nao encontrado")
    return {"ok": True}


app.include_router(files_api.router)
app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="static")
