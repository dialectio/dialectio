"""Points and achievements of the games (docs/voice-game.md, "Інші бали").

Points are rows of `score_event`; the leaderboard sums them. Only members collect points.

- a mark in "Where is this voice from?": the mark's points (app/api/voice.py);
- the speaker: +1 for each member's mark within CLOSE_KM (on the language's scale) of their
  recording, at most CLOSE_MAX per recording, and +WEEK_POINTS once the recording has been in
  the game for a week without being hidden; deleting a recording takes its points back;
- "Check the words": +CHECK_POINTS for a right control answer;
- an added word: +WORD_POINTS once it is approved or the community makes it a public draft;
- an achievement: +ACHIEVEMENT_POINTS, once each.
"""

from sqlalchemy import delete, exists, func, select, text
from sqlalchemy.orm import Session

from app.models import Achievement, Form, ScoreEvent, VoiceGuess, VoiceRecording
from app.models.voice import ACHIEVEMENT, CHECK, RECORDING, RECORDING_BONUS, WORD

CLOSE_POINTS, CLOSE_MAX = 1, 50
WEEK_POINTS = 20
CHECK_POINTS = 1
WORD_POINTS = 10
ACHIEVEMENT_POINTS = 10

# A mark's points tell how close it was on the language's scale (the country bonus is 10, so
# it never lifts a mark into the next step): ≥ 100 within 50 km, ≥ 75 within 100, ≥ 50 within 250
BULLSEYE_POINTS = 100
CLOSE_GUESS_POINTS = 75
GOOD_GUESS_POINTS = 50

# Achievements
FIRST_RECORDING = "first_recording"
FIRST_FROM_REGION = "first_from_region"  # the first recording from its oblast / country
FIVE_RECORDINGS = "five_recordings"  # 5 recordings in one language
BULLSEYE = "bullseye"  # a mark within 50 km
STREAK = "streak"  # STREAK_LENGTH marks in a row within 250 km
REGION_EXPERT = "region_expert"  # REGION_EXPERT_MARKS marks within 100 km in one region
ACHIEVEMENTS = (FIRST_RECORDING, FIRST_FROM_REGION, FIVE_RECORDINGS, BULLSEYE, STREAK,
                REGION_EXPERT)
STREAK_LENGTH = 10
REGION_EXPERT_MARKS = 10


def award(
    session: Session,
    user_id: int,
    kind: str,
    points: int,
    language: str | None = None,
    ref_id: int | None = None,
) -> None:
    if points:
        session.add(
            ScoreEvent(user_id=user_id, kind=kind, language=language, points=points, ref_id=ref_id)
        )


def awarded(session: Session, user_id: int, kind: str, ref_id: int) -> bool:
    return bool(
        session.scalar(
            select(
                exists().where(
                    ScoreEvent.user_id == user_id,
                    ScoreEvent.kind == kind,
                    ScoreEvent.ref_id == ref_id,
                )
            )
        )
    )


def root(code: str) -> str:
    """The language of a variety code: ukr-hutsul → ukr."""
    return code.split("-", 1)[0]


# --- the other games ---


def check_answer(session: Session, user_id: int, language: str, correct: bool) -> None:
    if correct:
        award(session, user_id, CHECK, CHECK_POINTS, root(language))


def word_accepted(session: Session, form: Form) -> None:
    """The member who added the word gets its points, once (approval after the community's
    promotion counts no more)."""
    if form.contributor_id is None or awarded(session, form.contributor_id, WORD, form.id):
        return
    award(session, form.contributor_id, WORD, WORD_POINTS, root(form.variety.code), form.id)


# --- the voice game ---


def grant(session: Session, user_id: int, code: str, language: str | None = None) -> bool:
    """The achievement and its points, unless the member has it."""
    if session.scalar(
        select(exists().where(Achievement.user_id == user_id, Achievement.code == code))
    ):
        return False
    session.add(Achievement(user_id=user_id, code=code))
    award(session, user_id, ACHIEVEMENT, ACHIEVEMENT_POINTS, language)
    return True


