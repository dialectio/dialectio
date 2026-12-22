"""The game "A word is missing" (app/models/coin.py): propose a word for a situation, vote, and
the winner goes on the map.

Anyone reads; only members with a proven email propose, vote and report, so a vote costs an
account. Words come in during the vote too, except its last CLOSING_DAYS (a late word would have
no time to collect votes). The first stage lasts until `proposals_until` and MIN_WORDS words,
the vote VOTING_DAYS and MIN_VOTES votes, whichever is later: a winner with three votes is no
prize. How the vote stands shows only after the member's own vote (else everybody follows
the leader).
"""

import gzip
import re
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.accounts import current_user, require_member
from app.api.contribute import find_place
from app.api.editor import require_editor
from app.api.feedback import check_limit
from app.api.lexicon import SessionDep, like_prefix
from app.api.points import region_centers
from app.models import (
    COUNTING,
    FINISHED,
    HIDDEN,
    HIDE_AFTER,
    ON_MAP_STATUSES,
    PROPOSING,
    VISIBLE,
    VOTING,
    CoinedWord,
    CoinReport,
    CoinRound,
    CoinVote,
    Form,
    User,
    Variety,
)
from app.turnstile import require_human

router = APIRouter(prefix="/api/coin", tags=["coin"])
editor_router = APIRouter(
    prefix="/api/editor/coin", tags=["editor"], dependencies=[Depends(require_editor)]
)

WORDS_EACH = 3  # words a member may propose in a round
MIN_WORDS = 5
MIN_VOTES = 20
VOTING_DAYS = 7
CLOSING_DAYS = 2  # no new words this long before the vote ends
WORD_LIMIT = (20, 3600)  # per IP per hour
REPORT_LIMIT = (20, 3600)

# One word in Ukrainian letters: "горесало", "м'якосум", "сум-сало"
WORD = re.compile(r"[а-щьюяґєії]+(?:['-][а-щьюяґєії]+)*")
APOSTROPHES = str.maketrans(dict.fromkeys("’ʼ`´‘", "'"))
# Headwords of Hrinchenko's dictionary (public domain), written by app/importers/coin_round.py
OLD_WORDS = Path(__file__).parents[1] / "importers" / "data" / "grinchenko_words.txt.gz"


@lru_cache
def old_words() -> frozenset[str]:
    with gzip.open(OLD_WORDS, "rt", encoding="utf-8") as file:
        return frozenset(file.read().split())


def clean_word(value: str) -> str:
    return value.strip().translate(APOSTROPHES).lower()


def require_voter(request: Request, session: Session) -> User:
    user = require_member(request, session)
    if user.email_verified_at is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "email_not_verified")
    return user


# --- the round and its stages ---


def words_count(session: Session, round_id: int) -> int:
    return session.scalar(
        select(func.count()).where(CoinedWord.round_id == round_id, CoinedWord.status == VISIBLE)
    )


def votes_by_word(session: Session, round_id: int) -> dict[int, int]:
    """Votes for the words in sight (a hidden word's votes don't count)."""
    rows = session.execute(
        select(CoinVote.word_id, func.count())
        .join(CoinedWord, CoinedWord.id == CoinVote.word_id)
        .where(CoinVote.round_id == round_id, CoinedWord.status == VISIBLE)
        .group_by(CoinVote.word_id)
    )
    return dict(rows.all())


def next_phase(session: Session, round_: CoinRound, now: datetime) -> str:
    if (
        round_.phase == PROPOSING
        and now >= round_.proposals_until
        and words_count(session, round_.id) >= MIN_WORDS
    ):
        return VOTING
    if (
        round_.phase == VOTING
        and now >= round_.voting_until
        and sum(votes_by_word(session, round_.id).values()) >= MIN_VOTES
    ):
        return COUNTING
    return round_.phase


def words_until(round_: CoinRound) -> datetime | None:
    """When the round stops taking words; None while no end is set."""
    if round_.voting_until is None:
        return None
    return round_.voting_until - timedelta(days=CLOSING_DAYS)


def takes_words(round_: CoinRound) -> bool:
    if round_.phase == PROPOSING:
        return True
    return round_.phase == VOTING and datetime.now(UTC) < words_until(round_)


