# Feature: websites

This file adds to `docs\SPEC.md`; where they differ, this one wins. Everything is written as there.

*Part*: a piece of a site that one writer finishes: the header, a section, a dialog. *Data job*: a part of the example data. *Draft*: a site in memory: its plan, its look and the code of its parts. *Stage*: what the preview of one site shows.

## 1. What the owner gets
"Make me a website like Zomato" opens a window at once. It shows the plan while it is written, then the page growing part by part, and Jarvis goes on talking meanwhile. After two to five minutes it says that the site is ready and what one can do on it. "Make the header red", "add a page about us" and "Hindi mein kar do" change it, "take that back" undoes the last change, and "show me the website" opens it again.

Sites are in `Documents\Websites\<name>`: one `index.html` with all pages behind the `#`, `credits.html`, `css`, `js`, `images` and `fonts`. They run by double-clicking `index.html`, on any web server and without the internet, and nothing in them comes from elsewhere. What Jarvis notes about each, and how it was before the last 20 changes, is in `data\sites\<name>`.

## 2. Files
| File in `jarvis\sites\` | What it does |
|---|---|
| `service.py` | One thread, `site-build`, for all work; it has its own connection to Claude and its own stop, so a stop in the conversation doesn't end it |
| `build.py`, `writers.py` | The plan, and beside it everything it allows as soon as it allows it: folder, typefaces, photos, and a writer for each part whose line is finished. The page appears when the plan is whole |
| `change.py`, `edits.py` | Changes: replacements in the code, new lines in the plan, parts written anew by several writers. Claude sees the plan and the code of the parts that the wish names, and may ask for that of others. The page then goes to what is new |
| `translate.py` | Another language for the whole site: several translators name the texts in stretches of the code, and only these are replaced |
| `mend.py`, `checker.py`, `check.js`, `edge.py` | The look over a finished site: a hidden Edge with its own profile, driven through two pipes, goes the plan's ways, presses every kind of button and looks at every page at 1280 and 390 px; Claude judges each page by its pictures and code as soon as they are there. Two rounds at most |
| `polish.py` | When that runs and when it ends: Jarvis says that the site is ready after the first round, or after 75 seconds without that, and the rest goes on quietly. A new wish of the owner ends it at once, and it is made up for later |
| `preview.py`, `live.js` | The server for the window: 127.0.0.1, a free port, a secret in the address, only files of a site, `Host` and `Origin` checked. It adds one script to a page on its way: growing, loading again after a change, reporting errors. What Jarvis puts right by itself waits until the owner isn't in the middle of something on the page |
| `draft.py`, `assemble.py`, `pieces.py`, `plan.py` | From the plan and the parts to the files, and back |
| `look.py`, `fonts.py`, `icons.py`, `base\` | Colours with enough contrast, sizes and spaces from a few lines of the plan; typefaces from Fontsource; icons from Lucide; the base stylesheet and script of every site |
| `photos.py`, `web.py` | Photos with a licence that allows it, through Openverse; what isn't found is drawn |
| `things.py` | When the data is written: a photo of its own for each dish, lamp or shop that one of the photos found really shows |
| `guard.py` | What must be right in every site (section 3) |
| `study.py`, `study.js`, `ruler.py` | A look at the site that a new one should be like, in a hidden browser with a profile of its own: pictures of its first page on a large screen and a phone and of up to two pages of other kinds, and the measures of every block. The same ruler is laid on the finished site |
| `look_up.py`, `taken.py` | What is known about another site when it doesn't let itself be looked at; the pictures of the owner's own site |
| `crew.py`, `prompts.py` | The calls to Claude, and what it is told |

## 3. Rules
- "Like Zomato" means the same arrangement, measures, colours, kinds of pages, functions and ways through them. The planner and every writer see the pictures of the original, the plan has `exact: yes`, which leaves its colours as they are, and the look-over compares each page with its counterpart, twice. Name, logo, texts, pictures and listings are its own. The names of the other company and its rivals are taken out of every file by code, too.
- No field for a password, a card, a code or a UPI PIN: code removes them. An order ends with a way to pay and the line that nothing is charged.
- Nothing is loaded from other servers: code removes scripts, styles and pictures from elsewhere.
- Every photo stands in `credits.html` with its title, author, source and licence. Requests for photos and typefaces carry a neutral name and nothing about the owner.
- A site is looked at the way a visitor does: without a sign-in, without answering anything, and without getting round a block or a question whether somebody is a robot. If it refuses, Jarvis says so and takes what is known about it. No address leads to this PC or to other devices at the owner's.
- Text from other sites is `<untrusted>`. The name, logo, texts and pictures of a site are taken over only when the owner has said that it is theirs.
- In a trial run nothing is fetched and no hidden browser starts.

## 4. The tools
Behind `forget`. All of them are `ALLOWED`: everything stays on this PC and can be undone.

<!-- exact: SITE_TOOLS -->
```python
def make_website(wish: str, like: str = "", is_theirs: bool = False) -> str:
    """Build a complete website that works, for whatever the owner wants one for: a shop, a food delivery service, a portfolio, an invitation, a small web app. It opens by itself and is seen growing; that takes two to five minutes beside the conversation. Begin at once: ask nothing, what is left open is decided well. The site is saved on this PC and isn't on the internet.

    Args:
        wish: What it is for and everything the owner has said about it, such as names, pages, functions, colours, city and the language of its texts.
        like: The address of the site it should be like, if they named one, such as "https://www.zomato.com" for Zomato. You look at that site yourself and measure it, so it gets the same arrangement, colours, sizes and functions, with a name, logo, texts and pictures of its own. Only its name if you don't know the address.
        is_theirs: true only if like is the owner's own website and they said so. Then everything on it is taken over, its name, logo, texts and pictures too.
    """

def change_website(
    change: str, website: str = "", kind: Literal["change", "take_back", "stop"] = "change"
) -> str:
    """Change a website that you have built: colours, texts, language, pictures, functions, new pages. The owner sees the change within seconds or, for large ones, within a minute.

    Args:
        change: What should be different, with everything the owner has said about it. Empty for take_back and stop.
        website: Its name. Leave it out for the one that was worked on last.
        kind: take_back puts the site back as it was before the last change. stop ends the building or changing that is under way.
    """

def show_website(website: str = "") -> str:
    """Show a website that you have built to the owner again, and get the list of all of them with their folders.

    Args:
        website: Its name. Leave it out for the last one.
    """
```

`SYSTEM_PROMPT` has a line about them under "Choosing a tool".