def after_recording(session: Session, recording: VoiceRecording) -> list[str]:
    """Achievements for a new recording (flushed): the new ones."""
    user_id, language = recording.user_id, recording.language
    new = []
    if grant(session, user_id, FIRST_RECORDING, language):
        new.append(FIRST_RECORDING)
    others_here = session.scalar(
        select(
            exists().where(
                VoiceRecording.region_id == recording.region_id,
                VoiceRecording.id != recording.id,
            )
        )
    )
    if not others_here and grant(session, user_id, FIRST_FROM_REGION, language):
        new.append(FIRST_FROM_REGION)
    in_language = session.scalar(
        select(func.count()).where(
            VoiceRecording.user_id == user_id, VoiceRecording.language == language
        )
    )
    if in_language >= 5 and grant(session, user_id, FIVE_RECORDINGS, language):
        new.append(FIVE_RECORDINGS)
    return new


def after_guess(
    session: Session, user_id: int, recording: VoiceRecording, guess: VoiceGuess
) -> list[str]:
    """A member's new mark (flushed): the speaker's points for a close mark, and the player's
    new achievements."""
    language = recording.language
    # Archive recordings have no member to get the speaker's points
    if recording.user_id is not None and guess.points >= CLOSE_GUESS_POINTS:
        given = session.scalar(
            select(func.count()).where(
                ScoreEvent.kind == RECORDING_BONUS, ScoreEvent.ref_id == recording.id
            )
        )
        if given < CLOSE_MAX:
            award(session, recording.user_id, RECORDING_BONUS, CLOSE_POINTS, language,
                  recording.id)

    player = f"user:{user_id}"
    new = []
    if guess.points >= BULLSEYE_POINTS and grant(session, user_id, BULLSEYE, language):
        new.append(BULLSEYE)
    last = session.scalars(
        select(VoiceGuess.points)
        .where(VoiceGuess.player == player)
        .order_by(VoiceGuess.created_at.desc(), VoiceGuess.id.desc())
        .limit(STREAK_LENGTH)
    ).all()
    if (
        len(last) == STREAK_LENGTH
        and all(p >= GOOD_GUESS_POINTS for p in last)
        and grant(session, user_id, STREAK, language)
    ):
        new.append(STREAK)
    if guess.points >= CLOSE_GUESS_POINTS:
        close_here = session.scalar(
            select(func.count())
            .select_from(VoiceGuess)
            .join(VoiceRecording, VoiceRecording.id == VoiceGuess.recording_id)
            .where(
                VoiceGuess.player == player,
                VoiceGuess.points >= CLOSE_GUESS_POINTS,
                VoiceRecording.region_id == recording.region_id,
            )
        )
        if close_here >= REGION_EXPERT_MARKS and grant(session, user_id, REGION_EXPERT, language):
            new.append(REGION_EXPERT)
    return new


def recording_deleted(session: Session, recording: VoiceRecording) -> None:
    """A deleted recording's points go with it (no points for recording and deleting)."""
    session.execute(
        delete(ScoreEvent).where(
            ScoreEvent.kind.in_((RECORDING, RECORDING_BONUS)), ScoreEvent.ref_id == recording.id
        )
    )


# Recordings a week in the game and still shown earn their points (run before reading scores)
SETTLE_WEEKS = text(
    f"""
    INSERT INTO score_event (user_id, kind, language, points, ref_id)
    SELECT r.user_id, '{RECORDING}', r.language, {WEEK_POINTS}, r.id
    FROM voice_recording r
    WHERE r.status = 'visible' AND r.user_id IS NOT NULL
      AND r.created_at < now() - interval '7 days'
      AND NOT EXISTS (
        SELECT 1 FROM score_event e WHERE e.kind = '{RECORDING}' AND e.ref_id = r.id
      )
    """
)


def settle(session: Session) -> None:
    session.execute(SETTLE_WEEKS)
    session.commit()