def advance(session: Session, round_: CoinRound) -> CoinRound:
    """Move the round on when its stage is over (checked on every request, no scheduler)."""
    now = datetime.now(UTC)
    if next_phase(session, round_, now) == round_.phase:
        return round_
    session.refresh(round_, with_for_update=True)  # two visitors may come at once
    phase = next_phase(session, round_, now)
    if phase == VOTING and round_.phase == PROPOSING:
        round_.voting_until = now + timedelta(days=VOTING_DAYS)
    round_.phase = phase
    session.commit()
    return round_


def current_round(session: Session) -> CoinRound | None:
    """The round going on, else the last finished one."""
    round_ = session.scalar(
        select(CoinRound)
        .order_by((CoinRound.phase == FINISHED), CoinRound.created_at.desc(), CoinRound.id.desc())
        .limit(1)
    )
    return advance(session, round_) if round_ else None


class ForeignWord(BaseModel):
    word: str
    language: str  # ISO 639-1, named by the page
    literal: str
    source_url: str
    lng: float
    lat: float


class Example(BaseModel):
    word: str
    explanation: str


class WordOut(BaseModel):
    id: int
    word: str
    explanation: str
    author: str | None  # None: the author deleted the account
    place: str | None
    mine: bool
    # None until the member votes
    votes: int | None


class Winner(BaseModel):
    id: int
    word: str
    author: str | None
    place: str | None
    votes: int
    # On the map: the author's place, else the middle of Ukraine
    lng: float
    lat: float


class RoundOut(BaseModel):
    id: int
    situation: str
    phase: str
    foreign_words: list[ForeignWord]
    examples: list[Example]
    proposals_until: datetime
    voting_until: datetime | None
    words: list[WordOut]
    # How many are still needed for the stage to end (0: enough)
    words_needed: int
    votes_needed: int
    my_vote: int | None
    words_left: int  # words the member may still propose
    takes_words: bool
    words_until: datetime | None
    winner: Winner | None
    winners: int  # finished rounds with a winner to look at


UKRAINE = (31.4, 49.0)

# Every finished round with its winner, the newest first
WINNERS = (
    select(CoinRound, CoinedWord)
    .join(CoinedWord, CoinedWord.id == CoinRound.winner_id)
    .where(CoinRound.phase == FINISHED, CoinedWord.status == VISIBLE)
    .order_by(CoinRound.id.desc())
)


def place_name(word: CoinedWord) -> str | None:
    if word.settlement is not None:
        return word.settlement.names.get("uk", word.settlement.name)
    if word.region is not None:
        return word.region.name_uk or word.region.name_en
    return None


def place_point(session: Session, word: CoinedWord) -> tuple[float, float]:
    if word.settlement is not None:
        geom = word.settlement.geom
        lng, lat = session.execute(select(func.ST_X(geom), func.ST_Y(geom))).one()
        return lng, lat
    if word.region_id is not None:
        center = region_centers(session, {word.region_id}).get(word.region_id)
        if center is not None:
            return center[3], center[4]
    return UKRAINE


def winner_out(
    session: Session, round_: CoinRound, word: CoinedWord, author: str | None
) -> Winner | None:
    """The word as the round's winner, or None if it isn't one."""
    if round_.phase != FINISHED or round_.winner_id != word.id:
        return None
    lng, lat = place_point(session, word)
    return Winner(
        id=word.id,
        word=word.word,
        author=author,
        place=place_name(word),
        votes=votes_by_word(session, round_.id).get(word.id, 0),
        lng=lng,
        lat=lat,
    )


