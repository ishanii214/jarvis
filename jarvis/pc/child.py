"""Child processes that can always be ended, together with everything they started."""

from __future__ import annotations

import codecs
import ctypes
import io
import os
import queue
import secrets
import shutil
import subprocess
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from ctypes import wintypes
from pathlib import Path
from typing import IO, TYPE_CHECKING

from jarvis.pc.base import ChildResult, PcProblem

if TYPE_CHECKING:
    from jarvis.cancel import CancelToken
    from jarvis.paths import Paths

FIRST_KEPT = 4_000
LAST_KEPT = 12_000
READ_SIZE = 65_536
# A program that the child left running may hold on to its output for ever.
OUTPUT_SECONDS = 1.0
MOST_MEMORY = 2 * 1024**3

# Nothing else is handed on, so a key in Jarvis's own environment can't reach a child.
INHERITED = (
    "SystemRoot",
    "windir",
    "SystemDrive",
    "ComSpec",
    "PATHEXT",
    "PATH",
    "TEMP",
    "TMP",
    "USERPROFILE",
    "HOMEDRIVE",
    "HOMEPATH",
    "APPDATA",
    "LOCALAPPDATA",
    "ProgramData",
    "ProgramFiles",
    "ProgramFiles(x86)",
    "CommonProgramFiles",
    "PUBLIC",
    "USERNAME",
    "COMPUTERNAME",
    "NUMBER_OF_PROCESSORS",
    "PROCESSOR_ARCHITECTURE",
    "OS",
)

CREATE_SUSPENDED = 0x4
EXTENDED_LIMITS = 9
JOB_MEMORY = 0x200
KILL_ON_JOB_CLOSE = 0x2000


def child_environment(paths: Paths, dry_run: bool) -> dict[str, str]:
    environment = {name: os.environ[name] for name in INHERITED if name in os.environ}
    environment["PYTHONUTF8"] = "1"
    # Otherwise NumPy's library reserves 235 MB for its threads, and a nearly full PC hasn't got that to give.
    environment["OPENBLAS_NUM_THREADS"] = "1"
    if dry_run:
        home = paths.home
        environment |= {
            "USERPROFILE": str(home),
            "HOMEDRIVE": home.drive,
            "HOMEPATH": str(home).removeprefix(home.drive),
            "APPDATA": str(home / "AppData" / "Roaming"),
            "LOCALAPPDATA": str(home / "AppData" / "Local"),
        }
    return environment


@contextmanager
def work_folder(paths: Paths) -> Iterator[Path]:
    """A new folder for one run. What can't be removed afterwards goes at the next start."""
    folder = paths.work / secrets.token_hex(8)
    folder.mkdir(parents=True)
    try:
        yield folder
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def run_child(
    args: list[str],
    folder: Path,
    environment: dict[str, str],
    seconds: float,
    token: CancelToken,
    leaves_nothing: bool = False,
    memory: int = MOST_MEMORY,
    hear: Callable[[str], None] | None = None,
    gives_way: bool = False,
) -> ChildResult:
    """Runs a program without a window and without input, and returns what it wrote.

    Raises Cancelled when the token is cancelled, after ending the process and all its children. What a program has
    started and leaves running when it ends by itself, such as an app it opened for the owner, goes on, unless
    leaves_nothing says that it has to end too.

    memory is what the program and all that it has started get together. Without it, a script with a list that never
    ends would take the whole PC down. With it, the script gets an error.

    hear is told what the program writes, as soon as it does. gives_way: everything else on the PC goes first.
    """
    token.check()
    started = time.monotonic()
    job = Job(memory)
    try:
        process = _start(args, folder, environment, job, gives_way=gives_way)
        readers = [_Reader(process.stdout, hear), _Reader(process.stderr)]
        unregister = token.on_cancel(job.terminate)
        try:
            process.wait(timeout=seconds)
            timed_out = False
        except subprocess.TimeoutExpired:
            timed_out = True
            job.terminate()
            process.wait()
        finally:
            unregister()
        ended = time.monotonic()
        if leaves_nothing:
            job.terminate()
        out, err = (reader.text(ended + OUTPUT_SECONDS) for reader in readers)
        token.check()
        if not leaves_nothing:
            job.let_go()
    finally:
        job.close()
    return ChildResult(None if timed_out else process.returncode, out, err, timed_out, ended - started)


class Companion:
    """A child that stays. It gets lines and answers with lines until it is ended, and then all it has started ends."""

    def __init__(self, args: list[str], folder: Path, environment: dict[str, str]) -> None:
        self._job = Job(MOST_MEMORY)
        try:
            self._process = _start(args, folder, environment, self._job, stdin=subprocess.PIPE)
        except BaseException:
            self._job.close()
            raise
        self._errors = _Reader(self._process.stderr)
        self._lines: queue.SimpleQueue[str | None] = queue.SimpleQueue()
        threading.Thread(target=self._read, name="helper-out", daemon=True).start()

    def say(self, line: str) -> None:
        """Raises EOFError when it has ended."""
        try:
            self._process.stdin.write(f"{line}\n".encode())
            self._process.stdin.flush()
        except (OSError, ValueError) as error:
            raise EOFError from error

    def hear(self, seconds: float) -> str | None:
        """The next line, or None if none comes in this time. Raises EOFError when it has ended."""
        try:
            line = self._lines.get(timeout=seconds)
        except queue.Empty:
            return None
        if line is None:
            # For whoever asks again.
            self._lines.put(None)
            raise EOFError
        return line

    def last_words(self) -> str:
        """What it has written about errors."""
        return self._errors.text(time.monotonic() + OUTPUT_SECONDS)

    def end(self) -> None:
        """At once, whatever it is doing. Can be called from any thread, and more than once."""
        self._job.terminate()
        self._job.close()
        with suppress(subprocess.TimeoutExpired):
            self._process.wait(OUTPUT_SECONDS)
        with suppress(OSError):
            self._process.stdin.close()

    def _read(self) -> None:
        with self._process.stdout as lines:
            for line in lines:
                self._lines.put(line.decode("utf-8", "replace"))
        self._lines.put(None)


