"""Motor de separacao de faixas por deteccao de silencio via FFmpeg."""

import json
import re
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

AUDIO_EXTENSIONS = {
    ".mp3", ".flac", ".wav", ".aac", ".ogg", ".m4a", ".opus", ".wma",
}

FORMAT_CODEC_MAP: dict[str, list[str]] = {
    "mp3": ["-c:a", "libmp3lame", "-q:a", "2"],
    "flac": ["-c:a", "flac"],
    "m4a": ["-c:a", "aac", "-b:a", "256k"],
    "aac": ["-c:a", "aac", "-b:a", "256k"],
    "opus": ["-c:a", "libopus", "-b:a", "128k"],
    "wav": ["-c:a", "pcm_s16le"],
    "ogg": ["-c:a", "libvorbis", "-q:a", "4"],
}

DEFAULT_THRESHOLD = "-40dB"
DEFAULT_MIN_SILENCE = 1.0
DEFAULT_MIN_TRACK = 5.0
DEFAULT_LEAD_IN = 0.15
DEFAULT_LEAD_OUT = 0.15
DEFAULT_PREFIX = "faixa"
DEFAULT_DIGITS = 2
DEFAULT_FORMAT = "mp3"
DEFAULT_OUTPUT_DIR = "separado"


THRESHOLD_RE = re.compile(r"^-?\d+(\.\d+)?(dB)?$")
PREFIX_RE = re.compile(r"^[\w\-]{1,40}$")


def is_valid_threshold(value: str) -> bool:
    """Aceita apenas valores como ``-40dB``/``-35.5``; evita injetar filtros no ffmpeg."""
    return bool(THRESHOLD_RE.match(value or ""))


def is_valid_prefix(value: str) -> bool:
    """Prefixo vira parte do nome do arquivo: sem separadores de caminho."""
    return bool(PREFIX_RE.match(value or ""))


@dataclass
class SplitConfig:
    output_dir: Path = Path(DEFAULT_OUTPUT_DIR)
    threshold: str = DEFAULT_THRESHOLD
    min_silence: float = DEFAULT_MIN_SILENCE
    min_track: float = DEFAULT_MIN_TRACK
    lead_in: float = DEFAULT_LEAD_IN
    lead_out: float = DEFAULT_LEAD_OUT
    fmt: str = DEFAULT_FORMAT
    bitrate: str = ""
    prefix: str = DEFAULT_PREFIX
    digits: int = DEFAULT_DIGITS
    adaptive: bool = False


@dataclass
class Segment:
    start: float
    end: float
    index: int = 0


@dataclass
class SplitResult:
    success: bool
    input_file: Path
    output_dir: Path | None = None
    tracks: list[Path] = field(default_factory=list)
    track_count: int = 0
    segments_found: int = 0
    total_duration: float = 0.0
    audio_info: dict = field(default_factory=dict)
    error: str | None = None
    elapsed: float = 0.0


ProgressCallback = Callable[[float, str], None]
CancelCheck = Callable[[], bool]


def _ffprobe(args: list[str], timeout: int = 60) -> str:
    result = subprocess.run(
        ["ffprobe", "-v", "quiet", *args],
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "ffprobe falhou")
    return result.stdout


def probe_audio(filepath: Path) -> dict[str, Any]:
    out = _ffprobe(
        ["-print_format", "json", "-show_format", "-show_streams", str(filepath)]
    )
    data = json.loads(out)
    fmt = data.get("format", {})
    info: dict[str, Any] = {
        "duration": float(fmt.get("duration", 0) or 0),
        "bitrate": int(fmt.get("bit_rate", 0) or 0),
        "format_name": fmt.get("format_name", ""),
    }
    for stream in data.get("streams", []):
        if stream.get("codec_type") == "audio":
            info["codec"] = stream.get("codec_name", "")
            info["sample_rate"] = int(stream.get("sample_rate", 0) or 0)
            break
    return info


