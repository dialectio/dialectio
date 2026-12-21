"""The "Where is this voice from?" game (docs/voice-game.md).

A member records how they describe a scene (a picture) in their own words and says where they
are from; players listen and mark on the map where they think the speaker is from. Points come
in steps of distance, stretched for languages spoken over a wider area (`SCALE`). A player's
first mark on a recording is final: the answer is only revealed by it.
"""

import time
import uuid
from collections import defaultdict, deque
from datetime import date, datetime, timedelta
from datetime import time as day_time
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
    status,
)
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import scores
from app.api.accounts import current_user, require_member
from app.api.contribute import AUDIO_TYPES, find_place
from app.api.editor import require_editor
from app.api.feedback import check_limit
from app.api.gold import voter_hash
from app.api.lexicon import SessionDep
from app.api.points import km_between, region_centers
from app.config import MEDIA_DIR, MEDIA_URL_PREFIX
from app.models import (
    HIDDEN,
    HIDE_AFTER,
    LINGUA_LIBRE,
    VISIBLE,
    VOICE_LANGUAGES,
    DailyVoice,
    RecordingReport,
    Region,
    User,
    VoiceGuess,
    VoiceRecording,
)
from app.models.voice import GUESS
from app.turnstile import require_human

router = APIRouter(prefix="/api/voice", tags=["voice"])
editor_router = APIRouter(
    prefix="/api/editor/voice", tags=["editor"], dependencies=[Depends(require_editor)]
)

# The pictures to describe: frontend/public/scenes/<scene>.svg
SCENES = (
    "football", "market", "kitchen", "rain", "winter", "beach", "picnic", "bicycle", "feast",
    "morning",
)
ROUND_SIZE = 5
MIN_SECONDS, MAX_SECONDS = 5, 90
MAX_VOICE_BYTES = 3_000_000  # 90 s of compressed speech is well under this
VOICE_AUDIO_TYPES = {k: v for k, v in AUDIO_TYPES.items() if k != "audio/wav"}
RECORDINGS_PER_HOUR = 5
REPORT_LIMIT = (20, 3600)  # reports per IP per hour
EDITOR_LIMIT = 200

# Points for a mark within each distance (km, on the language's scale)
STEPS = ((50, 100), (100, 75), (250, 50), (500, 25), (1000, 10))
COUNTRY_BONUS = 10
# Distances stretch with the area a language is spoken in (≈ √(area / Ukraine's area)), so a
# guess in the US is not judged as strictly as one in Ukraine
SCALE = {"ukr": 1.0, "pol": 1.0, "deu": 1.0, "fra": 1.5, "spa": 3.0, "eng": 3.5}

LANGUAGE = f"^({'|'.join(VOICE_LANGUAGES)})$"

_recent: dict[int, deque[float]] = defaultdict(deque)


def points_for(distance_km: float, language: str, same_country: bool) -> int:
    scaled = distance_km / SCALE.get(language, 1.0)
    points = next((p for limit, p in STEPS if scaled <= limit), 0)
    return points + (COUNTRY_BONUS if same_country else 0)


def player_of(request: Request, session: Session, voter: str) -> tuple[str, User | None]:
    """The member ("user:<id>"), else the guest's hashed browser id."""
    user = current_user(request, session)
    return (f"user:{user.id}", user) if user else (voter_hash(voter), None)


def check_rate(user_id: int) -> None:
    now = time.monotonic()
    window = _recent[user_id]
    while window and now - window[0] > 3600:
        window.popleft()
    if len(window) >= RECORDINGS_PER_HOUR:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many recordings")
    window.append(now)


def audio_url(recording: VoiceRecording) -> str:
    return f"{MEDIA_URL_PREFIX}/{recording.audio}"


def delete_audio(recording: VoiceRecording) -> None:
    (MEDIA_DIR / recording.audio).unlink(missing_ok=True)


COUNTRY_AT = text("""
    SELECT id FROM region
    WHERE level = 'country' AND ST_Intersects(geom, ST_SetSRID(ST_Point(:lng, :lat), 4326))
    LIMIT 1
""")


def country_of(region: Region) -> int:
    return region.parent_id if region.level != "country" and region.parent_id else region.id


def names_of(region: Region) -> dict[str, str]:
    names = {**(region.names or {}), "en": region.name_en}
    if region.name_uk:
        names["uk"] = region.name_uk
    return names


