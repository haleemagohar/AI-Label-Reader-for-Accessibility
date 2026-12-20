"""Text-to-speech with play, pause, resume, stop and speed control.

Design (why it is built this way):
* Windows speech (SAPI) is a COM object. A COM object must only be used by the
  thread that created it, and COM must be initialised on that thread.
* So ONE long-lived worker thread owns the voice for the whole program. The
  interface never touches the voice; it only puts requests in a queue. This also
  removes the old bug where a second "Read" started a second speech loop
  ("run loop already started").
* Each request carries its own stop flag, so "Stop" or a new "Read" ends the old
  reading at once (SAPI stops mid-sentence; the pyttsx3 fallback stops between
  sentences).

Voices, best first: Windows SAPI through comtypes (late binding, no generated
files, real pause/resume), then pyttsx3. Tests pass in a fake voice instead.
"""
import logging
import queue
import threading
from dataclasses import dataclass
from typing import Callable, Optional, Protocol

import config
from tts.speech_text import prepare_for_speech, split_into_chunks

logger = logging.getLogger(__name__)

# SAPI SpeechVoiceSpeakFlags (see Microsoft SAPI 5.4 documentation)
SAPI_FLAG_ASYNC = 1  # SVSFlagsAsync: Speak returns at once
SAPI_FLAG_PURGE_BEFORE_SPEAK = 2  # SVSFPurgeBeforeSpeak: throw away queued speech
SAPI_FLAG_IS_NOT_XML = 16  # SVSFIsNotXML: read "<5g" as text, not as an XML tag
SAPI_POLL_MILLISECONDS = 100
SAPI_RATE_CENTER_WPM = 175  # SAPI rate 0 is roughly 175 words per minute
SAPI_WPM_PER_STEP = 9
SAPI_MAX_RATE = 10
WORKER_JOIN_SECONDS = 2.0

STATE_SPEAKING = "speaking"
STATE_PAUSED = "paused"
STATE_STOPPED = "stopped"
STATE_FINISHED = "finished"
STATE_ERROR = "error"


def words_per_minute_to_sapi_rate(words_per_minute: int) -> int:
    """Convert words per minute to SAPI's -10..10 speed scale."""
    step = round((words_per_minute - SAPI_RATE_CENTER_WPM) / SAPI_WPM_PER_STEP)
    return max(-SAPI_MAX_RATE, min(SAPI_MAX_RATE, step))


class Voice(Protocol):
    """A speech engine that reads one chunk of text and returns when it is finished."""

    def speak(
        self,
        text: str,
        words_per_minute: int,
        is_stopped: Callable[[], bool],
        is_paused: Callable[[], bool],
    ) -> None: ...


class SapiVoice:
    """Windows SAPI voice. Supports stopping and pausing in the middle of a sentence.

    `sapi_object` can be passed in by the tests; normally it is created here.
    """

    def __init__(self, sapi_object=None):
        if sapi_object is None:
            import comtypes.client  # Windows only

            # dynamic=True uses late binding: comtypes does not have to generate
            # wrapper files on disk (safer inside OneDrive and in the .exe).
            sapi_object = comtypes.client.CreateObject("SAPI.SpVoice", dynamic=True)
        self._voice = sapi_object

    def speak(self, text, words_per_minute, is_stopped, is_paused) -> None:
        self._voice.Rate = words_per_minute_to_sapi_rate(words_per_minute)
        self._voice.Speak(text, SAPI_FLAG_ASYNC | SAPI_FLAG_IS_NOT_XML)
        is_voice_paused = False
        try:
            while not self._voice.WaitUntilDone(SAPI_POLL_MILLISECONDS):
                if is_stopped():
                    break
                wants_pause = is_paused()
                if wants_pause and not is_voice_paused:
                    self._voice.Pause()
                    is_voice_paused = True
                elif is_voice_paused and not wants_pause:
                    self._voice.Resume()
                    is_voice_paused = False
        finally:
            # Pause/Resume calls must stay balanced, or the voice stays silent
            # for the next reading. Resume first, then throw away what is left.
            if is_voice_paused:
                self._voice.Resume()
            if is_stopped():
                self._voice.Speak("", SAPI_FLAG_ASYNC | SAPI_FLAG_PURGE_BEFORE_SPEAK | SAPI_FLAG_IS_NOT_XML)


class Pyttsx3Voice:
    """Fallback voice. Pause and stop take effect between sentences."""

    def __init__(self):
        import pyttsx3  # imported here so the app still starts if pyttsx3 is missing

        self._pyttsx3 = pyttsx3
        self._engine = pyttsx3.init()

    def speak(self, text, words_per_minute, is_stopped, is_paused) -> None:
        try:
            self._engine.setProperty("rate", words_per_minute)
            self._engine.say(text)
            self._engine.runAndWait()
        except RuntimeError:
            # pyttsx3 keeps a "loop running" flag that stays stuck after an error.
            # A brand-new engine (not the cached one from init()) clears it.
            self._engine = self._pyttsx3.Engine()
            raise


def create_default_voice() -> Voice:
    """Prefer Windows SAPI; fall back to pyttsx3 when SAPI is unavailable."""
    try:
        return SapiVoice()
    except Exception:  # comtypes missing, not Windows, or no SAPI voices installed
        logger.info("SAPI voice unavailable, falling back to pyttsx3", exc_info=True)
        return Pyttsx3Voice()