def detect_silences(
    filepath: Path,
    threshold: str = DEFAULT_THRESHOLD,
    min_silence: float = DEFAULT_MIN_SILENCE,
) -> list[tuple[float, float]]:
    result = subprocess.run(
        [
            "ffmpeg", "-i", str(filepath),
            "-af", f"silencedetect=noise={threshold}:d={min_silence}",
            "-f", "null", "-",
        ],
        capture_output=True,
        text=True,
        timeout=300,
    )
    if result.returncode != 0:
        lines = result.stderr.strip().splitlines()
        detail = lines[-1] if lines else "falha desconhecida"
        raise RuntimeError(f"FFmpeg falhou na analise: {detail}")
    silences: list[tuple[float, float]] = []
    pending: float | None = None
    for line in result.stderr.splitlines():
        m = re.search(r"silence_start:\s*([\d.]+)", line)
        if m:
            pending = float(m.group(1))
            continue
        m = re.search(r"silence_end:\s*([\d.]+)", line)
        if m and pending is not None:
            silences.append((pending, float(m.group(1))))
            pending = None
    return silences


def adaptive_threshold(filepath: Path) -> tuple[str, float]:
    result = subprocess.run(
        [
            "ffmpeg", "-i", str(filepath),
            "-af", "volumedetect",
            "-f", "null", "-",
        ],
        capture_output=True,
        text=True,
        timeout=120,
    )
    match = re.search(r"mean_volume:\s*([-\d.]+)\s*dB", result.stderr)
    if match:
        mean_volume = float(match.group(1))
        # Clampa em -10dB: um valor positivo seria interpretado
        # pelo ffmpeg como amplitude linear (comportamento inesperado)
        threshold_db = min(mean_volume - 10, -10)
        return f"{threshold_db:.0f}dB", mean_volume
    return DEFAULT_THRESHOLD, -30


def build_segments(
    silences: list[tuple[float, float]],
    total_duration: float,
    lead_in: float = DEFAULT_LEAD_IN,
    lead_out: float = DEFAULT_LEAD_OUT,
    min_track: float = DEFAULT_MIN_TRACK,
) -> list[Segment]:
    """Converte silencios detectados em segmentos (faixas).

    Cada faixa termina ``lead_out`` segundos depois do inicio do silencio e a
    proxima comeca ``lead_in`` segundos antes do fim dele. Quando a soma das
    margens ultrapassa a duracao do silencio, o corte e feito no meio dele, de
    modo que as faixas nunca se sobrepoem nem "vazam" para a vizinha.
    Silencios que produziriam uma faixa menor que ``min_track`` sao ignorados.
    """
    segments: list[Segment] = []
    start = 0.0
    for sil_start, sil_end in silences:
        if sil_end <= sil_start:
            continue
        end = sil_start + lead_out
        next_start = max(0.0, sil_end - lead_in)
        if end > next_start:
            end = next_start = (sil_start + sil_end) / 2

        if sil_start <= 0.01:
            # Silencio no comeco do arquivo: apenas descarta ate o primeiro som.
            start = next_start
            continue
        if end - start >= min_track:
            segments.append(Segment(start=start, end=end, index=len(segments)))
            start = next_start

    if total_duration - start >= min_track:
        segments.append(
            Segment(start=start, end=total_duration, index=len(segments))
        )

    return segments