# --- recording ---


class Scenes(BaseModel):
    scenes: list[str]


@router.get("/scenes")
def scenes() -> Scenes:
    return Scenes(scenes=list(SCENES))


class Created(BaseModel):
    id: int
    # Achievements the recording brought (app/scores.py)
    achievements: list[str] = []


@router.post("/recordings", status_code=status.HTTP_201_CREATED)
async def record(
    request: Request,
    session: SessionDep,
    language: Annotated[str, Form(pattern=LANGUAGE)],
    scene: Annotated[str, Form(max_length=40)],
    duration_s: Annotated[int, Form(ge=MIN_SECONDS, le=MAX_SECONDS)],
    # Consent to keep and play the voice, and that the speaker is 16 or older
    consent: Annotated[bool, Form()],
    adult: Annotated[bool, Form()],
    audio: Annotated[UploadFile, File()],
    # Allows the recording in the open corpus (CC BY 4.0)
    corpus: Annotated[bool, Form()] = False,
    settlement_id: Annotated[int | None, Form()] = None,
    region: Annotated[str, Form(max_length=10)] = "",
    captcha: Annotated[str, Form(max_length=2048)] = "",
) -> Created:
    member = require_member(request, session)
    if not (consent and adult):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Consent is required")
    if scene not in SCENES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Unknown scene")
    settlement, where = find_place(session, settlement_id, region)
    if where is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Where are you from?")
    check_rate(member.id)
    require_human(request, captcha)

    content_type = (audio.content_type or "").split(";")[0].strip()
    extension = VOICE_AUDIO_TYPES.get(content_type)
    if extension is None:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Unsupported audio")
    data = await audio.read(MAX_VOICE_BYTES + 1)
    if len(data) > MAX_VOICE_BYTES:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "Recording is too long")

    if settlement is not None:
        lng, lat = session.execute(
            select(func.ST_X(settlement.geom), func.ST_Y(settlement.geom))
        ).one()
    else:
        _, _, _, lng, lat, _ = region_centers(session, {where.id})[where.id]

    path = f"voice/{uuid.uuid4().hex}.{extension}"
    (MEDIA_DIR / "voice").mkdir(parents=True, exist_ok=True)
    (MEDIA_DIR / path).write_bytes(data)
    recording = VoiceRecording(
        user_id=member.id,
        language=language,
        scene=scene,
        settlement=settlement,
        region=where,
        lng=lng,
        lat=lat,
        audio=path,
        duration_s=duration_s,
        corpus=corpus,
    )
    session.add(recording)
    session.flush()
    new = scores.after_recording(session, recording)
    session.commit()
    return Created(id=recording.id, achievements=new)


