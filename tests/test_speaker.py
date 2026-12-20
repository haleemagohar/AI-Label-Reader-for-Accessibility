"""Speech tests. A fake voice records what would be spoken; a fake SAPI object records
the exact Windows SAPI calls, so the COM logic is tested without Windows."""
import threading
import time

from tts.speaker import (
    SAPI_FLAG_ASYNC,
    SAPI_FLAG_IS_NOT_XML,
    SAPI_FLAG_PURGE_BEFORE_SPEAK,
    STATE_FINISHED,
    STATE_STOPPED,
    SapiVoice,
    Speaker,
    words_per_minute_to_sapi_rate,
)

WAIT_SECONDS = 3


class FakeVoice:
    """Records what would be spoken. Optionally blocks until released or stopped."""

    def __init__(self, spoken: list[str], block_until: threading.Event | None = None):
        self.spoken = spoken
        self.block_until = block_until
        self.rates: list[int] = []

    def speak(self, text, words_per_minute, is_stopped, is_paused):
        self.spoken.append(text)
        self.rates.append(words_per_minute)
        while self.block_until is not None and not self.block_until.is_set():
            if is_stopped():
                return
            time.sleep(0.005)


class StateRecorder:
    def __init__(self):
        self.states: list[str] = []
        self.finished = threading.Event()
        self.stopped = threading.Event()

    def __call__(self, state: str) -> None:
        self.states.append(state)
        if state == STATE_FINISHED:
            self.finished.set()
        if state == STATE_STOPPED:
            self.stopped.set()


def wait_until(condition, seconds=WAIT_SECONDS) -> bool:
    deadline = time.time() + seconds
    while time.time() < deadline:
        if condition():
            return True
        time.sleep(0.005)
    return False


def read_to_end(speaker: Speaker, text: str, recorder: StateRecorder) -> None:
    recorder.finished.clear()
    speaker.speak(text)
    assert recorder.finished.wait(WAIT_SECONDS), "speaker did not finish in time"


# ---------- Speaker (worker thread logic) ----------

def test_reads_every_chunk_in_order_and_reports_progress():
    spoken, progress, recorder = [], [], StateRecorder()
    speaker = Speaker(on_progress=lambda index, total: progress.append((index, total)), on_state=recorder,
                      voice_factory=lambda: FakeVoice(spoken))
    read_to_end(speaker, "Summary.\nFirst fact. Second fact.", recorder)
    assert spoken == ["Summary.", "First fact.", "Second fact."]
    assert progress == [(1, 3), (2, 3), (3, 3)]
    speaker.shutdown()


def test_second_read_works_after_the_first_one_finished():
    """Regression test: the second Read press used to fail with 'run loop already started'."""
    spoken, errors, recorder = [], [], StateRecorder()
    created = []

    def factory():
        created.append(1)
        return FakeVoice(spoken)

    speaker = Speaker(on_error=errors.append, on_state=recorder, voice_factory=factory)
    read_to_end(speaker, "One. Two.", recorder)
    read_to_end(speaker, "Three. Four.", recorder)
    read_to_end(speaker, "Five.", recorder)
    assert spoken == ["One.", "Two.", "Three.", "Four.", "Five."]
    assert errors == []
    assert len(created) == 1  # one voice, one thread, for the whole program
    speaker.shutdown()


def test_stop_prevents_the_remaining_chunks_from_being_read():
    spoken, recorder, release = [], StateRecorder(), threading.Event()
    speaker = Speaker(on_state=recorder, voice_factory=lambda: FakeVoice(spoken, release))
    speaker.speak("One. Two. Three.")
    assert wait_until(lambda: spoken)
    speaker.stop()
    assert recorder.stopped.wait(WAIT_SECONDS)
    assert spoken == ["One."]
    assert STATE_FINISHED not in recorder.states
    speaker.shutdown()


def test_new_reading_replaces_the_current_one():
    spoken, recorder, release = [], StateRecorder(), threading.Event()
    speaker = Speaker(on_state=recorder, voice_factory=lambda: FakeVoice(spoken, release))
    speaker.speak("Old one. Old two. Old three.")
    assert wait_until(lambda: spoken)
    release.set()  # later chunks finish instantly
    read_to_end(speaker, "New one. New two.", recorder)
    assert spoken[-2:] == ["New one.", "New two."]
    assert "Old three." not in spoken
    speaker.shutdown()


def test_pause_holds_the_next_chunk_until_resume():
    spoken, recorder = [], StateRecorder()
    speaker = Speaker(on_state=recorder, voice_factory=lambda: FakeVoice(spoken))
    speaker.pause()
    speaker.speak("One. Two.")  # speak() always starts unpaused ...
    assert wait_until(lambda: len(spoken) >= 1)
    speaker.pause()  # ... so pause now, between chunks
    time.sleep(0.15)
    count_while_paused = len(spoken)
    time.sleep(0.15)
    assert len(spoken) == count_while_paused or recorder.finished.is_set()
    speaker.resume()
    assert recorder.finished.wait(WAIT_SECONDS)
    assert spoken == ["One.", "Two."]
    speaker.shutdown()