def _start(
    args: list[str],
    folder: Path,
    environment: dict[str, str],
    job: Job,
    stdin: int = subprocess.DEVNULL,
    gives_way: bool = False,
) -> subprocess.Popen[bytes]:
    priority = subprocess.BELOW_NORMAL_PRIORITY_CLASS if gives_way else 0
    try:
        process = subprocess.Popen(
            args,
            cwd=folder,
            env=environment,
            stdin=stdin,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=subprocess.CREATE_NO_WINDOW | CREATE_SUSPENDED | priority,
        )
    except OSError as error:
        raise PcProblem(f"Windows couldn't start {Path(args[0]).name}.") from error
    # Suspended until it is in the job, so that it can't start a child outside of it.
    handle = int(process._handle)  # type: ignore[attr-defined]
    if not job.add(handle):
        process.kill()
        raise PcProblem(f"Windows couldn't start {Path(args[0]).name} in a way that lets Jarvis stop it.")
    ctypes.WinDLL("ntdll").NtResumeProcess(wintypes.HANDLE(handle))
    return process


class _Reader:
    """Reads one stream to its end in a thread. Of a long output it keeps the beginning and the end."""

    def __init__(self, stream: IO[bytes], hear: Callable[[str], None] | None = None) -> None:
        self._stream = stream
        self._hear = hear
        self._lock = threading.Lock()
        self._first = self._last = ""
        self._length = 0
        self._thread = threading.Thread(target=self._read, name="child-output", daemon=True)
        self._thread.start()

    def text(self, until: float) -> str:
        """What has been read, if possible all of it. until: how long to wait for the end, as time.monotonic()."""
        self._thread.join(max(0.0, until - time.monotonic()))
        with self._lock:
            left_out = self._length - len(self._first) - len(self._last)
            if left_out:
                return f"{self._first}\n[... {left_out} characters left out ...]\n{self._last}"
            return self._first + self._last

    def _read(self) -> None:
        decoder = io.IncrementalNewlineDecoder(codecs.getincrementaldecoder("utf-8")("replace"), translate=True)
        with self._stream:
            while data := self._stream.read1(READ_SIZE):  # type: ignore[attr-defined]
                text = decoder.decode(data)
                self._keep(text)
                if self._hear:
                    self._hear(text)
        self._keep(decoder.decode(b"", final=True))

    def _keep(self, text: str) -> None:
        with self._lock:
            self._length += len(text)
            room = FIRST_KEPT - len(self._first)
            self._first += text[:room]
            self._last = (self._last + text[room:])[-LAST_KEPT:]


class _BasicLimits(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_int64),
        ("PerJobUserTimeLimit", ctypes.c_int64),
        ("LimitFlags", wintypes.DWORD),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", wintypes.DWORD),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", wintypes.DWORD),
        ("SchedulingClass", wintypes.DWORD),
    ]


class _ExtendedLimits(ctypes.Structure):
    _fields_ = [
        ("Basic", _BasicLimits),
        ("Io", ctypes.c_uint64 * 6),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


def _kernel() -> ctypes.WinDLL:
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.argtypes = [wintypes.LPVOID, wintypes.LPCWSTR]
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD]
    kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    kernel.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    return kernel


class Job:
    """A Windows job object. Everything in it ends together, also when Jarvis itself ends."""

    def __init__(self, memory: int) -> None:
        self._memory = memory
        self._kernel = _kernel()
        self._lock = threading.Lock()
        self._handle: int | None = self._kernel.CreateJobObjectW(None, None)
        self._set_flags(KILL_ON_JOB_CLOSE | JOB_MEMORY)

    def add(self, process: int) -> bool:
        return bool(self._kernel.AssignProcessToJobObject(self._handle, process))

    def terminate(self) -> None:
        with self._lock:
            if self._handle:
                self._kernel.TerminateJobObject(self._handle, 1)

    def let_go(self) -> None:
        """From now on, closing the job ends nothing, and what is left in it gets as much memory as it wants."""
        self._set_flags(0)

    def close(self) -> None:
        with self._lock:
            handle, self._handle = self._handle, None
        if handle:
            self._kernel.CloseHandle(handle)

    def _set_flags(self, flags: int) -> None:
        limits = _ExtendedLimits()
        limits.Basic.LimitFlags = flags
        limits.JobMemoryLimit = self._memory
        self._kernel.SetInformationJobObject(
            self._handle, EXTENDED_LIMITS, ctypes.byref(limits), ctypes.sizeof(limits)
        )
