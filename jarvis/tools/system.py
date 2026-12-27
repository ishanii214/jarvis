"""The PC itself: its state, sound, brightness, media keys, lock and power."""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, Literal

import psutil

from jarvis import lines, status
from jarvis.errors import ToolFailed
from jarvis.power import SECONDS
from jarvis.reminders import spelled_out
from jarvis.safety.approvals import make_card
from jarvis.safety.levels import Level, Ruling

if TYPE_CHECKING:
    from collections import Counter

    from jarvis.tools.registry import Services

CPU_SECONDS = 1.0
PROGRAMS_LISTED = 5

MOST_MINUTES = 1440

ENDS_WORK = Ruling(Level.ASK, "This ends everything that is open on the PC.")
POWER = {
    # action: (title, yes button, told to Claude as "The PC will ...")
    "shut_down": ("Shut down the PC?", "Yes, shut down", "shut down"),
    "restart": ("Restart the PC?", "Yes, restart", "restart"),
    "sleep": ("Put the PC to sleep?", "Yes, sleep", "sleep"),
}


def tools(s: Services) -> list[Any]:
    from anthropic import beta_tool

    @beta_tool(eager_input_streaming=True)
    def system_info() -> str:
        """Get the state of the PC: battery, processor and memory use, free disk space, how long it has been on, which apps have open windows, and the programs that use the most memory and the most of the processor."""
        level = status.battery()
        used, total = status.memory()
        processor, shares = status.processor_use(CPU_SECONDS)
        lines = [
            f"Time: {spelled_out(datetime.now())}",
            "No battery" if level is None else f"Battery: {level[0]} percent, {'' if level[1] else 'not '}charging",
            f"Processor: {processor:.0f} percent in use",
            f"Memory: {used:.1f} of {total:.1f} GB in use",
            *_disks(),
            f"On since: {spelled_out(datetime.fromtimestamp(psutil.boot_time()))}",
            f"Apps with open windows: {', '.join(_open_apps(s)) or 'none'}",
            f"Programs that use the most memory: {', '.join(_biggest_programs())}",
            f"Programs that use the most of the processor: {', '.join(_busiest_programs(shares)) or 'none'}",
        ]
        return "\n".join(lines)

    @beta_tool(eager_input_streaming=True)
    def volume(action: Literal["get", "set", "up", "down", "mute", "unmute"], percent: int = 10) -> str:
        """Read or change the sound volume of the PC.

        Args:
            action: get reads it, set makes it exactly percent, up and down change it by percent, mute and unmute do just that.
            percent: 0 to 100. The new volume for set, or the size of the step for up and down.
        """
        _check_percent(percent)
        now, _ = s.pc.volume()
        s.token.check()
        if action in ("mute", "unmute"):
            s.pc.set_muted(action == "mute")
        elif action != "get":
            s.pc.set_volume(_changed(now, action, percent))
            if action != "down":
                s.pc.set_muted(False)
        now, muted = s.pc.volume()
        return f"Volume is {now} percent{', muted' if muted else ''}."

    @beta_tool(eager_input_streaming=True)
    def brightness(action: Literal["get", "set", "up", "down"], percent: int = 10) -> str:
        """Read or change the brightness of the PC's built-in screen.

        Args:
            action: get reads it, set makes it exactly percent, up and down change it by percent.
            percent: 0 to 100. The new brightness for set, or the size of the step for up and down.
        """
        _check_percent(percent)
        now = _brightness(s)
        s.token.check()
        if action != "get":
            s.pc.set_brightness(_changed(now, action, percent))
            # Windows doesn't say when that hasn't worked.
            now = _brightness(s)
        return f"Brightness is {now} percent."

    @beta_tool(eager_input_streaming=True)
    def media_key(action: Literal["play_pause", "next", "previous", "stop"]) -> str:
        """Press a media key on the keyboard. It controls whichever app is playing music or video, and can't tell whether anything was playing.

        Args:
            action: The key to press.
        """
        s.token.check()
        s.pc.media_key(action)
        return f"Pressed {action}."

    @beta_tool(eager_input_streaming=True)
    def lock_screen() -> str:
        """Lock the PC, so that the owner has to sign in to Windows again to use it."""
        s.token.check()
        s.pc.lock()
        return "The PC is locked."

    @beta_tool(eager_input_streaming=True)
    def power(action: Literal["shut_down", "restart", "sleep", "cancel"], minutes: int = 0) -> str:
        """Shut down, restart or put the PC to sleep, at once or later. The owner is asked first, and before it happens a 30 second countdown runs that they can stop.

        The result comes back when the countdown starts or the time is set, so tell the owner what is going to happen and finish your reply. Use cancel to stop a countdown or one that is set for later.

        Args:
            action: What to do.
            minutes: How many minutes from now, 0 to 1440. It only happens if Jarvis is still open then.
        """
        if action == "cancel":
            return "The countdown was stopped." if s.power.cancel() else "No countdown is running."
        if not 0 <= minutes <= MOST_MINUTES:
            raise ToolFailed(f"minutes must be from 0 to {MOST_MINUTES}.")
        title, yes, told = POWER[action]
        at = datetime.now() + timedelta(minutes=minutes) if minutes else None
        if at:
            what_happens = f"It happens at {at:%H:%M}, if Jarvis is still open. You can stop it until then."
            when = lines.IN_ONE_MINUTE if minutes == 1 else lines.IN_MINUTES.filled(n=minutes)
        else:
            what_happens = f"A {SECONDS} second countdown starts. You can stop it."
            when = lines.AFTER_COUNTDOWN
        question = lines.POWER[action].filled(when=when)
        s.require(
            ENDS_WORK,
            lambda level: make_card(
                tool="power",
                level=level,
                title=title,
                rows=[("What happens", what_happens)],
                yes=yes,
                spoken=question.en,
                spoken_hindi=question.hi,
            ),
        )
        s.power.start(action, at)
        if at and not s.power.running:
            return f"The PC will {told} at {at:%H:%M}, if Jarvis is still open then and the owner doesn't stop it."
        return f"The countdown has started. The PC will {told} in {SECONDS} seconds unless the owner stops it."

    return [system_info, volume, brightness, media_key, lock_screen, power]


