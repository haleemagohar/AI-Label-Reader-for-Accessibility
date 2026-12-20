
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from tts.speaker import STATE_ERROR, STATE_FINISHED, Speaker, create_default_voice  # noqa: E402

LONG_TEXT = ("This is a long test sentence that keeps going so that you can hear the pause and the resume "
             "working in the middle of the speech, and then it carries on with even more words until the end. "
             "Here is a second sentence. And here is a third sentence to finish the test.")
FINISH_TIMEOUT_SECONDS = 30
start_time = time.time()
finished = threading.Event()
errors: list[str] = []


def log(message: str) -> None:
    print(f"[{time.time() - start_time:5.1f}s] {message}", flush=True)


def on_state(state: str) -> None:
    log(f"   state: {state}")
    if state in (STATE_FINISHED, STATE_ERROR):
        finished.set()


def on_error(message: str) -> None:
    errors.append(message)
    log(f"   ERROR: {message}")


def read_and_wait(speaker: Speaker, text: str) -> bool:
    finished.clear()
    speaker.speak(text)
    done = finished.wait(FINISH_TIMEOUT_SECONDS)
    if not done:
        log("   FAIL: did not finish in time")
    return done


def main() -> None:
    try:
        voice = create_default_voice()
    except Exception as error:  # no SAPI and no pyttsx3: nothing can be tested
        log(f"FAIL: no speech voice could be created: {error!r}")
        log("Check that 'pip install -r requirements.txt' succeeded and that Windows has a voice "
            "installed (Settings > Time & language > Speech).")
        sys.exit(1)
    log(f"Voice in use: {type(voice).__name__} (SapiVoice is the best one)")
    speaker = Speaker(on_state=on_state, on_error=on_error, voice_factory=lambda: voice)

    log("Step 1: first reading")
    read_and_wait(speaker, "Step one. This is the first reading.")
    log("Step 2: second reading straight after")
    read_and_wait(speaker, "Step two. This is the second reading.")

    log("Step 3: long text, pause after 2 seconds")
    finished.clear()
    speaker.speak(LONG_TEXT)
    time.sleep(2)
    speaker.pause()
    log("   PAUSED - you should hear silence for 3 seconds")
    time.sleep(3)
    speaker.resume()
    log("   RESUMED")
    time.sleep(2)

    log("Step 4: STOP")
    speaker.stop()
    time.sleep(1)

    log("Step 5: read again after stopping")
    read_and_wait(speaker, "Step five. Reading again after stopping works.")
    log("Step 6: symbols and units")
    read_and_wait(speaker, "Step six. <5g fat & 1/2 cup.")

    speaker.shutdown()
    log("Done. " + ("No errors were reported." if not errors else f"{len(errors)} error(s) reported."))


if __name__ == "__main__":
    main()
