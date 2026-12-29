"""Offline rehearsal only. No Telegram client or access to the live spreadsheet."""
from collections import Counter, defaultdict
from dataclasses import dataclass
import sqlite3

from batch import OPENING as DRAFTS

CAMPAIGN = "magnitron-2-spring-2027:opening"


@dataclass(frozen=True)
class Entry:
    user_id: int
    language: str
    status: str


def preview(entries, approved, history):
    """Use reviewed statuses. An unresolved row excludes the entire Telegram ID."""
    groups = defaultdict(list)
    for entry in entries:
        groups[entry.user_id].append(entry)

    counts = Counter()
    for user_id, group in groups.items():
        if type(user_id) is not int or user_id <= 0 or user_id not in approved:
            continue
        if any(row.status not in {"Новый", "reviewed_unpaid"} for row in group):
            continue
        languages = {row.language for row in group}
        if len(languages) != 1:
            continue
        language = languages.pop()
        if language not in DRAFTS:
            continue
        with history:
            result = history.execute(
                "INSERT INTO rehearsal VALUES (?, ?, ?) ON CONFLICT(campaign, user_id) DO NOTHING",
                (CAMPAIGN, user_id, language),
            )
        if result.rowcount:
            counts[language] += 1
    return counts


def rehearse():
    rows = [
        Entry(1, "ru", "Новый"), Entry(1, "ru", "Новый"),
        Entry(2, "en", "reviewed_unpaid"), Entry(3, "ru", "On Hold"),
        Entry(4, "en", "Test"), Entry(5, "en", "Новый"), Entry(5, "en", "Paid"),
        Entry(6, "ru", "unverified_offer"), Entry(7, "en", "Новый"),
        Entry(8, "ru", "Новый"), Entry(8, "en", "Новый"), Entry(9, "", "Новый"),
    ]
    approved = {1, 2, 3, 4, 5, 6, 8, 9}
    history = sqlite3.connect(":memory:")
    try:
        history.execute("CREATE TABLE rehearsal (campaign TEXT, user_id INTEGER, language TEXT, "
                        "PRIMARY KEY(campaign, user_id))")
        first = preview(rows, approved, history)
        repeat = preview(rows, approved, history)
        selected = set(history.execute("SELECT user_id, language FROM rehearsal"))
        if selected != {(1, "ru"), (2, "en")} or repeat:
            raise AssertionError("Unexpected rehearsal audience")
        print(f"Offline only: RU {first['ru']}, EN {first['en']}, repeat {sum(repeat.values())}")
    finally:
        history.close()


if __name__ == "__main__":
    rehearse()
    for draft in DRAFTS.values():
        print("\n" + draft)
