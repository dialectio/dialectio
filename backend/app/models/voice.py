"""The "Where is this voice from?" game: members record how they describe a picture, players
guess on the map where the speaker is from, and points are kept in a ledger.

See docs/voice-game.md.
"""

from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base
from app.models.lexicon import Region, Source
from app.models.places import Settlement

# The languages the game is played in: the interface languages
VOICE_LANGUAGES = ("ukr", "eng", "pol", "deu", "spa", "fra")
# Sources of archive recordings joined from a Lingua Libre speaker's words start with this
LINGUA_LIBRE = "Lingua Libre"

# Kinds of score events
GUESS = "guess"
RECORDING = "recording"
RECORDING_BONUS = "recording_bonus"
CHECK = "check"
WORD = "word"
ACHIEVEMENT = "achievement"


class VoiceRecording(Base):
    """A member describing a scene in their own words, and where they are from; or a passage of
    an openly licensed archive recording (Wikitongues on Wikimedia Commons, app/importers/
    voice_archive.py) with its source, without a member or a scene."""

    __tablename__ = "voice_recording"
    __table_args__ = (
        CheckConstraint("(user_id IS NULL) <> (source_id IS NULL)", name="member_or_source"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    # Deleting the account deletes the member's recordings (the files go with them)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("app_user.id", ondelete="CASCADE"), index=True
    )
    # An archive recording: the file it is cut from (name, url, license) and whom to credit
    source_id: Mapped[int | None] = mapped_column(ForeignKey("source.id"))
    credit: Mapped[str | None] = mapped_column(String(300))
    # One of VOICE_LANGUAGES
    language: Mapped[str] = mapped_column(String(3), index=True)
    # The picture they describe: frontend/public/scenes/<scene>.svg (none in archive recordings)
    scene: Mapped[str | None] = mapped_column(String(40))
    # Where the speaker is from: a settlement, else only its oblast or country
    settlement_id: Mapped[int | None] = mapped_column(
        ForeignKey("settlement.id", ondelete="SET NULL")
    )
    region_id: Mapped[int] = mapped_column(ForeignKey("region.id"))
    # The answer of the game: the settlement, else the region's seat
    lng: Mapped[float] = mapped_column(Float)
    lat: Mapped[float] = mapped_column(Float)
    # Path under MEDIA_DIR
    audio: Mapped[str] = mapped_column(String(200))
    duration_s: Mapped[int] = mapped_column(Integer)
    # visible, or hidden (by reports or an editor)
    status: Mapped[str] = mapped_column(String(10), default="visible", server_default="visible")
    # Who hid it: "editor" or "reports"
    hidden_by: Mapped[str | None] = mapped_column(String(30))
    # The speaker allows the recording in the open corpus (CC BY 4.0)
    corpus: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    settlement: Mapped[Settlement | None] = relationship()
    region: Mapped[Region] = relationship()
    source: Mapped[Source | None] = relationship()


class RecordingReport(Base):
    """A report of a recording (someone else's voice, a name or address, abuse ...), hashed like
    votes. HIDE_AFTER members' reports hide it until an editor decides."""

    __tablename__ = "recording_report"
    __table_args__ = (UniqueConstraint("recording_id", "reporter"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    recording_id: Mapped[int] = mapped_column(
        ForeignKey("voice_recording.id", ondelete="CASCADE"), index=True
    )
    reporter: Mapped[str] = mapped_column(String(64))
    member: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    reason: Mapped[str] = mapped_column(Text, default="", server_default="")
    resolved: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class VoiceGuess(Base):
    """A player's mark on the map for a recording: only the first one counts."""

    __tablename__ = "voice_guess"
    __table_args__ = (UniqueConstraint("recording_id", "player"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    recording_id: Mapped[int] = mapped_column(
        ForeignKey("voice_recording.id", ondelete="CASCADE"), index=True
    )
    # "user:<id>" for a member, else a hash of the guest's browser id
    player: Mapped[str] = mapped_column(String(64), index=True)
    lng: Mapped[float] = mapped_column(Float)
    lat: Mapped[float] = mapped_column(Float)
    distance_km: Mapped[float] = mapped_column(Float)
    points: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class DailyVoice(Base):
    """The voice of the day: one recording for every player, picked on the day's first visit
    (Kyiv time). Its first mark counts like any other: a player who marked it before sees it
    as already played."""

    __tablename__ = "daily_voice"

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    recording_id: Mapped[int] = mapped_column(
        ForeignKey("voice_recording.id", ondelete="CASCADE"), index=True
    )

    recording: Mapped[VoiceRecording] = relationship()


class ScoreEvent(Base):
    """Points a member earned: the leaderboard sums these."""

    __tablename__ = "score_event"
    __table_args__ = (CheckConstraint("points <> 0", name="points"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("app_user.id", ondelete="CASCADE"), index=True)
    # GUESS, RECORDING, RECORDING_BONUS, CHECK, WORD, ACHIEVEMENT
    kind: Mapped[str] = mapped_column(String(20))
    # The game's language, when there is one (the leaderboard by language)
    language: Mapped[str | None] = mapped_column(String(3))
    points: Mapped[int] = mapped_column(Integer)
    # What it was for: a recording, a form ...
    ref_id: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )


class Achievement(Base):
    """A badge a member earned in the games (codes in app/scores.py), once each."""

    __tablename__ = "achievement"
    __table_args__ = (UniqueConstraint("user_id", "code"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("app_user.id", ondelete="CASCADE"), index=True)
    code: Mapped[str] = mapped_column(String(30))
    earned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