def round_out(session: Session, round_: CoinRound, user: User | None) -> RoundOut:
    rows = session.execute(
        select(CoinedWord, User.name)
        .outerjoin(User, User.id == CoinedWord.user_id)
        .where(CoinedWord.round_id == round_.id, CoinedWord.status == VISIBLE)
        .order_by(CoinedWord.created_at.desc(), CoinedWord.id.desc())
    ).all()
    votes = votes_by_word(session, round_.id)
    my_vote = None
    proposed = 0
    if user is not None:
        my_vote = session.scalar(
            select(CoinVote.word_id)
            .join(CoinedWord, CoinedWord.id == CoinVote.word_id)
            .where(
                CoinVote.round_id == round_.id,
                CoinVote.user_id == user.id,
                CoinedWord.status == VISIBLE,
            )
        )
        proposed = session.scalar(
            select(func.count()).where(
                CoinedWord.round_id == round_.id, CoinedWord.user_id == user.id
            )
        )
    show_votes = my_vote is not None or round_.phase in (COUNTING, FINISHED)
    winner = next(
        (
            winner_out(session, round_, word, author)
            for word, author in rows
            if word.id == round_.winner_id
        ),
        None,
    )
    return RoundOut(
        id=round_.id,
        situation=round_.situation,
        phase=round_.phase,
        foreign_words=[ForeignWord(**w) for w in round_.foreign_words],
        examples=[Example(**e) for e in round_.examples] if round_.phase == PROPOSING else [],
        proposals_until=round_.proposals_until,
        voting_until=round_.voting_until,
        words=[
            WordOut(
                id=word.id,
                word=word.word,
                explanation=word.explanation,
                author=author,
                place=place_name(word),
                mine=user is not None and word.user_id == user.id,
                votes=votes.get(word.id, 0) if show_votes else None,
            )
            for word, author in rows
        ],
        words_needed=max(0, MIN_WORDS - len(rows)),
        votes_needed=max(0, MIN_VOTES - sum(votes.values())),
        my_vote=my_vote,
        words_left=max(0, WORDS_EACH - proposed),
        takes_words=takes_words(round_),
        words_until=words_until(round_),
        winner=winner,
        winners=session.scalar(select(func.count()).select_from(WINNERS.subquery())),
    )


@router.get("/current")
def get_current(request: Request, session: SessionDep) -> RoundOut:
    round_ = current_round(session)
    if round_ is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no_round")
    return round_out(session, round_, current_user(request, session))


def visible_word(session: Session, word_id: int) -> CoinedWord:
    word = session.get(CoinedWord, word_id)
    if word is None or word.status != VISIBLE:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "unknown_word")
    return word


class SharedWord(BaseModel):
    """A word as its shared link shows it."""

    id: int
    word: str
    explanation: str
    author: str | None
    situation: str
    phase: str
    foreign_words: list[ForeignWord]
    # Its place on the map, for a winner
    winner: Winner | None


def shared_word(session: Session, round_: CoinRound, word: CoinedWord) -> SharedWord:
    author = session.get(User, word.user_id) if word.user_id else None
    return SharedWord(
        id=word.id,
        word=word.word,
        explanation=word.explanation,
        author=author.name if author else None,
        situation=round_.situation,
        phase=round_.phase,
        foreign_words=[ForeignWord(**w) for w in round_.foreign_words],
        winner=winner_out(session, round_, word, author.name if author else None),
    )


@router.get("/words/{word_id}")
def get_word(word_id: int, session: SessionDep) -> SharedWord:
    word = visible_word(session, word_id)
    round_ = advance(session, session.get(CoinRound, word.round_id))
    return shared_word(session, round_, word)


@router.get("/winners")
def get_winners(session: SessionDep) -> list[SharedWord]:
    """The words that won, one a round, for the page "New words"."""
    return [shared_word(session, round_, word) for round_, word in session.execute(WINNERS)]


class CoinHit(BaseModel):
    id: int
    word: str
    situation: str
    exact: bool  # the whole word was typed


# Winners by their beginning, or by a foreign word of their round ("Kummerspeck"); search_key
# ignores accents and script, as in the word search
SEARCH = text("""
    SELECT w.id, w.word, r.situation, search_key(w.word) = search_key(:q) AS exact
    FROM coin_round r JOIN coined_word w ON w.id = r.winner_id
    WHERE r.phase = 'finished' AND w.status = 'visible'
      AND (search_key(w.word) LIKE :prefix ESCAPE '\\'
           OR EXISTS (SELECT 1 FROM jsonb_array_elements(r.foreign_words) f
                      WHERE search_key(f->>'word') LIKE :prefix ESCAPE '\\'))
    ORDER BY exact DESC, w.word
    LIMIT 3
""")


@router.get("/search")
def search_winners(
    session: SessionDep, q: Annotated[str, Query(min_length=1, max_length=100)]
) -> list[CoinHit]:
    """The rounds' winners for the search box, which lists them apart from real words."""
    q = clean_word(q)
    key = session.scalar(select(func.search_key(q)))
    if not key or len(key) < 3:
        return []
    rows = session.execute(SEARCH, {"q": q, "prefix": like_prefix(key)}).mappings()
    return [CoinHit(**row) for row in rows]


