"""Progress lines carry counts, rate and an estimate, on the right stream."""

from __future__ import annotations

import io

from rackhound.progress import Progress, _clock


class TtyStream(io.StringIO):
    def isatty(self) -> bool:  # type: ignore[override]
        return True


def test_tty_redraws_in_place_and_finishes_the_line():
    stream = TtyStream()
    progress = Progress(mode="auto", stream=stream, interval=0)
    progress.start("processing", 4)
    progress.advance(2)
    progress.finish()

    text = stream.getvalue()
    assert "\r" in text
    assert "processing" in text
    assert "2/4" in text
    assert "eta " in text
    assert text.endswith("\n")


def test_start_alone_prints_nothing():
    for mode in ("auto", "plain"):
        stream = TtyStream() if mode == "auto" else io.StringIO()
        progress = Progress(mode=mode, stream=stream, interval=0, log_interval=0)
        progress.start("Discovering machines", 10)
        assert stream.getvalue() == ""
        progress.finish()
        assert "Discovering machines" in stream.getvalue()


def test_plain_mode_emits_lines():
    stream = io.StringIO()
    progress = Progress(mode="plain", stream=stream, log_interval=0)
    progress.start("reports", 2)
    progress.advance(1)
    progress.note("found 7 reports")
    progress.finish()

    text = stream.getvalue()
    assert "reports" in text
    assert "1/2" in text
    assert "found 7 reports" in text
    assert "\r" not in text


def test_none_mode_is_silent():
    stream = io.StringIO()
    progress = Progress(mode="none", stream=stream)
    progress.start("processing", 1)
    progress.advance()
    progress.note("should not appear")
    progress.finish()
    assert stream.getvalue() == ""


def test_unknown_total_shows_a_count_without_percentage():
    stream = io.StringIO()
    progress = Progress(mode="plain", stream=stream, log_interval=0)
    progress.start("selecting")
    progress.advance(1200)
    progress.finish()
    text = stream.getvalue()
    assert "selecting" in text
    assert "1200" in text
    assert "%" not in text


def test_step_counter_shows_position_in_the_plan():
    stream = io.StringIO()
    progress = Progress(mode="plain", stream=stream, log_interval=0)
    progress.set_steps(3)
    progress.start("selecting")
    progress.finish()
    progress.start("machines", 1)
    progress.finish()
    text = stream.getvalue()
    assert "[1/3]" in text
    assert "[2/3]" in text


def test_clock():
    assert _clock(65) == "01:05"
    assert _clock(3661) == "1:01:01"
    assert _clock(-1) == "--:--"
