"""Takes Jarvis's own voice out of what the microphone hears, so that "Hey Jarvis" is understood while it speaks.

The loudspeaker reports what it plays and when it will be heard. From that and from the microphone, a filter learns the
way through the room and subtracts what arrives. It subtracts and does nothing else: cancellers that also suppress what
is left take away so much of the owner's voice that the wake word is no longer found.
"""

from __future__ import annotations

import math
import threading
from collections import deque

import numpy as np

HEARD_RATE = 16_000
SPOKEN_RATE = 22_050
FRAME = 1280
FRAME_SECONDS = FRAME / HEARD_RATE
# Exactly as long as a frame of the microphone.
SPOKEN_FRAME = FRAME * SPOKEN_RATE // HEARD_RATE

# The filter looks at blocks of 16 ms and at the last 20 of them, which is 0.32 s of room.
BLOCK = 256
BLOCKS = 20
LONGEST_ECHO = BLOCKS * BLOCK / HEARD_RATE
# How much of what it has learned is kept from one block to the next. The rest is room for changes.
KEPT = 0.9995
UNSURE = 0.1
LEAST_CHANGE = 1e-2
# The room has changed, by another volume for example, when what is left still resembles what was taken out.
COMPARED_BLOCKS = 40
RESEMBLANCE = 0.3

# The filter gets what is played so much before it should be heard, because a little of the way may lie in front.
LEAD = 0.04
REMEMBERED = 4 * SPOKEN_RATE

# A stream goes by the count of its samples, because the times come too late now and then, when the PC is busy. They
# never come too early. So the least delay of the last times counts, and when that is off by so much, some sound was
# lost.
COMPARED_TIMES = 32
MOST_DRIFT = 0.02
ANOTHER_TIME = 0.5

# Every time a stream is opened, sound and microphone are apart by another few milliseconds. So after 1 s with sound the
# voice is looked for in what was heard: near its place with the help of the room that the filter knows, otherwise from
# half a second too early to a whole second too late.
SEARCHED_FRAMES = 12
NEAR = 0.1
EARLIEST = 0.5
LATEST = 1.0
# So many times as strong as the average of all places is the right one at least. Of 250 seconds with an echo and nobody
# else talking, 94% were found and none at a wrong place; with headphones and the owner talking, 3% at some place.
SURE_NEAR = 8.0
SURE = 12.0
SPEECH_BAND = (200, 5000)
ALIKE = 0.8


def _make_resampler(reach: int = 16) -> tuple[np.ndarray, np.ndarray]:
    """For every sample of a frame at 16,000 Hz: which samples at 22,050 Hz it is made of, and how much of each."""
    places = np.arange(FRAME) * (SPOKEN_RATE / HEARD_RATE)
    first = np.floor(places).astype(int)
    index = first[:, None] + np.arange(1, 2 * reach + 1)
    away = places[:, None] - (index - reach)
    width = 0.9 * HEARD_RATE / SPOKEN_RATE
    share = width * np.sinc(width * away) * (0.5 + 0.5 * np.cos(np.pi * np.clip(away / reach, -1, 1)))
    return index, share / share.sum(axis=1, keepdims=True)