@router.delete("/recordings/{recording_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_recording(recording_id: int, request: Request, session: SessionDep) -> None:
    member = require_member(request, session)
    recording = session.get(VoiceRecording, recording_id)
    if recording is None or recording.user_id != member.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown recording")
    delete_audio(recording)
    scores.recording_deleted(session, recording)
    session.delete(recording)
    session.commit()


def delete_member_recordings(session: Session, user_id: int) -> None:
    """The files of a member's recordings, before the account (and rows) go."""
    for recording in session.scalars(
        select(VoiceRecording).where(VoiceRecording.user_id == user_id)
    ):
        delete_audio(recording)


# --- playing ---


# Licenses of archive recordings (app/importers/voice_archive.py) and their deeds
LICENSE_URLS = {
    "CC0": "https://creativecommons.org/publicdomain/zero/1.0/",
    "CC BY 3.0": "https://creativecommons.org/licenses/by/3.0/",
    "CC BY 4.0": "https://creativecommons.org/licenses/by/4.0/",
    "CC BY-SA 3.0": "https://creativecommons.org/licenses/by-sa/3.0/",
    "CC BY-SA 4.0": "https://creativecommons.org/licenses/by-sa/4.0/",
}


class Credit(BaseModel):
    """Whom an archive recording is credited to. The author and the file's page come only with
    the answer: names like "Kharkivian" or a file title naming the dialect give the place away."""

    # None on a card before the player's mark
    author: str | None
    license: str
    license_url: str | None
    # Lingua Libre: words and phrases read one by one, not free speech
    words: bool = False


class Card(BaseModel):
    """A recording as players see it before their mark: no place."""

    id: int
    language: str
    # None for an archive recording: the speaker talks about themselves
    scene: str | None
    audio: str
    duration_s: int
    credit: Credit | None = None


def credit_of(recording: VoiceRecording, with_author: bool = True) -> Credit | None:
    source = recording.source
    if source is None:
        return None
    return Credit(
        author=(recording.credit or source.name) if with_author else None,
        license=source.license,
        license_url=LICENSE_URLS.get(source.license),
        words=source.name.startswith(LINGUA_LIBRE),
    )


class Round(BaseModel):
    # No map view from the recordings' places: with few recordings it would give them away
    cards: list[Card]


def card(recording: VoiceRecording) -> Card:
    return Card(
        id=recording.id,
        language=recording.language,
        scene=recording.scene,
        audio=audio_url(recording),
        duration_s=recording.duration_s,
        credit=credit_of(recording, with_author=False),
    )


@router.get("/round")
def play_round(
    request: Request,
    session: SessionDep,
    language: Annotated[str, Query(pattern=LANGUAGE)],
    voter: Annotated[str, Query(min_length=8, max_length=64)],
) -> Round:
    """Up to ROUND_SIZE recordings the player hasn't marked yet (nor recorded), less played
    ones more often."""
    player, user = player_of(request, session, voter)
    guesses = (
        select(func.count(VoiceGuess.id))
        .where(VoiceGuess.recording_id == VoiceRecording.id)
        .scalar_subquery()
    )
    marked = select(VoiceGuess.recording_id).where(VoiceGuess.player == player)
    query = (
        select(VoiceRecording)
        .where(
            VoiceRecording.language == language,
            VoiceRecording.status == VISIBLE,
            VoiceRecording.id.not_in(marked),
        )
        .order_by(func.random() * (1 + guesses))
        .limit(ROUND_SIZE)
    )
    if user is not None:
        query = query.where(VoiceRecording.user_id.is_distinct_from(user.id))
    recordings = session.scalars(query).all()
    return Round(cards=[card(r) for r in recordings])


class GuessIn(BaseModel):
    recording_id: int
    voter: str = Field(min_length=8, max_length=64)
    lng: float = Field(ge=-180, le=180)
    lat: float = Field(ge=-90, le=90)


class Answer(BaseModel):
    lng: float
    lat: float
    # The settlement's names, else the region's
    place_names: dict[str, str]
    region_names: dict[str, str]
    # An archive recording's file page (its title tells the dialect, so only with the answer)
    source_url: str | None = None
    # An archive recording's author and license
    credit: Credit | None = None


class Mark(BaseModel):
    lng: float
    lat: float
    distance_km: float
    points: int


class GuessOut(BaseModel):
    answer: Answer
    mark: Mark
    # The player had marked it before: this is their first mark, nothing new was counted
    repeated: bool
    # Achievements the mark brought a member (app/scores.py)
    achievements: list[str] = []


def answer_of(recording: VoiceRecording) -> Answer:
    region_names = names_of(recording.region)
    if recording.settlement is not None:
        place = {**recording.settlement.names, "en": recording.settlement.name}
        place.setdefault("uk", recording.settlement.name)
    else:
        place = region_names
    return Answer(
        lng=recording.lng,
        lat=recording.lat,
        place_names=place,
        region_names=region_names,
        source_url=recording.source.url if recording.source else None,
        credit=credit_of(recording),
    )


@router.post("/guesses")
def guess(data: GuessIn, request: Request, session: SessionDep) -> GuessOut:
    recording = session.get(VoiceRecording, data.recording_id)
    if recording is None or recording.status != VISIBLE:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown recording")
    player, user = player_of(request, session, data.voter)
    if user is not None and recording.user_id == user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "own_recording")

    earlier = session.scalar(
        select(VoiceGuess).where(
            VoiceGuess.recording_id == recording.id, VoiceGuess.player == player
        )
    )
    if earlier is not None:
        mark = Mark(
            lng=earlier.lng,
            lat=earlier.lat,
            distance_km=earlier.distance_km,
            points=earlier.points,
        )
        return GuessOut(answer=answer_of(recording), mark=mark, repeated=True)

    distance = km_between((data.lng, data.lat), (recording.lng, recording.lat))
    country = session.scalar(COUNTRY_AT, {"lng": data.lng, "lat": data.lat})
    points = points_for(distance, recording.language, country == country_of(recording.region))
    new_guess = VoiceGuess(
        recording_id=recording.id,
        player=player,
        lng=data.lng,
        lat=data.lat,
        distance_km=round(distance, 1),
        points=points,
    )
    session.add(new_guess)
    new: list[str] = []
    if user is not None:
        scores.award(session, user.id, GUESS, points, recording.language, recording.id)
        session.flush()
        new = scores.after_guess(session, user.id, recording, new_guess)
    session.commit()
    mark = Mark(lng=data.lng, lat=data.lat, distance_km=round(distance, 1), points=points)
    return GuessOut(answer=answer_of(recording), mark=mark, repeated=False, achievements=new)


