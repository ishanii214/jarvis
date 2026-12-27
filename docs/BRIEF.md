# The owner's brief of 25 December 2026

What the owner asked for, word for word, and where each point stands. A point counts as done only when it has been seen working in the real program, not when its code is written.

> Jarvis should understand natural requests, ask when details are missing, remember context across follow-ups, and let the user interrupt or correct it mid-response. It should plan and complete multi-step work using approved tools, then report what actually happened. For example, it should be able to find an approved document, summarize it with citations, and draft an email or set a reminder from the result. Anything that sends, publishes, shares private information, or changes external records must show the proposed action and get explicit approval first. If a tool fails or times out, Jarvis should say what failed and avoid repeating an action whose outcome is unknown.
>
> Build toward independent installation on iPhone, Android, Mac, and Windows. Start on one device and use push-to-talk where hands-free wake isn't supported. Keep the model replaceable without rebuilding the voice interface, tools, memory, or permission rules. Test model upgrades on the same workflows and keep a way to roll back.

## Where each point stands (25 December, 16:40)

| No. | Point | Today | Still to do |
|---|---|---|---|
| 1 | Understands natural requests | Seen working with the owner, in English, Hindi and Hinglish | |
| 2 | Asks when details are missing | Rule in the system prompt | Try it: "Remind me about the meeting" without a time, "Send Priya the offer" without an address |
| 3 | Remembers context across follow-ups | Seen working in one conversation; lasting facts through `remember` | Try it across a restart |
| 4 | Interrupt or correct it in the middle of an answer | Stop button and Esc work. Text typed meanwhile is dealt with after the running request | By voice it isn't reliable on this laptop (rows P6, P7). Click to talk (point 11) is a sure way |
| 5 | Plans and finishes work with several steps, reports what happened | Seen working with two and three steps | The whole workflow of point 6 |
| 6 | Finds a document, summarises it with sources, drafts an email or sets a reminder from it | Finds and reads PDF, Word, Excel, PowerPoint and text, with page and slide marks. Reminders seen working only in tests | **Part 1:** name page, slide, sheet or heading for each point |
| 7 | Anything that sends, publishes, shares private information or changes records elsewhere shows the action and asks first | Jarvis can't send anything itself. Web addresses that carry text ask first, except drafts for Gmail and WhatsApp, which open without a card and wait for the owner's own Send | **Part 1:** a card with the whole draft before it opens, because the text reaches Google or WhatsApp as soon as the page loads |
| 8 | Says what failed; never repeats an action whose outcome is unknown | Failures are named. After a stop by the owner, Jarvis knows what may be unfinished | **Part 1:** the same for scripts and skills that ran out of time, and a rule not to repeat them before looking |
| 9 | The model can be replaced without touching voice, tools, memory or approval rules | Among Claude's models it is one line in `data\settings.json`. Only `jarvis\brain` talks to Claude | FEATURE-6 |
| 10 | Model upgrades are tested on the same workflows, with a way back | Not there | FEATURE-6 |
| 11 | Push-to-talk where hands-free isn't possible | Not there. On Windows, "Hey Jarvis" works hands-free | **Part 2:** click the ring (or press a key) and talk |
| 12 | Installs by itself on Windows | 27 December: one setup file for Windows 11 and 10, without an administrator; it loads the rest, keeps keys and data in an update, and can be removed (`installer`) | Try it on another PC, and on a real Windows 10 |
| 13 | iPhone, Android, Mac, and Linux | 27 December: an app for the browser that can be installed (`app`), and one page that recognises the device (`site`) | Put it online, which the owner decides; then try it on a real iPhone, Android, Mac and Linux PC |

## Rules for the work

- The approval rules, the tools, the memory and the voice stay as they are when the model changes. If a change of model needs a change there, that is a fault in the design.
- Nothing is sent, published or changed outside this PC without a card that shows it in full, also in tests.
- A test of a model costs the owner money. The tool names the price first and waits for a yes.
