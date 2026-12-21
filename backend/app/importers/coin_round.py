"""Start a round of the game "A word is missing" (app/api/coin.py) from data/coin_rounds.json.

    uv run python -m app.importers.coin_round <slug>        start it, its first stage lasts a week
    uv run python -m app.importers.coin_round --old-words   rebuild the list of Hrinchenko's words

One round at a time. Foreign words must be checked in a dictionary (`source_url`): the web is
full of "untranslatable words" that don't exist. The list of old words
(data/grinchenko_words.txt.gz) lets the game say "this word exists already"; it needs the
dictionary's pages the `grinchenko` importer downloads.
"""

import gzip
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import select

from app.api.coin import OLD_WORDS, WORD, clean_word
from app.db.session import SessionLocal
from app.models import FINISHED, CoinRound

ROUNDS = Path(__file__).parent / "data" / "coin_rounds.json"
PROPOSAL_DAYS = 7


def start(slug: str) -> None:
    rounds = json.loads(ROUNDS.read_text(encoding="utf-8"))
    if slug not in rounds:
        sys.exit(f"Unknown round {slug!r}; there are: {', '.join(rounds)}")
    with SessionLocal() as session:
        going = session.scalar(select(CoinRound.slug).where(CoinRound.phase != FINISHED))
        if going:
            sys.exit(f"The round {going!r} is not finished")
        if session.scalar(select(CoinRound.id).where(CoinRound.slug == slug)):
            sys.exit(f"The round {slug!r} was played already")
        session.add(
            CoinRound(
                slug=slug,
                proposals_until=datetime.now(UTC) + timedelta(days=PROPOSAL_DAYS),
                **rounds[slug],
            )
        )
        session.commit()
    print(f"Started {slug!r}")


def save_old_words() -> None:
    from app.importers.grinchenko import BOLD, sections

    words = set()
    for body in sections().values():
        header = BOLD.search(body)
        if header:
            word = clean_word(header.group(1).replace("́", "").split(",")[0].strip(" !."))
            word = word.split(". ")[-1]  # "I. бойко"
            if WORD.fullmatch(word):
                words.add(word)
    # A fixed time in the header: the same words give the same file
    with OLD_WORDS.open("wb") as raw, gzip.GzipFile("", "wb", fileobj=raw, mtime=0) as file:
        file.write("\n".join(sorted(words)).encode())
    print(f"{len(words)} words")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    save_old_words() if sys.argv[1] == "--old-words" else start(sys.argv[1])