def split_audio(
    filepath: Path,
    output_dir: Path,
    segments: list[Segment],
    config: SplitConfig,
    progress: ProgressCallback | None = None,
    is_cancelled: CancelCheck | None = None,
) -> tuple[list[Path], list[str]]:
    codec_args = list(FORMAT_CODEC_MAP.get(config.fmt, FORMAT_CODEC_MAP["mp3"]))
    fmt = config.fmt.lstrip(".")
    if config.bitrate and fmt not in ("flac", "wav"):
        # Formatos lossless ignoram bitrate; nos demais ele sobrescreve a qualidade
        codec_args = [codec_args[0], codec_args[1], "-b:a", config.bitrate]
    files: list[Path] = []
    errors: list[str] = []
    total = len(segments)

    for i, seg in enumerate(segments, 1):
        if is_cancelled and is_cancelled():
            break
        out_name = f"{config.prefix}_{seg.index + 1:0{config.digits}d}.{fmt}"
        out_path = output_dir / out_name

        cmd = [
            "ffmpeg", "-y",
            "-ss", f"{seg.start:.3f}",
            "-i", str(filepath),
            "-t", f"{seg.end - seg.start:.3f}",
            "-map_metadata", "0",
        ] + codec_args + [str(out_path)]

        try:
            result = subprocess.run(
                cmd, capture_output=True, text=True, timeout=300
            )
        except subprocess.TimeoutExpired:
            errors.append(f"{out_name}: tempo esgotado no ffmpeg")
        else:
            if result.returncode != 0 or not out_path.exists():
                err_detail = result.stderr.strip().splitlines()
                err_detail = err_detail[-1] if err_detail else "falha no ffmpeg"
                errors.append(f"{out_name}: {err_detail}")
            else:
                files.append(out_path)

        if progress:
            progress(100.0 * i / total, out_name)

    return files, errors


def split_file(
    filepath: Path,
    config: SplitConfig,
    progress: ProgressCallback | None = None,
    is_cancelled: CancelCheck | None = None,
) -> SplitResult:
    start = time.time()

    if not config.adaptive and not is_valid_threshold(config.threshold):
        return SplitResult(
            success=False,
            input_file=filepath,
            error=f"Threshold invalido: {config.threshold!r} (use algo como -40dB)",
            elapsed=time.time() - start,
        )
    if not is_valid_prefix(config.prefix):
        return SplitResult(
            success=False,
            input_file=filepath,
            error="Prefixo invalido: use apenas letras, numeros, '_' e '-'",
            elapsed=time.time() - start,
        )

    if not filepath.exists():
        return SplitResult(
            success=False,
            input_file=filepath,
            error=f"Arquivo nao encontrado: {filepath}",
            elapsed=time.time() - start,
        )

    try:
        audio_info = probe_audio(filepath)
    except Exception as e:
        return SplitResult(
            success=False,
            input_file=filepath,
            error=f"Falha ao ler arquivo: {e}",
            elapsed=time.time() - start,
        )

    duration = audio_info.get("duration", 0)

    threshold = config.threshold
    if config.adaptive:
        threshold, _ = adaptive_threshold(filepath)

    try:
        silences = detect_silences(filepath, threshold, config.min_silence)
    except Exception as e:
        return SplitResult(
            success=False,
            input_file=filepath,
            error=str(e),
            elapsed=time.time() - start,
        )

    segments = build_segments(
        silences, duration, config.lead_in, config.lead_out, config.min_track
    )

    if not segments:
        return SplitResult(
            success=False,
            input_file=filepath,
            total_duration=duration,
            audio_info=audio_info,
            error=(
                "Nenhuma faixa detectada: nao ha silencios longos o suficiente. "
                "Tente um threshold mais alto (ex: -30dB) ou reduza o silencio minimo."
            ),
            elapsed=time.time() - start,
        )

    output_dir = config.output_dir / filepath.stem
    output_dir.mkdir(parents=True, exist_ok=True)

    tracks, errors = split_audio(
        filepath, output_dir, segments, config, progress, is_cancelled
    )

    return SplitResult(
        success=not errors,
        input_file=filepath,
        output_dir=output_dir,
        tracks=tracks,
        track_count=len(tracks),
        segments_found=len(segments),
        total_duration=duration,
        audio_info=audio_info,
        error="; ".join(errors) if errors else None,
        elapsed=time.time() - start,
    )


def find_audio_files(path: Path, recursive: bool = False) -> list[Path]:
    pattern = "**/*" if recursive else "*"
    files = [
        f
        for f in path.glob(pattern)
        if f.is_file() and f.suffix.lower() in AUDIO_EXTENSIONS
    ]
    return sorted(files)