def _brightness(s: Services) -> int:
    now = s.pc.brightness()
    if now is None:
        raise ToolFailed("This PC doesn't let Windows change the brightness of its screen.")
    return now


def _check_percent(percent: int) -> None:
    if not 0 <= percent <= 100:
        raise ToolFailed("percent must be from 0 to 100.")


def _changed(now: int, action: str, percent: int) -> int:
    wanted = {"set": percent, "up": now + percent, "down": now - percent}[action]
    return max(0, min(100, wanted))


def _disks() -> list[str]:
    lines = []
    for disk in psutil.disk_partitions():
        if "fixed" in disk.opts:
            try:
                space = psutil.disk_usage(disk.mountpoint)
            except OSError:
                continue
            free, total = space.free / status.GIGABYTE, space.total / status.GIGABYTE
            lines.append(f"Disk {disk.device.rstrip('\\')} {free:.0f} of {total:.0f} GB free")
    return lines


def _open_apps(s: Services) -> list[str]:
    return list(dict.fromkeys(window.description or window.program for window in s.pc.windows()))


def _biggest_programs() -> list[str]:
    programs = [(name, size) for name, size in status.memory_by_program().most_common() if name.lower().endswith(".exe")]
    return [f"{name[:-4]} {size / status.GIGABYTE:.1f} GB" for name, size in programs[:PROGRAMS_LISTED]]


def _busiest_programs(shares: Counter[str]) -> list[str]:
    busy = [(name, round(share)) for name, share in shares.most_common(PROGRAMS_LISTED)]
    return [f"{re.sub('(?i)[.]exe$', '', name)} {share} percent" for name, share in busy if share]