class RecordingPage(BaseModel):
    card: Card
    guesses: int
    # Shown to the speaker and to players who have marked it
    answer: Answer | None
    mark: Mark | None
    mine: bool
    # Hidden by reports or an editor (only its speaker sees it then)
    hidden: bool
    # Average distance of the players' marks, once there are some
    average_km: float | None


@router.get("/recordings/{recording_id}")
def recording_page(
    recording_id: int,
    request: Request,
    session: SessionDep,
    voter: Annotated[str, Query(min_length=8, max_length=64)],
) -> RecordingPage:
    recording = session.get(VoiceRecording, recording_id)
    if recording is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown recording")
    player, user = player_of(request, session, voter)
    mine = user is not None and recording.user_id == user.id
    if recording.status != VISIBLE and not mine:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown recording")
    count, average = session.execute(
        select(func.count(VoiceGuess.id), func.avg(VoiceGuess.distance_km)).where(
            VoiceGuess.recording_id == recording.id
        )
    ).one()
    own = session.scalar(
        select(VoiceGuess).where(
            VoiceGuess.recording_id == recording.id, VoiceGuess.player == player
        )
    )
    mark = (
        Mark(lng=own.lng, lat=own.lat, distance_km=own.distance_km, points=own.points)
        if own
        else None
    )
    return RecordingPage(
        card=card(recording),
        guesses=count,
        answer=answer_of(recording) if (mine or own) else None,
        mark=mark,
        mine=mine,
        hidden=recording.status != VISIBLE,
        average_km=round(average) if average is not None and (mine or own) else None,
    )


# --- the voice of the day ---

KYIV = ZoneInfo("Europe/Kyiv")


def kyiv_today() -> date:
    return datetime.now(KYIV).date()


def pick_daily(session: Session, day: date) -> VoiceRecording | None:
    """A visible recording never the voice of the day yet, else the one longest ago; not in
    yesterday's language when another will do. Recordings of every game language take turns,
    so all players share one voice a day."""
    yesterday = session.scalar(
        select(VoiceRecording.language)
        .join(DailyVoice, DailyVoice.recording_id == VoiceRecording.id)
        .where(DailyVoice.day == day - timedelta(days=1))
    )
    last_used = (
        select(func.max(DailyVoice.day))
        .where(DailyVoice.recording_id == VoiceRecording.id, DailyVoice.day < day)
        .scalar_subquery()
    )
    order = [last_used.asc().nulls_first()]
    if yesterday:
        order.append(VoiceRecording.language == yesterday)
    return session.scalar(
        select(VoiceRecording)
        .where(VoiceRecording.status == VISIBLE)
        .order_by(*order, func.random())
        .limit(1)
    )


def daily_recording(session: Session, day: date) -> VoiceRecording | None:
    """The day's recording, picked on the first visit; a new one if it was hidden since."""
    daily = session.get(DailyVoice, day)
    if daily is not None and daily.recording.status == VISIBLE:
        return daily.recording
    recording = pick_daily(session, day)
    if recording is None:
        return None
    if daily is not None:
        daily.recording_id = recording.id
    else:
        session.add(DailyVoice(day=day, recording_id=recording.id))
    try:
        session.commit()
    except IntegrityError:
        # Another visitor picked it at the same moment
        session.rollback()
        return session.get(DailyVoice, day).recording  # type: ignore[union-attr]
    return recording


