"""The four speech models. They run on this PC, and nothing they get leaves it."""

from __future__ import annotations

import contextlib
import importlib
import json
import os
import sys
import time
from collections.abc import Callable
from functools import partial
from types import ModuleType
from typing import TYPE_CHECKING, Any, Literal

from jarvis import log

if TYPE_CHECKING:
    from pathlib import Path

    import numpy as np
    from faster_whisper import WhisperModel
    from openwakeword.model import Model
    from openwakeword.vad import VAD
    from piper_tts import PiperVoice

Part = Literal["voice", "whisper", "vad", "wake"]

VOICE = "piper/en_GB-vctk-medium.onnx"
WHISPER = "whisper-base.en"
WHISPER_FILES = ("config.json", "model.bin", "tokenizer.json", "vocabulary.txt")
DETECTOR = "wake/silero_vad.onnx"
WAKE_WORD = "wake/hey_jarvis_v0.1.onnx"
WAKE_SOUND = "wake/melspectrogram.onnx"
WAKE_FEATURES = "wake/embedding_model.onnx"
CPU_THREADS = 4

# Loading a model only brings in two more parts of NumPy, so these are here as well.
LIBRARIES = (
    "onnxruntime",
    "piper_tts",
    "faster_whisper",
    "openwakeword.vad",
    "openwakeword.model",
    "numpy.fft",
    "numpy.random",
)


class Models:
    """Each part is None until it is loaded, and stays None if that fails."""

    def __init__(self, folder: Path) -> None:
        self.voice: PiperVoice | None = None
        self.whisper: WhisperModel | None = None
        self.vad: VAD | None = None
        self.wake: Model | None = None
        self.loading = True
        self.failed: list[Part] = []
        self._folder = folder

    @property
    def is_call(self) -> Callable[[np.ndarray], bool] | None:
        """Whether the owner has called Jarvis in this sound. None while Whisper isn't there."""
        if not self.whisper:
            return None
        from jarvis.voice.call import is_call

        return partial(is_call, self.whisper)

    @property
    def begins_with_name(self) -> Callable[[np.ndarray], float] | None:
        """How probable it is that this sound begins with the name. None while Whisper isn't there."""
        if not self.whisper:
            return None
        from jarvis.voice.name import begins_with_name

        return partial(begins_with_name, self.whisper)

    def import_libraries(self) -> None:
        """Brings in all that load() needs, so that it can run while another thread imports something else.

        What isn't there or is damaged fails once more in load(), and there it is reported.
        """
        _prepare_libraries()
        for name in LIBRARIES:
            with contextlib.suppress(Exception):
                importlib.import_module(name)

    def load(self, on_change: Callable[[], None]) -> None:
        """Loads one part after the other, and calls on_change after each and at the end."""
        # With ElevenLabs, the first two are enough to listen.
        loaders: dict[Part, Callable[[], Any]] = {
            "vad": self._load_detector,
            "wake": self._load_wake_word,
            "voice": self._load_voice,
            "whisper": self._load_whisper,
        }
        for part, load in loaders.items():
            started = time.monotonic()
            try:
                setattr(self, part, load())
            except Exception:
                log.error(f"load-{part}")
                self.failed.append(part)
            log.event("voice", loaded=part, worked=part not in self.failed, seconds=time.monotonic() - started)
            on_change()
        self.loading = False
        on_change()

    def _load_voice(self) -> PiperVoice:
        return load_voice(self._file(VOICE))

    def _load_whisper(self) -> WhisperModel:
        # With a file missing, the library would look for the model on the internet.
        for name in WHISPER_FILES:
            self._file(f"{WHISPER}/{name}")
        return load_whisper(self._folder / WHISPER)

    def _load_detector(self) -> VAD:
        _prepare_libraries()
        from openwakeword.vad import VAD

        return VAD(str(self._file(DETECTOR)))

    def _load_wake_word(self) -> Model:
        _prepare_libraries()
        from openwakeword.model import Model

        return Model(
            wakeword_models=[str(self._file(WAKE_WORD))],
            inference_framework="onnx",
            melspec_model_path=str(self._file(WAKE_SOUND)),
            embedding_model_path=str(self._file(WAKE_FEATURES)),
        )

    def _file(self, name: str) -> Path:
        path = self._folder / name
        if not path.is_file():
            raise FileNotFoundError(name)
        return path


def load_whisper(folder: Path) -> WhisperModel:
    _prepare_libraries()
    from faster_whisper import WhisperModel

    return WhisperModel(str(folder), device="cpu", compute_type="int8", cpu_threads=CPU_THREADS)


def load_voice(file: Path) -> PiperVoice:
    """Like Piper's own load(), but without the memory that ONNX Runtime sets aside.

    That grows with the longest sentence so far, and would stay with Jarvis until it closes: 500 MB after 200 letters.
    """
    import onnxruntime
    from piper_tts import PiperConfig, PiperVoice

    config = json.loads(file.with_name(f"{file.name}.json").read_text(encoding="utf-8"))
    options = onnxruntime.SessionOptions()
    options.enable_cpu_mem_arena = False
    options.enable_mem_pattern = False
    session = onnxruntime.InferenceSession(str(file), options, providers=["CPUExecutionProvider"])
    return PiperVoice(session, PiperConfig.from_dict(config))


def _prepare_libraries() -> None:
    """Has to happen before the first import of a library, wherever that is."""
    # Weights that are "packed" for the processor take 1 GB instead of 100 MB, and aren't faster with this model.
    os.environ.setdefault("CT2_PACKED_GEMM", "0")
    # openWakeWord would import the code that trains models, which Jarvis never does. That brings scikit-learn and SciPy
    # along, which cost seconds and 70 MB of memory at every start.
    training = ModuleType("openwakeword.custom_verifier_model")
    training.train_custom_verifier = None
    sys.modules.setdefault(training.__name__, training)
