"""Разрез в тишине, темп и края записи (US-1.3, ФТ-3)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from detective.config import AudioConfig, Config, load
from detective.errors import DetectiveError
from detective.voicing.audio import Audio, quiet_cut, sounding, widened
from fakes import RATE, quiet, tone

REPO = Path(__file__).resolve().parents[2]
CUT = load(REPO / "tools/config.yaml", Config).voicing.cut
AUDIO = Audio(AudioConfig(rate=RATE, bitrate="192k", timeout_s=60))


def test_cut_falls_into_the_silence_before_a_late_boundary() -> None:
    pcm = np.concatenate([tone(1.0), quiet(0.2), tone(1.0)])
    cut = quiet_cut(pcm, RATE, 1.3, CUT)  # граница опоздала на 0,1 с внутрь речи
    assert cut is not None and 1.0 * RATE <= cut.at <= 1.2 * RATE and cut.db < CUT.quiet_db


def test_cut_falls_into_the_silence_after_an_early_boundary() -> None:
    """Живая запись 11.12.2026: граница — на конце прежней реплики, пауза начинается за ней."""
    pcm = np.concatenate([tone(1.0), quiet(0.3), tone(1.0)])
    cut = quiet_cut(pcm, RATE, 0.9, CUT)
    assert cut is not None and 1.0 * RATE <= cut.at <= 1.3 * RATE


def test_long_pause_after_the_first_word_is_not_the_pause_before_it() -> None:
    """Ревью Codex 11.12.2026: первое слово рассказа ушло бы за чужую реплику."""
    pcm = np.concatenate([tone(1.0), quiet(0.15), tone(0.2), quiet(0.6), tone(1.0)])
    cut = quiet_cut(pcm, RATE, 1.15, CUT)
    assert cut is not None and 1.0 * RATE <= cut.at <= 1.15 * RATE


def test_stop_after_the_first_word_is_not_the_pause_before_it() -> None:
    """Серия 11.12.2026, «…watching anybody. At ten»: метка опоздала, и пауза рассказа встала в смычку «At | ten»."""
    pcm = np.concatenate([tone(1.0), quiet(0.4), tone(0.2), quiet(0.08), tone(1.0)])
    cut = quiet_cut(pcm, RATE, 1.6, CUT)
    assert cut is not None and 1.0 * RATE <= cut.at <= 1.4 * RATE


def test_pause_well_before_a_late_boundary_is_found() -> None:
    """Серия 11.12.2026, «And that's that. | Inspector!»: граница опоздала на 0,37 с, в середину слова."""
    pcm = np.concatenate([tone(1.0), quiet(0.3), tone(1.0)])
    cut = quiet_cut(pcm, RATE, 1.67, CUT)
    assert cut is not None and 1.0 * RATE <= cut.at <= 1.3 * RATE


def test_pause_before_the_previous_word_is_not_the_pause_after_it() -> None:
    """Ревью Codex 11.12.2026, «We | wait. Go.»: настоящая пауза коротка, а подходящая по длине — уже за словом."""
    pcm = np.concatenate([tone(0.5), quiet(0.15), tone(0.25), quiet(0.08), tone(0.5)])
    assert quiet_cut(pcm, RATE, 0.95, CUT) is not None, "без слова перед границей пауза годится"
    assert quiet_cut(pcm, RATE, 0.95, CUT, word_s=0.65) is None


def test_stop_inside_a_word_is_not_a_pause() -> None:
    pcm = np.concatenate([tone(1.0), quiet(0.05), tone(1.0)])
    assert quiet_cut(pcm, RATE, 1.0, CUT) is None


def test_pause_between_cues_wins_over_a_short_silence_inside_a_word() -> None:
    pcm = np.concatenate([tone(1.0), quiet(0.12), tone(0.1), quiet(0.03), tone(1.0)])
    cut = quiet_cut(pcm, RATE, 1.2, CUT)
    assert cut is not None and 1.0 * RATE <= cut.at <= 1.12 * RATE


def test_no_silence_no_cut() -> None:
    assert quiet_cut(tone(2.0), RATE, 1.0, CUT) is None


def test_pause_after_the_direction_is_found() -> None:
    """Вторая серия 16.12.2026, «Don't, miss. | [guilty, rattling it off] He came…»: граница — на начале пометки, а
    пауза — в конце её, прямо перед первым словом."""
    pcm = np.concatenate([tone(1.0), quiet(0.15), tone(0.2), quiet(0.6), tone(1.0)])
    assert quiet_cut(pcm, RATE, 0.75, CUT) is None, "без пометки пауза дальше стоит уже за словом"
    cut = quiet_cut(pcm, RATE, 0.75, CUT, speech_s=1.15)
    assert cut is not None and 1.0 * RATE <= cut.at <= 1.15 * RATE


def test_silence_out_of_reach_is_not_used() -> None:
    pcm = np.concatenate([tone(1.0), quiet(0.2), tone(1.0)])
    assert quiet_cut(pcm, RATE, 1.8, CUT) is None


@pytest.mark.parametrize("tempo", [0.93, 0.5, 1.25])
def test_tempo_changes_the_length_and_keeps_the_pitch(tempo: float) -> None:
    got = AUDIO.tempo(tone(2.0, 440.0), tempo)
    assert len(got) / RATE == pytest.approx(2.0 / tempo, abs=0.06)
    spectrum = np.abs(np.fft.rfft(got))
    assert float(np.argmax(spectrum)) * RATE / len(got) == pytest.approx(440.0, abs=5)


def test_tempo_one_leaves_the_sound_alone() -> None:
    pcm = tone(0.5)
    assert AUDIO.tempo(pcm, 1.0) is pcm


def test_edges_keep_only_the_margin() -> None:
    pcm = np.concatenate([quiet(1.0), tone(1.0), quiet(1.0)])
    first, last = widened(sounding(pcm, RATE, CUT), len(pcm), round(0.15 * RATE))
    assert (first / RATE, last / RATE) == pytest.approx((0.85, 2.15), abs=0.03)
    assert widened(sounding(quiet(1.0), RATE, CUT), RATE, round(0.15 * RATE)) == (0, 0)


def test_unreadable_sound_is_refused(tmp_path: Path) -> None:
    file = tmp_path / "x.mp3"
    file.write_bytes(b"not audio")
    with pytest.raises(DetectiveError, match="ffmpeg"):
        AUDIO.read(file)


def test_lossless_file_keeps_the_sound_as_it_is(tmp_path: Path) -> None:
    """Звук чистовика сжимается один раз: в серии без потерь он такой же, каким его собрали."""
    pcm = np.concatenate([tone(0.5), quiet(0.1), 0.5 * tone(0.3, 330.0)])
    AUDIO.write(tmp_path / "episode.flac", pcm)
    back = AUDIO.read(tmp_path / "episode.flac")
    assert len(back) == len(pcm)
    assert np.max(np.abs(back - pcm)) < 2**-22, "24 бита, а не 16"