class EchoFilter:
    """Learns how what is played arrives in the microphone, and subtracts it.

    It is a Kalman filter for each of 257 frequencies and each of the last blocks. While somebody else speaks, the
    error is large compared with what the filter expects, so it hardly learns and nothing of that voice is taken away.
    """

    def __init__(self) -> None:
        shape = (BLOCKS, BLOCK + 1)
        self._spectra = np.zeros(shape, complex)
        self._room = np.zeros(shape, complex)
        self._doubt = np.full(shape, UNSURE)
        self._window = np.hanning(BLOCK)
        self.start_again()

    def start_again(self) -> None:
        """The next block doesn't follow the last one. What it knows of the room stays."""
        self._played = np.zeros(2 * BLOCK)
        self._spectra[:] = 0
        self._forget_likeness()

    def subtract(self, played: np.ndarray, heard: np.ndarray) -> np.ndarray:
        """One block of each, from -1 to 1. Returns what was heard without what was played."""
        self._played = np.concatenate([self._played[BLOCK:], played])
        self._spectra = np.roll(self._spectra, 1, axis=0)
        self._spectra[0] = np.fft.rfft(self._played)
        taken = np.fft.irfft((self._room * self._spectra).sum(axis=0))[BLOCK:]
        left = heard - taken
        self._learn(left)
        self._follow_volume(taken, left)
        return left

    def expect(self, played: np.ndarray) -> np.ndarray:
        """What the microphone would hear of a longer piece."""
        answer = np.fft.irfft(self._room, axis=1)[:, :BLOCK].reshape(-1)
        size = 2 ** math.ceil(math.log2(len(played) + len(answer)))
        return np.fft.irfft(np.fft.rfft(played, size) * np.fft.rfft(answer, size), size)[: len(played)]

    def _learn(self, left: np.ndarray) -> None:
        error = np.fft.rfft(np.concatenate([np.zeros(BLOCK), left * self._window]))
        power = np.abs(self._spectra) ** 2
        expected = (power * self._doubt).sum(axis=0) + 2 * np.abs(error) ** 2 + 1e-10
        step = self._doubt / expected
        room = KEPT * (self._room + step * self._spectra.conj() * error)
        # What was played can only be heard afterwards.
        answer = np.fft.irfft(room, axis=1)
        answer[:, BLOCK:] = 0
        self._room = np.fft.rfft(answer, axis=1)
        change = (1 - KEPT**2) * (np.abs(self._room) ** 2 + LEAST_CHANGE)
        self._doubt = KEPT**2 * (1 - 0.5 * step * power) * self._doubt + change

    def _follow_volume(self, taken: np.ndarray, left: np.ndarray) -> None:
        """Learning alone would take ten seconds after a change of the volume, because a large error slows it down."""
        share = 1 / COMPARED_BLOCKS
        self._both += share * (float(taken @ left) - self._both)
        self._taken += share * (float(taken @ taken) - self._taken)
        self._left += share * (float(left @ left) - self._left)
        self._compared += 1
        if self._compared < COMPARED_BLOCKS or self._both**2 <= RESEMBLANCE * self._taken * self._left:
            return
        self._room *= min(max(1 + self._both / self._taken, 0.1), 4)
        self._doubt[:] = UNSURE
        self._forget_likeness()

    def _forget_likeness(self) -> None:
        self._both = self._taken = self._left = 0.0
        self._compared = 0


class _Stream:
    """Gives every sample of a stream its number at 22,050 Hz. The number 0 is the start of the clock."""

    def __init__(self) -> None:
        self.next = 0
        self.has_jumped = False
        self._delays: deque[int] = deque([0], COMPARED_TIMES)

    def take(self, when: float, length: int) -> int:
        """The number of the first of so many samples."""
        delay = round(when * SPOKEN_RATE) - self.next
        if abs(delay) > ANOTHER_TIME * SPOKEN_RATE:
            self._delays.clear()
        self._delays.append(delay)
        least = min(self._delays) / SPOKEN_RATE
        has_lost = least > MOST_DRIFT and len(self._delays) == COMPARED_TIMES
        self.has_jumped = has_lost or least < -MOST_DRIFT or least > ANOTHER_TIME
        if self.has_jumped:
            self.catch_up()
        start = self.next
        self.next += length
        return start

    def catch_up(self) -> None:
        """Makes the numbers fit the times again."""
        self.next += min(self._delays, default=0)
        self._delays.clear()


