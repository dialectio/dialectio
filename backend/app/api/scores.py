"""The games' points: the leaderboard and a member's own points and achievements.

Points are earned in app/scores.py. The leaderboard shows members by their profile name, unless
they hid themselves in the profile; weeks start on Monday, Kyiv time.
"""

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request, status
from pydantic import BaseModel
from sqlalchemy import func, select, text

from app import scores
from app.api.accounts import current_user, require_member
from app.api.lexicon import SessionDep
from app.models import VOICE_LANGUAGES, Achievement, ScoreEvent

router = APIRouter(prefix="/api/scores", tags=["scores"])

TOP = 50
LANGUAGE = f"^({'|'.join(VOICE_LANGUAGES)})$"

# Members on the leaderboard ranked by their points in a period (and language); ties go to who
# got there first
RANKING = text(
    """
    WITH totals AS (
      SELECT e.user_id, sum(e.points) AS points, max(e.created_at) AS last
      FROM score_event e
      WHERE (CAST(:week AS boolean) IS FALSE
             OR e.created_at >= date_trunc('week', now() AT TIME ZONE 'Europe/Kyiv')
                                AT TIME ZONE 'Europe/Kyiv')
        AND (CAST(:language AS text) IS NULL OR e.language = :language)
      GROUP BY e.user_id
    ),
    ranked AS (
      SELECT t.user_id, u.name, t.points,
             rank() OVER (ORDER BY t.points DESC) AS rank,
             row_number() OVER (ORDER BY t.points DESC, t.last) AS position
      FROM totals t JOIN app_user u ON u.id = t.user_id
      WHERE u.on_leaderboard AND t.points > 0
    )
    SELECT user_id, name, points, rank FROM ranked
    WHERE position <= :top OR user_id = :me
    ORDER BY position
    """
)


class Entry(BaseModel):
    rank: int
    name: str
    points: int
    me: bool


class Leaderboard(BaseModel):
    entries: list[Entry]  # the top TOP, plus the member when they are further down


@router.get("/leaderboard")
def leaderboard(
    request: Request,
    session: SessionDep,
    period: Literal["week", "all"] = "week",
    language: Annotated[str | None, Query(pattern=LANGUAGE)] = None,
) -> Leaderboard:
    scores.settle(session)
    user = current_user(request, session)
    me = user.id if user else -1
    rows = session.execute(
        RANKING, {"week": period == "week", "language": language, "top": TOP, "me": me}
    ).all()
    return Leaderboard(
        entries=[
            Entry(rank=r.rank, name=r.name, points=r.points, me=r.user_id == me) for r in rows
        ]
    )


class Earned(BaseModel):
    code: str
    earned_at: datetime


class MyScore(BaseModel):
    total: int
    by_language: dict[str, int]
    achievements: list[Earned]
    on_leaderboard: bool


@router.get("/mine")
def my_score(request: Request, session: SessionDep) -> MyScore | None:
    """The member's points and achievements; None for a guest."""
    user = current_user(request, session)
    if user is None:
        return None
    scores.settle(session)
    rows = session.execute(
        select(ScoreEvent.language, func.sum(ScoreEvent.points))
        .where(ScoreEvent.user_id == user.id)
        .group_by(ScoreEvent.language)
    ).all()
    earned = session.scalars(
        select(Achievement).where(Achievement.user_id == user.id).order_by(Achievement.earned_at)
    ).all()
    return MyScore(
        total=sum(n for _, n in rows),
        by_language={lang: n for lang, n in rows if lang},
        achievements=[Earned(code=a.code, earned_at=a.earned_at) for a in earned],
        on_leaderboard=user.on_leaderboard,
    )


class VisibilityIn(BaseModel):
    on_leaderboard: bool


@router.put("/visibility", status_code=status.HTTP_204_NO_CONTENT)
def set_visibility(data: VisibilityIn, request: Request, session: SessionDep) -> None:
    user = require_member(request, session)
    user.on_leaderboard = data.on_leaderboard
    session.commit()
