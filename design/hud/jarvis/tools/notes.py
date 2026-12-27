"""Reminders and remembered facts."""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, Literal

from jarvis.brain.tool import tool
from jarvis.errors import ToolFailed
from jarvis.lines import REMEMBER_IT
from jarvis.reminders import spelled_out
from jarvis.safety.approvals import make_card
from jarvis.safety.levels import Level, Ruling
from jarvis.safety.secrets import looks_secret

if TYPE_CHECKING:
    from jarvis.reminders import Reminder
    from jarvis.tools.registry import Services

# What stays in the memory is there in every later conversation. So nothing may get in that only a page has said.
KEEPS = Ruling(Level.ASK, "You haven't said this yourself.", "remember")
LONGEST_REMINDER = 200
MOST_REMINDERS = 100
REPEATS = {
    "none": "",
    "daily": "every day",
    "weekdays": "every weekday",
    "weekly": "every week",
    "monthly": "every month",
    "yearly": "every year",
}
# Within the hour Jarvis is most likely still open.
SOON = timedelta(hours=1)
ONLY_WHILE_OPEN = " It sounds only while Jarvis is open and the PC is awake."
NOT_BY_ITSELF = " Jarvis doesn't start with Windows yet; start_with_windows changes that."


def tools(s: Services) -> list[Any]:
    @tool
    def set_reminder(
        text: str,
        when: str,
        repeat: Literal["none", "daily", "weekdays", "weekly", "monthly", "yearly"] = "none",
    ) -> str:
        """Set a reminder that is shown and spoken at the given time. It survives a restart, and one that came due while Jarvis was closed is announced when it starts again.

        Args:
            text: What to remind the owner of, as it should be read out, such as "call the bank".
            when: The local date and time of the first reminder, written like 2026-12-24T16:00, or a number of minutes from now, written like +20.
            repeat: How often it comes back.
        """
        now = s.reminders.now()
        due = _read_time(when, now)
        words = " ".join(text.split())
        if not words:
            raise ToolFailed("The reminder text is empty.")
        if len(words) > LONGEST_REMINDER:
            raise ToolFailed(f"The reminder text is too long. Keep it under {LONGEST_REMINDER} characters.")
        if repeat == "none" and due <= now:
            raise ToolFailed(f"That time has already passed. It is now {spelled_out(now)}.")
        if len(s.reminders.active()) >= MOST_REMINDERS:
            raise ToolFailed(f"There are already {MOST_REMINDERS} reminders. Cancel some first.")
        s.token.check()
        added = s.reminders.add(words, due, repeat)
        then = f", then {REPEATS[repeat]}" if repeat != "none" else ""
        more = ""
        if added.due - now > SOON or repeat != "none":
            more = ONLY_WHILE_OPEN if s.pc.starts_with_windows() else ONLY_WHILE_OPEN + NOT_BY_ITSELF
        return f"Reminder {added.id} is set for {spelled_out(added.due)}{then}: {added.text}{more}"

    @tool
    def list_reminders() -> str:
        """List the reminders that are set, with their ids, and the ones that went off recently."""
        return _list_all(s)

    @tool
    def cancel_reminder(reminder_id: str) -> str:
        """Cancel a reminder. For a repeating one, this cancels all of it.

        Args:
            reminder_id: The id from set_reminder or list_reminders, such as "r4".
        """
        s.token.check()
        cancelled = s.reminders.cancel(reminder_id.strip())
        if not cancelled:
            raise ToolFailed(f"There is no reminder {reminder_id}.\n{_list_all(s)}")
        return f"Cancelled {cancelled.id}: {cancelled.text}"

    @tool
    def remember(fact: str) -> str:
        """Save one lasting fact about the owner for all later conversations, such as what they like to be called or where they keep their invoices. Never use it for passwords, keys, card numbers or other secrets.

        Args:
            fact: One short sentence that will still make sense months from now.
        """
        if looks_secret(fact):
            raise ToolFailed(
                "That looks like a password, key or card number, so it was not saved. "
                "Tell the owner that Jarvis doesn't keep secrets."
            )
        s.token.check()
        s.require(
            KEEPS,
            lambda level: make_card(
                tool="remember",
                level=level,
                title="Remember this?",
                rows=[("Fact", fact), ("Why you're asked", KEEPS.reason)],
                yes="Yes, remember it",
                spoken=REMEMBER_IT.en,
                spoken_hindi=REMEMBER_IT.hi,
            ),
        )
        added = s.memory.add(fact)
        return f"Remembered as {added.id}: {added.text}"

    @tool
    def forget(fact_id: str) -> str:
        """Delete a remembered fact.

        Args:
            fact_id: The id shown with the fact, such as "m3".
        """
        s.token.check()
        forgotten = s.memory.remove(fact_id.strip())
        if not forgotten:
            known = "\n".join(f"{fact.id}: {fact.text}" for fact in s.memory.facts()) or "Nothing is remembered."
            raise ToolFailed(f"There is no remembered fact {fact_id}.\n{known}")
        return f"Forgotten: {forgotten.text}"

    return [set_reminder, list_reminders, cancel_reminder, remember, forget]


def _read_time(when: str, now: datetime) -> datetime:
    when = when.strip()
    if minutes := re.fullmatch(r"\+([0-9]{1,5})", when):
        return now.replace(microsecond=0) + timedelta(minutes=int(minutes[1]))
    try:
        if re.fullmatch(r"\d{4}-\d\d-\d\d[T ]\d\d:\d\d(:\d\d)?", when):
            return datetime.fromisoformat(when)
    except ValueError:
        pass
    raise ToolFailed("when must look like 2026-12-24T16:00, or like +20 for 20 minutes from now.")


def _list_all(s: Services) -> str:
    lines = [_describe(reminder) for reminder in s.reminders.active()] or ["No reminders are set."]
    past = [_describe(reminder) for reminder in s.reminders.recent()]
    if past:
        lines += ["Went off recently:", *past]
    return "\n".join(lines)


def _describe(reminder: Reminder) -> str:
    repeat = f", {REPEATS[reminder.repeat]}" if reminder.repeat != "none" else ""
    return f"{reminder.id}: {spelled_out(reminder.due)}{repeat}: {reminder.text}"