class OwnVoice:
    """What Jarvis has played, and the microphone's frames without it.

    played() and start_again() may be called on any thread. Everything else belongs to the reader of the microphone. All
    times are in seconds of the same clock.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._sound = np.zeros(REMEMBERED, np.float32)
        self._out, self._in = _Stream(), _Stream()
        # The numbers of the sample after the last one played, and after the last one that wasn't silence.
        self._end = 0
        self._last_sound = -REMEMBERED
        self._index, self._share = _make_resampler()
        self._filter = EchoFilter()
        self._after_filtered = 0
        self._offset = LEAD
        self._heard: deque[np.ndarray] = deque(maxlen=SEARCHED_FRAMES)
        # How often one of the streams has begun anew, and how often the reader has seen that.
        self._beginnings = 1
        self._seen = 0
        self._is_placed = False
        self._until_search = self._next_search = SEARCHED_FRAMES
        # For the log: the energy of the last frames before and after, and the smallest share that was left of it.
        self._energies: deque[tuple[float, float]] = deque(maxlen=SEARCHED_FRAMES)
        self._least_left = 1.0

    def start_again(self) -> None:
        """One of the streams was opened, or has lost some sound, so they may be apart in another way than before."""
        self._beginnings += 1

    def played(self, samples: np.ndarray, when: float) -> None:
        """samples: int16 at 22,050 Hz. when: the time at which the first of them is heard."""
        with self._lock:
            start = self._out.take(when, len(samples))
            if self._out.has_jumped:
                self._beginnings += 1
                self._sound[:] = 0
                self._last_sound = start - REMEMBERED
            self._sound[np.arange(start, start + len(samples)) % REMEMBERED] = samples / 32768
            self._end = start + len(samples)
            if samples.any():
                self._last_sound = self._end

    def take_out(self, frame: np.ndarray, when: float) -> np.ndarray:
        """frame: 1280 samples, int16 at 16,000 Hz. when: the time at which the first of them was spoken."""
        start = self._in.take(when + self._offset, SPOKEN_FRAME)
        beginnings = self._beginnings
        if beginnings != self._seen or self._in.has_jumped:
            self._seen = beginnings
            self._is_placed = False
            self._in.catch_up()
            start = self._in.next - SPOKEN_FRAME
            self._collect_anew()
        # What was played may be heard for so much longer, and as long as its place isn't known, also so much later.
        if start - self._last_sound > (LONGEST_ECHO if self._is_placed else LATEST) * SPOKEN_RATE:
            self._collect_anew()
            return frame
        heard = frame / 32768
        if not self._is_placed:
            self._heard.append(heard)
            self._until_search -= 1
            if self._until_search or not self._finds_place(start):
                return frame
            start = self._in.next - SPOKEN_FRAME
        left = self._subtract(start, heard)
        before, after = float(heard @ heard), float(left @ left)
        if after >= before:
            # The filter is wrong at the moment, such as after a change of the volume.
            return frame
        self._energies.append((before, after))
        if len(self._energies) == SEARCHED_FRAMES:
            before, after = (sum(energies) for energies in zip(*self._energies, strict=True))
            self._least_left = min(self._least_left, after / before)
        return (left * 32768).clip(-32768, 32767).astype(np.int16)

    def summary(self) -> tuple[int, int, bool]:
        """The most that was taken away during 1 s since the last call, in dB; where the streams are apart, in ms; and
        whether that place was found."""
        left, self._least_left = self._least_left, 1.0
        self._energies.clear()
        return round(10 * math.log10(left + 1e-9)), round(self._offset * 1000), self._is_placed

    def _collect_anew(self) -> None:
        self._heard.clear()
        self._until_search = self._next_search = SEARCHED_FRAMES

    def _subtract(self, start: int, heard: np.ndarray) -> np.ndarray:
        if start != self._after_filtered:
            self._filter.start_again()
        self._after_filtered = start + SPOKEN_FRAME
        played = self._resampled(start)
        blocks = [slice(at, at + BLOCK) for at in range(0, FRAME, BLOCK)]
        return np.concatenate([self._filter.subtract(played[block], heard[block]) for block in blocks])

    def _finds_place(self, start: int) -> bool:
        """Looks for the voice in what was heard, and moves the streams to their right places. start: the number of the
        present frame. False: nothing stands out, as with headphones, so there is nothing to take away for now."""
        self._until_search = self._next_search = 2 * self._next_search
        late = self._distance_by_room(start)
        if late is None:
            late = self._distance(start)
        if late is None:
            return False
        moved = round(late * SPOKEN_RATE)
        self._offset -= moved / SPOKEN_RATE
        self._in.next -= moved
        self._is_placed = True
        # So that the filter is ready for the present frame
        for number, heard in enumerate(list(self._heard)[:-1], 1 - len(self._heard)):
            self._subtract(start - moved + number * SPOKEN_FRAME, heard)
        return True

    def _distance_by_room(self, start: int) -> float | None:
        """How much later than expected the voice arrives, by what the filter would subtract. None: not sure."""
        played = self._played_from(start, 1 - len(self._heard), 1)
        return _peak(self._filter.expect(played), np.concatenate(self._heard), -NEAR, NEAR, SURE_NEAR)

    def _distance(self, start: int) -> float | None:
        """The same without knowing the room, by the straight way from the loudspeaker to the microphone."""
        more = math.ceil((LATEST + LEAD) / FRAME_SECONDS)
        played = self._played_from(start, 1 - len(self._heard) - more, 1 + math.ceil(EARLIEST / FRAME_SECONDS))
        # In its right place the voice arrives LEAD after what the filter gets, and played begins that much earlier.
        right = LEAD - more * FRAME_SECONDS
        found = _peak(played, np.concatenate(self._heard), right - EARLIEST, right + LATEST, SURE, by_straight_way=True)
        return None if found is None else found - right

    def _played_from(self, start: int, first: int, end: int) -> np.ndarray:
        """Some frames in one piece. The present frame is number 0."""
        return np.concatenate([self._resampled(start + number * SPOKEN_FRAME) for number in range(first, end)])

    def _resampled(self, start: int) -> np.ndarray:
        reach = self._index.shape[1] // 2
        numbers = np.arange(start - reach, start + SPOKEN_FRAME + reach + 1)
        with self._lock:
            is_known = (numbers < self._end) & (numbers >= self._end - REMEMBERED)
            sound = np.where(is_known, self._sound[numbers % REMEMBERED], 0)
        return (sound[self._index] * self._share).sum(axis=1)


def _peak(
    played: np.ndarray, heard: np.ndarray, first: float, last: float, sure: float, *, by_straight_way: bool = False
) -> float | None:
    """By how many seconds played has to be moved to look most like heard, from first to last. None: nothing stands out.

    by_straight_way: finds the way without a detour in a room with an echo, because all frequencies count almost alike.
    Those without speech don't count, or two clicks would look like each other.
    """
    size = 2 ** math.ceil(math.log2(len(played) + len(heard)))
    both = np.fft.rfft(played, size).conj() * np.fft.rfft(heard, size)
    if by_straight_way:
        both /= (np.abs(both) + 1e-9) ** ALIKE
        low, high = (round(frequency * size / HEARD_RATE) for frequency in SPEECH_BAND)
        both[:low] = both[high:] = 0
    likeness = np.abs(np.fft.irfft(both, size))
    lags = np.arange(round(first * HEARD_RATE), round(last * HEARD_RATE) + 1)
    found = likeness[lags]
    best = int(np.argmax(found))
    if not found[best] > sure * np.sqrt(np.mean(found**2)):
        return None
    left, top, right = (float(likeness[(lags[best] + step) % size]) for step in (-1, 0, 1))
    between = 0.5 * (left - right) / (left - 2 * top + right) if left + right < 2 * top else 0.0
    return (int(lags[best]) + between) / HEARD_RATE