# --- proposing ---


class WordIn(BaseModel):
    round_id: int
    word: str = Field(max_length=60)
    explanation: str = Field(min_length=3, max_length=200)
    settlement_id: int | None = None
    region: str = Field(default="", max_length=10)
    print_ok: bool = False
    captcha: str = Field(default="", max_length=2048)


def open_round(session: Session, round_id: int, phase: str | None = None) -> CoinRound:
    """The round if it is in `phase` (None: if it still takes words), else 409."""
    round_ = session.get(CoinRound, round_id)
    if round_ is not None:
        advance(session, round_)
    if round_ is None or not (takes_words(round_) if phase is None else round_.phase == phase):
        raise HTTPException(status.HTTP_409_CONFLICT, "stage_over")
    return round_


def known_word(session: Session, word: str) -> bool:
    """The word is already Ukrainian: on the site (dialects too) or in Hrinchenko's dictionary."""
    if word in old_words():
        return True
    return (
        session.scalar(
            select(Form.id)
            .join(Variety, Variety.id == Form.variety_id)
            .where(
                func.lower(Form.spelling) == word,
                Form.status.in_(ON_MAP_STATUSES),
                (Variety.code == "ukr") | Variety.code.startswith("ukr-"),
            )
            .limit(1)
        )
        is not None
    )


@router.post("/words", status_code=status.HTTP_201_CREATED)
def propose(data: WordIn, request: Request, session: SessionDep) -> RoundOut:
    user = require_voter(request, session)
    check_limit("coin_word", request, WORD_LIMIT)
    word = clean_word(data.word)
    explanation = " ".join(data.explanation.split())
    if not (3 <= len(word) <= 40 and WORD.fullmatch(word)):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "bad_word")
    if len(explanation) < 3 or re.search(r"https?:|www\.", explanation, re.IGNORECASE):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "bad_explanation")
    round_ = open_round(session, data.round_id)
    # The member's row is locked: two requests at once can't pass the limit together
    session.scalar(select(User.id).where(User.id == user.id).with_for_update())
    proposed = session.scalar(
        select(func.count()).where(CoinedWord.round_id == round_.id, CoinedWord.user_id == user.id)
    )
    if proposed >= WORDS_EACH:
        raise HTTPException(status.HTTP_409_CONFLICT, "too_many_words")
    if known_word(session, word):
        raise HTTPException(status.HTTP_409_CONFLICT, "known_word")
    settlement, region = find_place(session, data.settlement_id, data.region)
    require_human(request, data.captcha)
    session.add(
        CoinedWord(
            round_id=round_.id,
            user_id=user.id,
            word=word,
            explanation=explanation,
            settlement_id=settlement.id if settlement else None,
            region_id=region.id if region else None,
            print_ok=data.print_ok,
        )
    )
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "taken") from None
    return round_out(session, round_, user)


@router.delete("/words/{word_id}")
def withdraw(word_id: int, request: Request, session: SessionDep) -> RoundOut:
    """Members take their own word back until the vote starts. A hidden one stays with
    the editors (it also keeps counting against the limit)."""
    user = require_member(request, session)
    word = visible_word(session, word_id)
    if word.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "unknown_word")
    round_ = open_round(session, word.round_id, PROPOSING)
    session.delete(word)
    session.commit()
    return round_out(session, round_, user)


# --- voting and reports ---


@router.post("/words/{word_id}/vote")
def vote(word_id: int, request: Request, session: SessionDep) -> RoundOut:
    """Vote for a word, or move the vote to it. Nobody votes for their own word."""
    user = require_voter(request, session)
    word = visible_word(session, word_id)
    round_ = open_round(session, word.round_id, VOTING)
    if word.user_id == user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "own_word")
    session.execute(
        insert(CoinVote)
        .values(round_id=round_.id, word_id=word.id, user_id=user.id)
        .on_conflict_do_update(
            index_elements=[CoinVote.round_id, CoinVote.user_id], set_={"word_id": word.id}
        )
    )
    session.commit()
    return round_out(session, advance(session, round_), user)


class ReportIn(BaseModel):
    reason: str = Field(default="", max_length=500)


