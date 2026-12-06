"""Testes do motor de separacao de faixas (offline, gera audio com FFmpeg)."""

import subprocess
from pathlib import Path

import pytest

from hyperdl.core import splitter
from hyperdl.core.utils import ensure_ffmpeg

pytestmark = pytest.mark.skipif(
    not ensure_ffmpeg(), reason="FFmpeg nao encontrado"
)


def make_test_wav(path: Path) -> None:
    """Gera audio de 14s: 6s tom + 2s silencio + 6s tom."""
    cmd = [
        "ffmpeg", "-y",
        "-f", "lavfi", "-i", "sine=frequency=440:duration=6",
        "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100:duration=2",
        "-f", "lavfi", "-i", "sine=frequency=880:duration=6",
        "-filter_complex", "[0][1][2]concat=n=3:v=0:a=1",
        str(path),
    ]
    subprocess.run(cmd, capture_output=True, check=True, timeout=60)


def test_probe_audio(tmp_path):
    wav = tmp_path / "probe.wav"
    make_test_wav(wav)
    info = splitter.probe_audio(wav)
    assert info["duration"] == pytest.approx(14.0, abs=0.5)
    assert info["codec"] == "pcm_s16le"


def test_detect_silences(tmp_path):
    wav = tmp_path / "silencio.wav"
    make_test_wav(wav)
    silences = splitter.detect_silences(wav, "-40dB", 1.0)
    assert len(silences) == 1
    start, end = silences[0]
    assert 5.9 <= start < end <= 8.5


def test_split_file_generates_tracks(tmp_path):
    wav = tmp_path / "album.wav"
    make_test_wav(wav)
    cfg = splitter.SplitConfig(
        output_dir=tmp_path / "out",
        threshold="-40dB",
        min_silence=1.0,
        min_track=5.0,
    )
    result = splitter.split_file(wav, cfg)
    assert result.success
    assert result.segments_found == 2
    assert result.track_count == 2
    assert all(t.exists() for t in result.tracks)
    assert result.output_dir is not None
    assert len(list(result.output_dir.iterdir())) == 2


def test_split_file_missing():
    cfg = splitter.SplitConfig(output_dir=Path("nao_existe"))
    result = splitter.split_file(Path("arquivo_inexistente.mp3"), cfg)
    assert not result.success
    assert "nao encontrado" in (result.error or "")


def test_find_audio_files(tmp_path):
    (tmp_path / "a.mp3").touch()
    (tmp_path / "b.txt").touch()
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "c.flac").touch()
    assert len(splitter.find_audio_files(tmp_path)) == 1
    assert len(splitter.find_audio_files(tmp_path, recursive=True)) == 2


def make_three_track_wav(path: Path) -> None:
    """Gera audio de 22s: 3 tons de 6s separados por 2s de silencio."""
    cmd = [
        "ffmpeg", "-y",
        "-f", "lavfi", "-i", "sine=frequency=440:duration=6",
        "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100:duration=2",
        "-f", "lavfi", "-i", "sine=frequency=660:duration=6",
        "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100:duration=2",
        "-f", "lavfi", "-i", "sine=frequency=880:duration=6",
        "-filter_complex", "[0][1][2][3][4]concat=n=5:v=0:a=1",
        str(path),
    ]
    subprocess.run(cmd, capture_output=True, check=True, timeout=60)


def test_split_three_tracks_unique_names_and_no_overlap(tmp_path):
    wav = tmp_path / "tres.wav"
    make_three_track_wav(wav)
    cfg = splitter.SplitConfig(output_dir=tmp_path / "out", fmt="wav", min_track=5.0)
    result = splitter.split_file(wav, cfg)
    assert result.success, result.error
    assert result.track_count == 3
    names = sorted(t.name for t in result.tracks)
    assert names == ["faixa_01.wav", "faixa_02.wav", "faixa_03.wav"]
    # nenhuma faixa deve passar muito de 6s de tom + margens (sem "vazar" na vizinha)
    for t in result.tracks:
        assert splitter.probe_audio(t)["duration"] < 6.6


def test_split_rejects_invalid_threshold_and_prefix(tmp_path):
    wav = tmp_path / "x.wav"
    wav.write_bytes(b"x")
    bad_thr = splitter.split_file(wav, splitter.SplitConfig(threshold="-40dB,x=1"))
    assert not bad_thr.success and "Threshold" in bad_thr.error
    bad_pre = splitter.split_file(wav, splitter.SplitConfig(prefix="../x"))
    assert not bad_pre.success and "Prefixo" in bad_pre.error