class Daily(BaseModel):
    day: date
    # "Voice of the day #12": days since the first one
    number: int
    card: Card
    # Once the player has marked it
    answer: Answer | None
    mark: Mark | None
    # The player's own recording: they can't mark it
    mine: bool
    # Players who marked it today
    players: int
    # After the player's mark: the average distance of today's marks, and the share (%) of
    # the other players today who scored less (None while nobody else played)
    average_km: float | None
    better_than: int | None


@router.get("/daily")
def daily(
    request: Request,
    session: SessionDep,
    voter: Annotated[str, Query(min_length=8, max_length=64)],
) -> Daily:
    day = kyiv_today()
    recording = daily_recording(session, day)
    if recording is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No recordings")
    player, user = player_of(request, session, voter)
    mine = user is not None and recording.user_id == user.id
    since = datetime.combine(day, day_time(), KYIV)
    today = select(VoiceGuess).where(
        VoiceGuess.recording_id == recording.id, VoiceGuess.created_at >= since
    )
    marks = session.scalars(today).all()
    own = session.scalar(
        select(VoiceGuess).where(
            VoiceGuess.recording_id == recording.id, VoiceGuess.player == player
        )
    )
    mark = average = better = None
    if own is not None:
        mark = Mark(lng=own.lng, lat=own.lat, distance_km=own.distance_km, points=own.points)
        if marks:
            average = round(sum(m.distance_km for m in marks) / len(marks))
        others = [m for m in marks if m.player != player]
        if others:
            better = round(100 * sum(m.points < own.points for m in others) / len(others))
    days = select(func.count()).select_from(DailyVoice).where(DailyVoice.day <= day)
    number = session.scalar(days) or 1
    return Daily(
        day=day,
        number=number,
        card=card(recording),
        answer=answer_of(recording) if (own or mine) else None,
        mark=mark,
        mine=mine,
        players=len(marks),
        average_km=average,
        better_than=better,
    )


class MyRecording(BaseModel):
    id: int
    language: str
    scene: str | None
    audio: str
    status: str
    corpus: bool
    guesses: int
    created_at: str


@router.get("/mine")
def my_recordings(request: Request, session: SessionDep) -> list[MyRecording]:
    member = require_member(request, session)
    guesses = (
        select(func.count(VoiceGuess.id))
        .where(VoiceGuess.recording_id == VoiceRecording.id)
        .scalar_subquery()
    )
    rows = session.execute(
        select(VoiceRecording, guesses)
        .where(VoiceRecording.user_id == member.id)
        .order_by(VoiceRecording.created_at.desc())
    ).all()
    return [
        MyRecording(
            id=r.id,
            language=r.language,
            scene=r.scene,
            audio=audio_url(r),
            status=r.status,
            corpus=r.corpus,
            guesses=n,
            created_at=r.created_at.isoformat(),
        )
        for r, n in rows
    ]


class MyGuess(BaseModel):
    """A recording the member has marked: to listen to again outside the game."""

    id: int
    language: str
    audio: str
    place_names: dict[str, str]
    distance_km: int
    points: int
    created_at: str


@router.get("/my-guesses")
def my_guesses(request: Request, session: SessionDep) -> list[MyGuess]:
    member = require_member(request, session)
    rows = session.execute(
        select(VoiceGuess, VoiceRecording)
        .join(VoiceRecording, VoiceRecording.id == VoiceGuess.recording_id)
        .where(VoiceGuess.player == f"user:{member.id}", VoiceRecording.status == VISIBLE)
        .order_by(VoiceGuess.created_at.desc(), VoiceGuess.id.desc())
    ).all()
    return [
        MyGuess(
            id=r.id,
            language=r.language,
            audio=audio_url(r),
            place_names=answer_of(r).place_names,
            distance_km=round(g.distance_km),
            points=g.points,
            created_at=g.created_at.isoformat(),
        )
        for g, r in rows
    ]


# --- reports and editors ---


class ReportIn(BaseModel):
    reason: str = Field(default="", max_length=1000)
    voter: str | None = Field(default=None, min_length=8, max_length=64)  # a guest's browser id