@router.post("/words/{word_id}/report", status_code=status.HTTP_204_NO_CONTENT)
def report(word_id: int, data: ReportIn, request: Request, session: SessionDep) -> None:
    """Report a word (once per member); HIDE_AFTER open reports hide it until an editor decides.
    A rejected report can't be repeated, so rivals can't hide a word an editor restored."""
    user = require_voter(request, session)
    check_limit("coin_report", request, REPORT_LIMIT)
    word = visible_word(session, word_id)
    if word.user_id == user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "own_word")
    session.execute(
        insert(CoinReport)
        .values(word_id=word.id, user_id=user.id, reason=data.reason.strip())
        .on_conflict_do_nothing()
    )
    open_reports = session.scalar(
        select(func.count()).where(CoinReport.word_id == word.id, ~CoinReport.resolved)
    )
    finished = session.get(CoinRound, word.round_id).phase == FINISHED
    # An editor has checked the winner: only an editor takes it down
    if open_reports >= HIDE_AFTER and not finished:
        word.status = HIDDEN
        word.hidden_by = "reports"
    session.commit()


# --- editors ---


class EditorWord(BaseModel):
    id: int
    word: str
    explanation: str
    author: str | None
    hidden: bool
    votes: int
    reasons: list[str]  # of the open reports, "" when none was given


class EditorRound(BaseModel):
    id: int
    situation: str
    phase: str
    # Hidden or reported words, and in COUNTING the words with the most votes
    words: list[EditorWord]
    leaders: list[EditorWord]


@editor_router.get("")
def editor_round(session: SessionDep) -> EditorRound | None:
    round_ = current_round(session)
    if round_ is None:
        return None
    votes = votes_by_word(session, round_.id)
    reasons: dict[int, list[str]] = {}
    for row in session.scalars(
        select(CoinReport)
        .join(CoinedWord, CoinedWord.id == CoinReport.word_id)
        .where(CoinedWord.round_id == round_.id, ~CoinReport.resolved)
    ):
        reasons.setdefault(row.word_id, []).append(row.reason)
    out = [
        EditorWord(
            id=word.id,
            word=word.word,
            explanation=word.explanation,
            author=author,
            hidden=word.status == HIDDEN,
            votes=votes.get(word.id, 0),
            reasons=reasons.get(word.id, []),
        )
        for word, author in session.execute(
            select(CoinedWord, User.name)
            .outerjoin(User, User.id == CoinedWord.user_id)
            .where(CoinedWord.round_id == round_.id)
            .order_by(CoinedWord.id)
        )
    ]
    best = max(votes.values(), default=0)
    return EditorRound(
        id=round_.id,
        situation=round_.situation,
        phase=round_.phase,
        words=[w for w in out if w.hidden or w.reasons],
        leaders=[w for w in out if round_.phase == COUNTING and best and w.votes == best],
    )


def any_word(session: Session, word_id: int) -> CoinedWord:
    word = session.get(CoinedWord, word_id)
    if word is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "unknown_word")
    return word


def decide(session: Session, word: CoinedWord, hidden: bool) -> None:
    word.status = HIDDEN if hidden else VISIBLE
    word.hidden_by = "editor" if hidden else None
    for row in session.scalars(
        select(CoinReport).where(CoinReport.word_id == word.id, ~CoinReport.resolved)
    ):
        row.resolved = True
    session.commit()


@editor_router.post("/words/{word_id}/hide", status_code=status.HTTP_204_NO_CONTENT)
def editor_hide(word_id: int, session: SessionDep) -> None:
    decide(session, any_word(session, word_id), hidden=True)


@editor_router.post("/words/{word_id}/restore", status_code=status.HTTP_204_NO_CONTENT)
def editor_restore(word_id: int, session: SessionDep) -> None:
    decide(session, any_word(session, word_id), hidden=False)


@editor_router.post("/words/{word_id}/win", status_code=status.HTTP_204_NO_CONTENT)
def editor_win(word_id: int, session: SessionDep) -> None:
    """Confirm the winner: the word with the most votes (one of them, in a tie). To refuse a
    leader an editor hides it first, and the next word leads."""
    word = visible_word(session, word_id)
    round_ = open_round(session, word.round_id, COUNTING)
    votes = votes_by_word(session, round_.id)
    if not votes or votes.get(word.id, 0) < max(votes.values()):
        raise HTTPException(status.HTTP_409_CONFLICT, "not_leading")
    round_.winner_id = word.id
    round_.phase = FINISHED
    session.commit()