def test_stop_while_paused_ends_the_reading():
    spoken, recorder, release = [], StateRecorder(), threading.Event()
    speaker = Speaker(on_state=recorder, voice_factory=lambda: FakeVoice(spoken, release))
    speaker.speak("One. Two.")
    assert wait_until(lambda: spoken)
    speaker.pause()
    speaker.stop()
    assert recorder.stopped.wait(WAIT_SECONDS)
    assert not speaker.is_paused
    speaker.shutdown()


def test_voice_failure_is_reported_and_a_later_read_can_recover():
    errors, recorder, spoken = [], StateRecorder(), []
    attempts = []

    def flaky_factory():
        attempts.append(1)
        if len(attempts) == 1:
            raise RuntimeError("no voices installed")
        return FakeVoice(spoken)

    speaker = Speaker(on_error=errors.append, on_state=recorder, voice_factory=flaky_factory)
    speaker.speak("Hello there.")
    assert wait_until(lambda: errors)
    assert "no voices installed" in errors[0]
    read_to_end(speaker, "Second try.", recorder)
    assert spoken == ["Second try."]
    speaker.shutdown()


def test_speech_rate_is_clamped_and_used():
    spoken, recorder = [], StateRecorder()
    voice = FakeVoice(spoken)
    speaker = Speaker(on_state=recorder, voice_factory=lambda: voice)
    speaker.set_speech_rate(10_000)
    assert speaker.speech_rate == 260
    speaker.set_speech_rate(1)
    assert speaker.speech_rate == 80
    speaker.set_speech_rate(150)
    read_to_end(speaker, "Fast or slow.", recorder)
    assert voice.rates == [150]
    speaker.shutdown()


def test_text_is_prepared_for_speech_before_reading():
    spoken, recorder = [], StateRecorder()
    speaker = Speaker(on_state=recorder, voice_factory=lambda: FakeVoice(spoken))
    read_to_end(speaker, "Fat 12g. Best before 12/2027.", recorder)
    assert spoken == ["Fat 12 grams.", "Best before December 2027."]
    speaker.shutdown()


def test_shutdown_ends_the_worker_thread():
    speaker = Speaker(voice_factory=lambda: FakeVoice([]))
    speaker.speak("Hi.")
    speaker.shutdown()
    assert not any(thread.name == "speech" and thread.is_alive() for thread in threading.enumerate())


def test_empty_text_does_nothing():
    created = []
    speaker = Speaker(voice_factory=lambda: created.append(1) or FakeVoice([]))
    speaker.speak("  •  ")
    time.sleep(0.05)
    assert created == []


# ---------- SapiVoice (exact Windows SAPI calls) ----------

class FakeSapi:
    """Pretends to be the SAPI.SpVoice COM object and records every call."""

    def __init__(self, busy_polls=3, on_poll=None):
        self.calls: list[tuple] = []
        self.Rate = 0
        self._busy_polls = busy_polls
        self._on_poll = on_poll

    def Speak(self, text, flags):
        self.calls.append(("Speak", text, flags))

    def WaitUntilDone(self, milliseconds):
        if self._on_poll:
            self._on_poll(self)
        self._busy_polls -= 1
        return self._busy_polls < 0

    def Pause(self):
        self.calls.append(("Pause",))

    def Resume(self):
        self.calls.append(("Resume",))


def test_sapi_reads_plain_text_asynchronously_at_the_right_rate():
    sapi = FakeSapi(busy_polls=0)
    SapiVoice(sapi).speak("Less than <5g fat", 175, lambda: False, lambda: False)
    assert sapi.Rate == 0
    assert sapi.calls == [("Speak", "Less than <5g fat", SAPI_FLAG_ASYNC | SAPI_FLAG_IS_NOT_XML)]


def test_sapi_pause_and_resume_are_balanced():
    paused = {"value": False}
    poll_count = {"n": 0}

    def on_poll(_sapi):
        poll_count["n"] += 1
        paused["value"] = poll_count["n"] in (2, 3)  # paused for two polls, then resumed

    sapi = FakeSapi(busy_polls=5, on_poll=on_poll)
    SapiVoice(sapi).speak("Text", 175, lambda: False, lambda: paused["value"])
    names = [call[0] for call in sapi.calls]
    assert names.count("Pause") == names.count("Resume") == 1


def test_sapi_stop_while_paused_resumes_then_purges():
    """If the voice stayed paused, the next reading would be silent."""
    state = {"paused": True, "stopped": False}

    def on_poll(_sapi):
        state["stopped"] = len(_sapi.calls) >= 2  # stop after the voice has been paused

    sapi = FakeSapi(busy_polls=10, on_poll=on_poll)
    SapiVoice(sapi).speak("Text", 175, lambda: state["stopped"], lambda: state["paused"])
    names = [call[0] for call in sapi.calls]
    assert names == ["Speak", "Pause", "Resume", "Speak"]
    purge = sapi.calls[-1]
    assert purge[1] == "" and purge[2] & SAPI_FLAG_PURGE_BEFORE_SPEAK


def test_words_per_minute_maps_into_sapi_range():
    assert words_per_minute_to_sapi_rate(175) == 0
    assert words_per_minute_to_sapi_rate(80) == -10
    assert words_per_minute_to_sapi_rate(260) == 9
    assert -10 <= words_per_minute_to_sapi_rate(1000) <= 10
