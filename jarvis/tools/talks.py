"""Looking into the conversations of before."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from jarvis.brain.tool import tool
from jarvis.errors import ToolFailed
from jarvis.lines import DELETE_TALKS
from jarvis.safety.approvals import make_card
from jarvis.safety.levels import Level, Ruling
from jarvis.safety.untrusted import untrusted
from jarvis.tools.paths import count

if TYPE_CHECKING:
    from jarvis.archive import Archive
    from jarvis.tools.registry import Services

DELETES = Ruling(Level.ASK, "This deletes earlier conversations.", "delete")
MOST_FOUND = 20
MOST_DELETED = 25
LONGEST_TALK = 18_000
SOURCE = "earlier conversations"


def tools(s: Services) -> list[Any]:
    @tool
    def past_conversations(words: str = "", conversation_id: str = "") -> str:
        """Look into the earlier conversations with the owner, which the app keeps on this PC. Use it when they refer to something from before this conversation, such as "what did we decide about the trip?". Without arguments it lists the latest 20, newest first.

        Args:
            words: Lists only those in which every one of these words occurs. Take few, in the language that was spoken then, and try others if nothing is found.
            conversation_id: The id from an earlier result, to read that conversation. Of a very long one you get the end.
        """
        archive = _archive(s)
        if conversation_id:
            return _read(archive, conversation_id)
        found, in_all = archive.find(words, MOST_FOUND, leave_out=archive.current)
        if not found:
            return f"No earlier conversation has all of these words: {words}." if words.strip() else _none_kept(archive)
        lines = [f"[{talk.id}] {talk.changed.replace('T', ' ')[:16]}, {talk.title}\n  {talk.about}" for talk in found]
        more = f" These are the newest {len(found)}." if in_all > len(found) else ""
        return f"{count(in_all, 'conversation')}.{more}\n{untrusted(SOURCE, '\n'.join(lines))}"

    @tool
    def delete_conversations(conversation_ids: list[str]) -> str:
        """Move earlier conversations to the Recycle Bin, at most 25 at once. Find their ids with past_conversations first.

        Args:
            conversation_ids: The ids, as past_conversations gives them.
        """
        archive = _archive(s)
        ids = list(dict.fromkeys(conversation_ids))
        if not 0 < len(ids) <= MOST_DELETED:
            raise ToolFailed(f"conversation_ids needs 1 to {MOST_DELETED} ids. Nothing was deleted.")
        titles = {}
        for talk_id in ids:
            talk = archive.read(talk_id)
            if not talk:
                raise ToolFailed(f"There is no conversation with the id {talk_id}. Nothing was deleted.")
            titles[talk_id] = f"{talk.changed.replace('T', ' ')[:16]}, {talk.title}"

        s.require(
            DELETES,
            lambda level: make_card(
                tool="delete_conversations",
                level=level,
                title=f"Delete {count(len(ids), 'conversation')}?",
                rows=[*(("Conversation", title) for title in titles.values()), ("Goes to", "Recycle Bin")],
                yes="Yes, delete",
                spoken=DELETE_TALKS.en,
                spoken_hindi=DELETE_TALKS.hi,
            ),
        )
        s.has_acted.set()
        for talk_id in ids:
            archive.delete(talk_id, s.pc.recycle)
        return f"Moved {count(len(ids), 'conversation')} to the Recycle Bin."

    return [past_conversations, delete_conversations]


def _archive(s: Services) -> Archive:
    if not s.archive:
        raise ToolFailed("No conversations are kept here.")
    return s.archive


def _none_kept(archive: Archive) -> str:
    return "There is no earlier conversation." + ("" if archive.is_on else " The owner has switched keeping them off.")


def _read(archive: Archive, talk_id: str) -> str:
    talk = archive.read(talk_id)
    if not talk:
        raise ToolFailed(f"There is no conversation with the id {talk_id}.")
    names = {"owner": "Owner", "jarvis": "Jarvis"}
    text = "\n\n".join(
        f"{'Planned job' if turn.planned else names[turn.who]}, {turn.time}: {turn.text}" for turn in talk.turns
    )
    cut = "" if len(text) <= LONGEST_TALK else f" [cut: the first {len(text) - LONGEST_TALK} characters]"
    # What Jarvis said there may come from a page or a file.
    return f"Conversation from {talk.began.replace('T', ' ')[:16]}.{cut}\n{untrusted(SOURCE, text[-LONGEST_TALK:])}"
