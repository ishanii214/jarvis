"""Reminders and remembered facts."""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, Literal

from jarvis.brain.tool import tool
from jarvis.errors import ToolFailed
from jarvis.lines import PLAN_IT, REMEMBER_IT
from jarvis.plans import MOST_PLANS
from jarvis.reminders import REPEATS, next_time, spelled_out
from jarvis.safety.approvals import make_card
from jarvis.safety.levels import Level, Ruling
from jarvis.safety.orders import that_count
from jarvis.safety.secrets import looks_secret

if TYPE_CHECKING:
    from jarvis.plans import PlannedJob
    from jarvis.reminders import Reminder
    from jarvis.tools.registry import Services

# What stays in the memory is there in every later conversation. So nothing may get in that only a page has said.
KEEPS = Ruling(Level.ASK, "You haven't said this yourself.", "remember")
LONGEST_REMINDER = 200
MOST_REMINDERS = 100
# A job begins again and again without the owner. So nothing may plan one that only a page has said.
PLANS = Ruling(Level.ASK, "You haven't said this yourself.", "plan")
LONGEST_JOB = 2000
HOW_IT_ENDED = {
    "normal": "done",
    "step_limit": "not finished, because it took too many steps",
    "stopped": "stopped",
    "problem": "not finished, because Claude couldn't be reached or broke off",
    "missed": "not done, because Jarvis was closed or busy for too long",
}
# Within the hour Jarvis is most likely still open.
SOON = timedelta(hours=1)
ONLY_WHILE_OPEN = " It sounds only while Jarvis is open and the PC is awake."
BEGINS_WHILE_OPEN = (
    " It begins only while Jarvis is open and the PC is awake. If it isn't then, Jarvis makes up for it within 12 hours."
)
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
    def plan_job(
        job: str,
        when: str,
        repeat: Literal["none", "daily", "weekdays", "weekly", "monthly", "yearly"] = "none",
        needs_owner: bool = False,
    ) -> str:
        """Plan something that you will do by yourself later, once or again and again, such as the news every morning, a look at a price tomorrow evening or a report every Friday. When its time comes, the app gives you the job as a request, and you do it with your tools. For something that the owner has to do themselves, use set_reminder.

        Args:
            job: What you will have to do, as a complete order in the owner's language. You may know nothing else of this conversation then, so put in everything it needs: names, web addresses, folders, and what they want to hear or get.
            when: The local date and time of the first run, written like 2026-12-24T16:00, or a number of minutes from now, written like +20.
            repeat: How often it comes back.
            needs_owner: True for something to tell or show them, such as the news. Then it waits until they are at the PC. False for work that can be done without them.
        """
        if not s.plans:
            raise ToolFailed("Jarvis can't do jobs by itself here. That works only in its window.")
        if s.runs_a_plan():
            raise ToolFailed("A planned job can't plan another one. Tell the owner what they could plan.")
        now = s.plans.now()
        due = _read_time(when, now)
        words = " ".join(job.split())
        if not words:
            raise ToolFailed("The job is empty.")
        if len(words) > LONGEST_JOB:
            raise ToolFailed(f"The job is too long. Keep it under {LONGEST_JOB} characters.")
        if repeat == "none" and due <= now:
            raise ToolFailed(f"That time has already passed. It is now {spelled_out(now)}.")
        if len(s.plans.active()) >= MOST_PLANS:
            raise ToolFailed(f"There are already {MOST_PLANS} planned jobs. Cancel some first.")
        s.token.check()
        then = f", then {REPEATS[repeat]}" if repeat != "none" else ""
        begins = spelled_out(due if repeat == "none" else next_time(due, repeat, now))
        s.require(
            PLANS,
            lambda level: make_card(
                tool="plan_job",
                level=level,
                title="Plan this job?",
                rows=[("Job", words), ("When", begins + then), ("Why you're asked", PLANS.reason)],
                yes="Yes, plan it",
                spoken=PLAN_IT.en,
                spoken_hindi=PLAN_IT.hi,
            ),
        )
        said = reversed(that_count(s.said()))
        added = s.plans.add(words, due, repeat, tuple(said), s.is_alone(), needs_owner)
        more = BEGINS_WHILE_OPEN + ("" if s.pc.starts_with_windows() else NOT_BY_ITSELF)
        return f"Job {added.id} is planned for {spelled_out(added.due)}{then}: {added.text}{more}"

    @tool
    def list_reminders() -> str:
        """List the reminders and the planned jobs, with their ids, and what became of the last ones."""
        return _list_all(s)

    @tool
    def cancel_reminder(reminder_id: str) -> str:
        """Cancel a reminder or a planned job. For a repeating one, this cancels all of it.

        Args:
            reminder_id: The id from set_reminder, plan_job or list_reminders, such as "r4" or "j2".
        """
        s.token.check()
        wanted = reminder_id.strip()
        cancelled = s.reminders.cancel(wanted) or (s.plans.cancel(wanted) if s.plans else None)
        if not cancelled:
            raise ToolFailed(f"There is no reminder or job {reminder_id}.\n{_list_all(s)}")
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

    return [set_reminder, plan_job, list_reminders, cancel_reminder, remember, forget]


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
    if s.plans and (jobs := [_describe(plan) for plan in s.plans.active()]):
        lines += ["Planned jobs, which you will do by yourself:", *jobs]
    if s.plans and (runs := s.plans.recent()):
        lines += ["What became of the last jobs:"]
        lines += [f"{run.id}: {spelled_out(run.due)}: {HOW_IT_ENDED.get(run.ended, run.ended)}: {run.text}" for run in runs]
    return "\n".join(lines)


def _describe(reminder: Reminder | PlannedJob) -> str:
    repeat = f", {REPEATS[reminder.repeat]}" if reminder.repeat != "none" else ""
    return f"{reminder.id}: {spelled_out(reminder.due)}{repeat}: {reminder.text}"