@router.post("/recordings/{recording_id}/report", status_code=status.HTTP_204_NO_CONTENT)
def report_recording(
    recording_id: int, data: ReportIn, request: Request, session: SessionDep
) -> None:
    """Report a recording (someone else's voice, a name, abuse ...). Reporting twice changes
    nothing; HIDE_AFTER members' reports hide it until an editor decides."""
    check_limit("recording_report", request, REPORT_LIMIT)
    recording = session.get(VoiceRecording, recording_id)
    if recording is None or recording.status != VISIBLE:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown recording")
    member = current_user(request, session)
    if member is None and not data.voter:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "voter")
    if member is not None and member.id == recording.user_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "own_recording")
    reporter = voter_hash(f"user:{member.id}" if member else data.voter)
    exists = session.scalar(
        select(RecordingReport.id).where(
            RecordingReport.recording_id == recording.id, RecordingReport.reporter == reporter
        )
    )
    if exists is not None:
        return
    session.add(
        RecordingReport(
            recording_id=recording.id,
            reporter=reporter,
            member=member is not None,
            reason=data.reason.strip(),
        )
    )
    session.flush()
    members = session.scalar(
        select(func.count()).where(
            RecordingReport.recording_id == recording.id,
            RecordingReport.member,
            ~RecordingReport.resolved,
        )
    )
    if members >= HIDE_AFTER:
        recording.status = HIDDEN
        recording.hidden_by = "reports"
    session.commit()


class ReportOut(BaseModel):
    reason: str
    member: bool
    created_at: datetime


class EditorRecording(BaseModel):
    id: int
    language: str
    scene: str | None
    audio: str
    duration_s: int
    author: str
    place_names: dict[str, str]
    created_at: datetime
    hidden: bool
    hidden_by: str | None
    reports: list[ReportOut]


@editor_router.get("/recordings")
def editor_recordings(session: SessionDep) -> list[EditorRecording]:
    """Recordings with open reports or hidden, the newest first."""
    open_reports: dict[int, list[RecordingReport]] = {}
    for report in session.scalars(
        select(RecordingReport)
        .where(~RecordingReport.resolved)
        .order_by(RecordingReport.created_at)
    ):
        open_reports.setdefault(report.recording_id, []).append(report)
    rows = session.execute(
        select(VoiceRecording, User.name)
        .outerjoin(User, User.id == VoiceRecording.user_id)
        .where((VoiceRecording.status == HIDDEN) | VoiceRecording.id.in_(open_reports))
        .order_by(VoiceRecording.created_at.desc())
        .limit(EDITOR_LIMIT)
    ).all()
    return [
        EditorRecording(
            id=recording.id,
            language=recording.language,
            scene=recording.scene,
            audio=audio_url(recording),
            duration_s=recording.duration_s,
            author=name or recording.credit or "",
            place_names=answer_of(recording).place_names,
            created_at=recording.created_at,
            hidden=recording.status == HIDDEN,
            hidden_by=recording.hidden_by,
            reports=[
                ReportOut(reason=r.reason, member=r.member, created_at=r.created_at)
                for r in open_reports.get(recording.id, [])
            ],
        )
        for recording, name in rows
    ]


def any_recording(session: Session, recording_id: int) -> VoiceRecording:
    recording = session.get(VoiceRecording, recording_id)
    if recording is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown recording")
    return recording


def set_visibility(session: Session, recording: VoiceRecording, hidden: bool) -> None:
    recording.status = HIDDEN if hidden else VISIBLE
    recording.hidden_by = "editor" if hidden else None
    # A decision answers the reports so far
    for report in session.scalars(
        select(RecordingReport).where(
            RecordingReport.recording_id == recording.id, ~RecordingReport.resolved
        )
    ):
        report.resolved = True


@editor_router.post("/recordings/{recording_id}/hide", status_code=status.HTTP_204_NO_CONTENT)
def editor_hide(recording_id: int, session: SessionDep) -> None:
    set_visibility(session, any_recording(session, recording_id), True)
    session.commit()


@editor_router.post("/recordings/{recording_id}/restore", status_code=status.HTTP_204_NO_CONTENT)
def editor_restore(recording_id: int, session: SessionDep) -> None:
    set_visibility(session, any_recording(session, recording_id), False)
    session.commit()


@editor_router.delete("/recordings/{recording_id}", status_code=status.HTTP_204_NO_CONTENT)
def editor_delete(recording_id: int, session: SessionDep) -> None:
    recording = any_recording(session, recording_id)
    delete_audio(recording)
    scores.recording_deleted(session, recording)
    session.delete(recording)
    session.commit()
