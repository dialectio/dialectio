"""The game "A word is missing": a situation other languages have a word for and Ukrainian does
not; members coin a word, then vote, and the winner goes on the game's map.

Coined words live only in these tables, never among the dictionary's words (`form`), so search,
statistics, tests and exports don't meet them. A round goes PROPOSING -> VOTING -> COUNTING (an
editor checks the winner) -> FINISHED; see app/api/coin.py for when.
"""

from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base
from app.models.lexicon import Region
from app.models.places import Settlement

PROPOSING = "proposing"
VOTING = "voting"
COUNTING = "counting"
FINISHED = "finished"


class CoinRound(Base):
    __tablename__ = "coin_round"

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(60), unique=True)
    situation: Mapped[str] = mapped_column(Text)
    # Languages that have the word: [{word, language, literal, source_url, lng, lat}]
    foreign_words: Mapped[list[dict]] = mapped_column(JSONB, default=list, server_default="[]")
    # The team's words to start with, shown as examples: [{word, explanation}]; not in the vote
    examples: Mapped[list[dict]] = mapped_column(JSONB, default=list, server_default="[]")
    phase: Mapped[str] = mapped_column(String(10), default=PROPOSING, server_default=PROPOSING)
    proposals_until: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Set when the voting starts
    voting_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    winner_id: Mapped[int | None] = mapped_column(
        ForeignKey("coined_word.id", ondelete="SET NULL", use_alter=True)
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CoinedWord(Base):
    __tablename__ = "coined_word"
    __table_args__ = (UniqueConstraint("round_id", "word"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    round_id: Mapped[int] = mapped_column(
        ForeignKey("coin_round.id", ondelete="CASCADE"), index=True
    )
    # The word stays without a name when its author deletes the account
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("app_user.id", ondelete="SET NULL"), index=True
    )
    word: Mapped[str] = mapped_column(String(40))  # lower case
    explanation: Mapped[str] = mapped_column(String(200))
    # Where the author is from, if they said
    settlement_id: Mapped[int | None] = mapped_column(
        ForeignKey("settlement.id", ondelete="SET NULL")
    )
    region_id: Mapped[int | None] = mapped_column(ForeignKey("region.id"))
    # The author allows the word and their name on printed things (cards, posters)
    print_ok: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # visible or hidden, as comments (app/models/discussion.py)
    status: Mapped[str] = mapped_column(String(10), default="visible", server_default="visible")
    hidden_by: Mapped[str | None] = mapped_column(String(30))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    settlement: Mapped[Settlement | None] = relationship()
    region: Mapped[Region | None] = relationship()


class CoinVote(Base):
    """A member's one vote in a round; they can move it while the voting lasts."""

    __tablename__ = "coin_vote"
    __table_args__ = (UniqueConstraint("round_id", "user_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    round_id: Mapped[int] = mapped_column(ForeignKey("coin_round.id", ondelete="CASCADE"))
    word_id: Mapped[int] = mapped_column(
        ForeignKey("coined_word.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("app_user.id", ondelete="SET NULL"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CoinReport(Base):
    """A member's report of a word: HIDE_AFTER of them hide it until an editor decides."""

    __tablename__ = "coin_report"
    __table_args__ = (UniqueConstraint("word_id", "user_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    word_id: Mapped[int] = mapped_column(
        ForeignKey("coined_word.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[int] = mapped_column(ForeignKey("app_user.id", ondelete="CASCADE"), index=True)
    reason: Mapped[str] = mapped_column(String(500), default="", server_default="")
    resolved: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