def _initialise_com() -> bool:
    """Windows speech needs COM initialised (single-threaded apartment) on its thread."""
    try:
        import comtypes

        comtypes.CoInitializeEx(comtypes.COINIT_APARTMENTTHREADED)
        return True
    except Exception:  # not Windows, comtypes missing, or already initialised differently
        return False


def _release_com() -> None:
    try:
        import comtypes

        comtypes.CoUninitialize()
    except Exception:
        logger.debug("CoUninitialize failed", exc_info=True)


@dataclass
class _SpeechRequest:
    chunks: list[str]
    stop_event: threading.Event


class Speaker:
    """Reads text aloud on one background thread, one short chunk at a time.

    All public methods are safe to call from the interface thread. The callbacks
    (`on_progress`, `on_state`, `on_error`) are called from the speech thread, so
    the interface must hand them over to its own thread (the GUI uses a queue).
    """

    def __init__(
        self,
        on_error: Optional[Callable[[str], None]] = None,
        on_progress: Optional[Callable[[int, int], None]] = None,
        on_state: Optional[Callable[[str], None]] = None,
        voice_factory: Callable[[], Voice] = create_default_voice,
    ):
        self._on_error = on_error
        self._on_progress = on_progress
        self._on_state = on_state
        self._voice_factory = voice_factory
        self._requests: "queue.Queue[Optional[_SpeechRequest]]" = queue.Queue()
        self._current_stop_event = threading.Event()
        self._resume_event = threading.Event()
        self._resume_event.set()
        self._lock = threading.Lock()
        self._worker: Optional[threading.Thread] = None
        self.speech_rate = config.DEFAULT_SPEECH_RATE

    # ---------- controls (called from the interface) ----------

    def set_speech_rate(self, rate: int) -> None:
        """Clamp and store the speech rate (words per minute). Applies from the next sentence."""
        self.speech_rate = max(config.MIN_SPEECH_RATE, min(config.MAX_SPEECH_RATE, int(rate)))

    @property
    def is_paused(self) -> bool:
        return not self._resume_event.is_set()

    def speak(self, text: str) -> None:
        """Start reading text, replacing anything currently being read."""
        chunks = split_into_chunks(prepare_for_speech(text), config.MAX_SPEECH_CHUNK_CHARACTERS)
        if not chunks:
            return
        with self._lock:
            self._current_stop_event.set()  # end the previous reading
            self._current_stop_event = threading.Event()
            self._resume_event.set()
            self._requests.put(_SpeechRequest(chunks, self._current_stop_event))
            self._ensure_worker_running()

    def pause(self) -> None:
        self._resume_event.clear()
        self._notify_state(STATE_PAUSED)

    def resume(self) -> None:
        self._resume_event.set()
        self._notify_state(STATE_SPEAKING)

    def toggle_pause(self) -> None:
        self.resume() if self.is_paused else self.pause()

    def stop(self) -> None:
        with self._lock:
            self._current_stop_event.set()
            self._resume_event.set()  # release a paused reading so it can end

    def shutdown(self) -> None:
        """Stop speaking and end the worker thread (call when the window closes)."""
        self.stop()
        self._requests.put(None)
        if self._worker is not None:
            self._worker.join(WORKER_JOIN_SECONDS)

    # ---------- worker thread ----------

    def _ensure_worker_running(self) -> None:
        if self._worker is None or not self._worker.is_alive():
            self._worker = threading.Thread(target=self._run_worker, name="speech", daemon=True)
            self._worker.start()

    def _notify_state(self, state: str) -> None:
        if self._on_state:
            self._on_state(state)

    def _run_worker(self) -> None:
        com_started = _initialise_com()
        voice: Optional[Voice] = None
        try:
            while True:
                request = self._requests.get()
                if request is None:
                    break
                if request.stop_event.is_set():
                    continue  # replaced by a newer request before it started
                if voice is None:
                    voice = self._create_voice()
                    if voice is None:
                        continue
                if not self._read_request(voice, request):
                    voice = None  # a voice that failed is rebuilt for the next reading
        finally:
            voice = None  # release the COM object before COM is shut down on this thread
            if com_started:
                _release_com()

    def _create_voice(self) -> Optional[Voice]:
        try:
            return self._voice_factory()
        except Exception as error:  # speech engines raise many driver-specific errors
            logger.exception("No speech voice could be created")
            self._report_error(f"Speech is unavailable on this computer: {error}")
            return None

    def _read_request(self, voice: Voice, request: _SpeechRequest) -> bool:
        """Read every chunk of one request. Returns False if the voice failed."""
        total = len(request.chunks)
        self._notify_state(STATE_SPEAKING)
        try:
            for index, chunk in enumerate(request.chunks, start=1):
                while not self._resume_event.wait(SAPI_POLL_MILLISECONDS / 1000):
                    if request.stop_event.is_set():
                        break
                if request.stop_event.is_set():
                    self._notify_state(STATE_STOPPED)
                    return True
                if self._on_progress:
                    self._on_progress(index, total)
                voice.speak(
                    chunk,
                    self.speech_rate,
                    request.stop_event.is_set,
                    lambda: not self._resume_event.is_set(),
                )
        except Exception as error:
            logger.exception("Text-to-speech failed")
            self._report_error(f"Speech stopped because of an error: {error}")
            return False
        self._notify_state(STATE_STOPPED if request.stop_event.is_set() else STATE_FINISHED)
        return True

    def _report_error(self, message: str) -> None:
        self._notify_state(STATE_ERROR)
        if self._on_error:
            self._on_error(message)
