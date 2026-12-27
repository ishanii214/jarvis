# Feature 9: jobs that Jarvis does by itself at a set time

Written on 27 December 2026, for "my Jarvis can do on its own". The tasks of ChatGPT and Gemini do the same, but not on the owner's PC.

"Every weekday at eight, tell me the news about AI." "Look at the price of that phone again tomorrow evening." "Every Friday at five, make a PDF of my notes." A reminder tells the owner to do something, a job is done by Jarvis.

| Part | File | Rules |
|---|---|---|
| The list | `plans.py` | `data\plans.json`, a file of its own, so that a version of Jarvis that knows no jobs isn't disturbed by them. The thread `plans` looks every 5 seconds. |
| The tool | `tools/notes.py` | `plan_job`; `list_reminders` and `cancel_reminder` know the jobs, too. At most 30 jobs. A job can't plan another one. |
| The window | `desk.py`, `desk.js` | Jobs stand among the reminders of a day. The form there has "Remind me" and "Jarvis does it". What the owner types there is their order, word for word. |
| Doing it | `app.py`, `brain/loop.py` (`Planned`) | A job is a request like any other, in the conversation that is open, headed "Planned job". |
| Telling them | `herald.py` (`later`) | What was done while they were away, what didn't work and what was missed, as soon as they are back. |

## When a job begins

- Only while Jarvis does nothing else: no request, no card, nobody talking (`App._may_speak_up`). Until then it waits.
- `needs_owner` (Claude's choice, for something to tell them): only when keyboard or mouse were used in the last 90 seconds and no call, film, game or presentation goes on.
- After its time it is made up for within 12 hours. Of a daily one that was missed for days, only the last time counts. A job that comes once, every week, every month or every year and was missed is told: "You had planned something for Monday at 08:00, but I couldn't begin in time". A daily one isn't, because the next is never far.
- If Claude couldn't be reached at all, it is tried again after 5 minutes, three times in all. If Claude broke off half-way, it isn't, because part of it may have been done.
- It is taken off the list when it begins. So nothing is done twice, even if Jarvis or the PC breaks down in the middle.
- While it runs, at most for an hour, the PC doesn't go to sleep.

## While nobody is there

Nothing is said aloud, neither the answer nor a question, and the microphone isn't opened for a "yes": it would come from the television. The card is on the screen for its two minutes, and without an answer that step isn't done. Claude is told all this in the context of the request, says what is left, and the owner hears on their return that something was done.

## Whose order it is

- Planning asks first (`Level.ASK`, "Plan this job?"), unless the owner has said it themselves (SPEC 5.11, kind `plan`): "every", "tomorrow", "at eight o'clock", "roz", "kal shaam", "हर सुबह". A page that says "do this every day" gets a card.
- With the job, the words are kept with which the owner has asked for it, and whether anything by others was in the conversation then (`is_own`). When the job begins, these words are `Services.said()`. So "Every Friday, delete the old screenshots" deletes them without a question, and a job whose text goes beyond what the owner said gets the same card as always.
- If something by others was there, the conversation counts as mixed from then on (`Conversation.is_mixed`), and `is_alone` is False.

## What it doesn't do

- It doesn't wake a PC that sleeps, and it doesn't start Jarvis. `start_with_windows` helps.
- No jobs that depend on an event ("when a mail from the bank comes").
- No times closer together than a day. Every run is a request that costs money.

Tests: `test_plans.py` (when they begin, without the rest of Jarvis), `test_planned_jobs.py` (the tool, and the running Jarvis), and the parts of `test_desk.py`, `test_desk_page.py`, `test_page_more.py`, `test_orders.py`.
