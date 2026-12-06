"""Testes puros (sem FFmpeg) da logica de segmentacao e validacoes."""

import pytest

from hyperdl.core import downloader, splitter


def test_segments_have_unique_sequential_indexes():
    # Regressao: um silencio "curto demais" gerava indices repetidos (faixa_02 duas vezes)
    segs = splitter.build_segments([(2, 3), (10, 11)], 20, 0.15, 0.15, 5)
    assert [s.index for s in segs] == [0, 1]


def test_segments_do_not_overlap_or_bleed():
    segs = splitter.build_segments([(6.0, 8.0)], 14.0, 0.15, 0.15, 5.0)
    assert len(segs) == 2
    first, second = segs
    assert first.start == 0.0
    assert first.end == pytest.approx(6.15)  # fim da faixa 1 + margem de saida
    assert second.start == pytest.approx(7.85)  # comeca um pouco antes do som
    assert first.end <= second.start


def test_segments_cut_in_middle_when_margins_exceed_silence():
    segs = splitter.build_segments([(6.0, 6.2)], 14.0, 0.5, 0.5, 5.0)
    assert segs[0].end == pytest.approx(6.1)
    assert segs[1].start == pytest.approx(6.1)


def test_leading_silence_is_dropped():
    segs = splitter.build_segments([(0.0, 3.0)], 12.0, 0.15, 0.15, 5.0)
    assert len(segs) == 1
    assert segs[0].start == pytest.approx(2.85)


def test_no_segments_for_short_audio():
    assert splitter.build_segments([], 3.0, 0.15, 0.15, 5.0) == []


@pytest.mark.parametrize("value", ["-40dB", "-35.5dB", "-30", "0dB"])
def test_threshold_valid(value):
    assert splitter.is_valid_threshold(value)


@pytest.mark.parametrize(
    "value", ["", "-40dB,amovie=/etc/passwd", "abc", "-40dB:d=0", "-40 dB"]
)
def test_threshold_invalid(value):
    assert not splitter.is_valid_threshold(value)


@pytest.mark.parametrize("value", ["../../etc/x", "a/b", "a\\b", "", "x" * 41])
def test_prefix_invalid(value):
    assert not splitter.is_valid_prefix(value)


def test_prefix_valid():
    assert splitter.is_valid_prefix("faixa_01-a")


@pytest.mark.parametrize(
    "url",
    [
        "https://www.youtube.com/watch?v=abc",
        "https://music.youtube.com/watch?v=abc",
        "https://youtu.be/abc",
        "ytsearch5:alguma musica",
    ],
)
def test_allowed_urls(url):
    assert downloader.is_allowed_url(url)


@pytest.mark.parametrize(
    "url",
    [
        "http://169.254.169.254/latest/meta-data/",
        "http://localhost:8000/api/files",
        "file:///etc/passwd",
        "https://evil.com/?u=youtube.com",
        "https://youtube.com.evil.com/watch",
        "https://user:pw@youtube.com/watch",
        "https://notyoutube.com/",
        "ytdl:https://x",
        "",
    ],
)
def test_blocked_urls(url):
    assert not downloader.is_allowed_url(url)


def test_allowed_domains_env(monkeypatch):
    monkeypatch.setenv("HYPERDL_ALLOWED_DOMAINS", "soundcloud.com")
    assert downloader.is_allowed_url("https://soundcloud.com/x/y")
    assert not downloader.is_allowed_url("https://youtube.com/watch?v=1")
