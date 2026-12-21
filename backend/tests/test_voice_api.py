"""The "Where is this voice from?" game: recording, rounds, marks and points."""

import uuid
from collections.abc import Iterator
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.api import accounts, voice
from app.api.voice import points_for
from app.config import MEDIA_DIR
from app.db.session import SessionLocal
from app.main import app
from app.models import DailyVoice, ScoreEvent, User, VoiceRecording
from tests.test_lexicon_api import pytestmark  # noqa: F401  (skip without data)

AUDIO = b"\x1aE\xdf\xa3fake-webm"
KYIV = (30.52, 50.45)
LVIV = (24.03, 49.84)


@pytest.fixture(autouse=True)
def setup() -> Iterator[None]:
    voice._recent.clear()
    yield
    with SessionLocal() as session:
        for recording in session.scalars(
            select(VoiceRecording).join(User).where(User.email.like("test-%@example.org"))
        ):
            (MEDIA_DIR / recording.audio).unlink(missing_ok=True)
        session.execute(delete(User).where(User.email.like("test-%@example.org")))
        session.commit()


def new_member() -> TestClient:
    accounts._attempts.clear()
    browser = TestClient(app)
    response = browser.post(
        "/api/auth/register",
        json={
            "email": f"test-{uuid.uuid4().hex[:10]}@example.org",
            "password": "secret123",
            "name": "Мовець",
        },
    )
    assert response.status_code == 201
    return browser


def settlement(client: TestClient, q: str) -> int:
    return client.get("/api/settlements", params={"q": q}).json()[0]["id"]


def record(member: TestClient, **fields: str) -> int:
    data = {
        "language": "ukr",
        "scene": "football",
        "duration_s": "30",
        "consent": "true",
        "adult": "true",
        **fields,
    }
    response = member.post(
        "/api/voice/recordings",
        data=data,
        files={"audio": ("voice.webm", AUDIO, "audio/webm")},
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def test_points_come_in_steps_stretched_by_the_language() -> None:
    assert points_for(30, "ukr", True) == 110
    assert points_for(120, "ukr", False) == 50
    assert points_for(1200, "ukr", False) == 0
    # 300 km in the US is judged like ~86 km in Ukraine
    assert points_for(300, "eng", False) == 75


def test_a_player_marks_a_recording_once_and_learns_the_answer() -> None:
    speaker = new_member()
    recording_id = record(speaker, settlement_id=str(settlement(speaker, "Львів")))
    voter = "guest-browser-voice-1"

    # Before the mark: no place in the round nor on the recording's page
    # A round is 5 random recordings of the language (archive ones too): ask until it comes
    for _ in range(50):
        round_ = (
            TestClient(app)
            .get("/api/voice/round", params={"language": "ukr", "voter": voter})
            .json()
        )
        if recording_id in [c["id"] for c in round_["cards"]]:
            break
    assert recording_id in [c["id"] for c in round_["cards"]]
    assert "lng" not in round_["cards"][0]
    page = (
        TestClient(app).get(f"/api/voice/recordings/{recording_id}", params={"voter": voter}).json()
    )
    assert page["answer"] is None

    # A mark in Kyiv: ~470 km, right country
    guess = {"recording_id": recording_id, "voter": voter, "lng": KYIV[0], "lat": KYIV[1]}
    result = TestClient(app).post("/api/voice/guesses", json=guess).json()
    assert 400 < result["mark"]["distance_km"] < 500
    assert result["mark"]["points"] == 25 + 10
    assert result["answer"]["place_names"]["uk"] == "Львів"
    assert not result["repeated"]

    # A second mark changes nothing, and the recording leaves the player's rounds
    again = {**guess, "lng": LVIV[0], "lat": LVIV[1]}
    result = TestClient(app).post("/api/voice/guesses", json=again).json()
    assert result["repeated"] and result["mark"]["points"] == 35
    round_ = (
        TestClient(app).get("/api/voice/round", params={"language": "ukr", "voter": voter}).json()
    )
    assert recording_id not in [c["id"] for c in round_["cards"]]


def test_members_collect_points_and_never_guess_their_own_recordings() -> None:
    speaker = new_member()
    recording_id = record(speaker, region="UA-46")  # only the oblast: its seat, Lviv

    own = {"recording_id": recording_id, "voter": "speaker-browser", "lng": 24.0, "lat": 49.8}
    assert speaker.post("/api/voice/guesses", json=own).status_code == 403
    round_ = speaker.get("/api/voice/round", params={"language": "ukr", "voter": "x" * 8})
    assert recording_id not in [c["id"] for c in round_.json()["cards"]]

    player = new_member()
    result = player.post("/api/voice/guesses", json={**own, "voter": "player-browser"}).json()
    assert result["mark"]["points"] == 110
    assert result["answer"]["place_names"]["uk"] == "Львівська область"
    # 110 for the mark and 10 for the "bullseye" achievement (within 50 km)
    assert result["achievements"] == ["bullseye"]
    score = player.get("/api/scores/mine").json()
    assert score["total"] == 120 and score["by_language"] == {"ukr": 120}
    assert [a["code"] for a in score["achievements"]] == ["bullseye"]
    with SessionLocal() as session:
        assert session.scalar(select(ScoreEvent.points).where(ScoreEvent.ref_id == recording_id))

    page = speaker.get(f"/api/voice/recordings/{recording_id}", params={"voter": "x" * 8}).json()
    assert page["mine"] and page["guesses"] == 1 and page["answer"] is not None

    # The player finds the recording again in their profile, with the place and their result
    guesses = player.get("/api/voice/my-guesses").json()
    assert [(g["id"], g["points"], g["place_names"]["uk"]) for g in guesses] == [
        (recording_id, 110, "Львівська область")
    ]
    assert speaker.get("/api/voice/my-guesses").json() == []
    assert TestClient(app).get("/api/voice/my-guesses").status_code == 401


def test_recording_needs_a_member_consent_and_a_place() -> None:
    guest = TestClient(app)
    response = guest.post(
        "/api/voice/recordings",
        data={
            "language": "ukr",
            "scene": "football",
            "duration_s": "30",
            "consent": "true",
            "adult": "true",
            "region": "UA-46",
        },
        files={"audio": ("voice.webm", AUDIO, "audio/webm")},
    )
    assert response.status_code == 401

    member = new_member()
    base = {"language": "ukr", "scene": "football", "duration_s": "30", "consent": "true"}
    files = {"audio": ("voice.webm", AUDIO, "audio/webm")}
    no_age = member.post(
        "/api/voice/recordings", data={**base, "adult": "false", "region": "UA-46"}, files=files
    )
    assert no_age.status_code == 422
    nowhere = member.post("/api/voice/recordings", data={**base, "adult": "true"}, files=files)
    assert nowhere.status_code == 422


def test_deleting_a_recording_or_the_account_deletes_the_file() -> None:
    speaker = new_member()
    first = record(speaker, region="UA-46")
    second = record(speaker, region="UA-46", scene="market")
    with SessionLocal() as session:
        files = [MEDIA_DIR / session.get(VoiceRecording, i).audio for i in (first, second)]
    assert all(f.exists() for f in files)

    assert speaker.delete(f"/api/voice/recordings/{first}").status_code == 204
    assert not files[0].exists()
    assert [r["id"] for r in speaker.get("/api/voice/mine").json()] == [second]

    assert speaker.delete("/api/auth/me").status_code == 204
    assert not files[1].exists()
    with SessionLocal() as session:
        assert session.get(VoiceRecording, second) is None


TOKEN = "test-token"


def test_three_members_reports_hide_a_recording_until_an_editor_decides(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.config import settings

    monkeypatch.setattr(settings, "editor_token", TOKEN)
    speaker = new_member()
    recording_id = record(speaker, settlement_id=str(settlement(speaker, "Львів")))
    # The speaker can't report their own; a guest's report only reaches the editors
    assert speaker.post(f"/api/voice/recordings/{recording_id}/report", json={}).status_code == 403
    guest = TestClient(app)
    response = guest.post(
        f"/api/voice/recordings/{recording_id}/report",
        json={"voter": "guest-browser-1", "reason": "чужий голос"},
    )
    assert response.status_code == 204
    for _ in range(3):
        reporter = new_member()
        reporter.post(f"/api/voice/recordings/{recording_id}/report", json={})
        reporter.post(f"/api/voice/recordings/{recording_id}/report", json={})  # counts once
    # Hidden: out of rounds and its page, except for the speaker
    assert guest.get(
        f"/api/voice/recordings/{recording_id}", params={"voter": "guest-browser-2"}
    ).status_code == 404
    assert speaker.get(
        f"/api/voice/recordings/{recording_id}", params={"voter": "speaker-browser"}
    ).status_code == 200
    assert [r["status"] for r in speaker.get("/api/voice/mine").json()] == ["hidden"]

    editor = {"X-Editor-Token": TOKEN}
    listed = guest.get("/api/editor/voice/recordings", headers=editor).json()
    mine = next(r for r in listed if r["id"] == recording_id)
    assert mine["hidden"] and mine["hidden_by"] == "reports" and len(mine["reports"]) == 4
    restore = guest.post(f"/api/editor/voice/recordings/{recording_id}/restore", headers=editor)
    assert restore.status_code == 204
    assert all(r["id"] != recording_id for r in guest.get(
        "/api/editor/voice/recordings", headers=editor
    ).json())
    assert guest.get(
        f"/api/voice/recordings/{recording_id}", params={"voter": "guest-browser-2"}
    ).status_code == 200
    # An editor deletes it with its file
    with SessionLocal() as session:
        audio = session.get(VoiceRecording, recording_id).audio
    assert (MEDIA_DIR / audio).exists()
    guest.delete(f"/api/editor/voice/recordings/{recording_id}", headers=editor)
    assert not (MEDIA_DIR / audio).exists()


def test_members_discuss_a_recording_and_the_speaker_has_a_badge() -> None:
    speaker = new_member()
    recording_id = record(speaker, region="UA-26")
    path = f"/api/voice/recordings/{recording_id}"
    guest = TestClient(app)
    empty = guest.get(f"{path}/discussion").json()
    assert empty == {"card": None, "comments": [], "can_moderate": False}
    assert guest.post(f"{path}/comments", json={"body": "Гуцульщина?"}).status_code == 401

    player = new_member()
    response = player.post(f"{path}/comments", json={"body": "Гуцульщина?"})
    assert response.status_code == 201
    question = response.json()["comments"][0]
    answer = speaker.post(f"{path}/comments", json={"body": "Так!", "reply_to": question["id"]})
    comments = answer.json()["comments"]
    assert [c["badge"] for c in comments] == [None, "speaker"]
    assert comments[1]["reply_to"]["text"] == "Гуцульщина?"
    edited = player.patch(f"/api/comments/{question['id']}", json={"body": "Карпати?"})
    assert edited.status_code == 200 and edited.json()["card"] is None
    # Deleting the recording deletes its discussion
    speaker.delete(path)
    assert guest.get(f"{path}/discussion").status_code == 404


def test_archive_recordings_are_credited_and_earn_no_speaker_points() -> None:
    from app import scores
    from app.models import Settlement, Source

    player = new_member()
    with SessionLocal() as session:
        lviv = session.get(Settlement, settlement(player, "Львів"))
        source = Source(
            name=f"Wikitongues: test-{uuid.uuid4().hex[:8]}.webm",
            url="https://commons.wikimedia.org/wiki/File:Test.webm",
            license="CC BY-SA 4.0",
        )
        recording = VoiceRecording(
            source=source,
            credit="Wikitongues, Test Speaker",
            language="ukr",
            settlement=lviv,
            region=lviv.region,
            lng=LVIV[0],
            lat=LVIV[1],
            audio="voice/archive-test.m4a",
            duration_s=40,
        )
        session.add(recording)
        session.commit()
        recording_id, source_id = recording.id, source.id
    try:
        voter = uuid.uuid4().hex
        page = player.get(f"/api/voice/recordings/{recording_id}", params={"voter": voter}).json()
        assert page["card"]["scene"] is None
        assert page["card"]["credit"] == {
            "author": None,
            "license": "CC BY-SA 4.0",
            "license_url": "https://creativecommons.org/licenses/by-sa/4.0/",
            "words": False,
        }
        assert page["answer"] is None
        response = player.post(
            "/api/voice/guesses",
            json={"recording_id": recording_id, "voter": voter, "lng": LVIV[0], "lat": LVIV[1]},
        )
        assert response.status_code == 200, response.text
        result = response.json()
        assert result["mark"]["points"] == 110
        assert result["answer"]["source_url"].startswith("https://commons.wikimedia.org/")
        # The author only with the answer: a name may give the place away
        assert result["answer"]["credit"]["author"] == "Wikitongues, Test Speaker"
        with SessionLocal() as session:
            assert not session.scalars(
                select(ScoreEvent).where(ScoreEvent.ref_id == recording_id,
                                         ScoreEvent.kind != "guess")
            ).all()
            scores.settle(session)  # no member to credit: nothing to insert, no error
    finally:
        with SessionLocal() as session:
            session.execute(delete(VoiceRecording).where(VoiceRecording.id == recording_id))
            session.execute(delete(Source).where(Source.id == source_id))
            session.commit()


def test_lingua_libre_recordings_are_marked_as_words() -> None:
    from app.api.voice import credit_of
    from app.models import LINGUA_LIBRE, Source

    source = Source(name=f"{LINGUA_LIBRE}: Speaker", url="https://commons.wikimedia.org/",
                    license="CC0")
    credit = credit_of(VoiceRecording(source=source, credit="Speaker"))
    assert credit is not None and credit.words and credit.author == "Speaker"


TEST_DAY = date(2001, 1, 1)


@pytest.fixture
def test_day(monkeypatch: pytest.MonkeyPatch) -> Iterator[date]:
    """The voice of the day on a day of its own, cleared afterwards."""
    monkeypatch.setattr(voice, "kyiv_today", lambda: TEST_DAY)
    yield TEST_DAY
    with SessionLocal() as session:
        session.execute(delete(DailyVoice).where(DailyVoice.day == TEST_DAY))
        session.commit()


def make_daily(day: date, recording_id: int) -> None:
    with SessionLocal() as session:
        session.merge(DailyVoice(day=day, recording_id=recording_id))
        session.commit()


def test_the_voice_of_the_day_is_one_for_all_and_compares_the_players(test_day: date) -> None:
    speaker = new_member()
    recording_id = record(speaker, settlement_id=str(settlement(speaker, "Львів")))
    make_daily(test_day, recording_id)

    first = TestClient(app).get("/api/voice/daily", params={"voter": "daily-guest-1"}).json()
    assert first["card"]["id"] == recording_id
    assert first["answer"] is None and first["mark"] is None
    assert first["number"] == 1 and first["players"] == 0

    near = {"recording_id": recording_id, "voter": "daily-guest-1", "lng": LVIV[0], "lat": LVIV[1]}
    far = {**near, "voter": "daily-guest-2", "lng": KYIV[0], "lat": KYIV[1]}
    TestClient(app).post("/api/voice/guesses", json=near)
    TestClient(app).post("/api/voice/guesses", json=far)

    best = TestClient(app).get("/api/voice/daily", params={"voter": "daily-guest-1"}).json()
    assert best["answer"]["place_names"]["uk"] == "Львів"
    assert best["mark"]["points"] == 110
    assert best["players"] == 2 and best["better_than"] == 100
    worst = TestClient(app).get("/api/voice/daily", params={"voter": "daily-guest-2"}).json()
    assert worst["better_than"] == 0

    # The speaker sees their own recording with its answer, without a mark
    own = speaker.get("/api/voice/daily", params={"voter": "speaker-daily"}).json()
    assert own["mine"] and own["answer"] is not None and own["mark"] is None


def test_a_hidden_voice_of_the_day_gives_way_to_another(test_day: date) -> None:
    speaker = new_member()
    recording_id = record(speaker, region="UA-46")
    make_daily(test_day, recording_id)
    with SessionLocal() as session:
        session.get(VoiceRecording, recording_id).status = "hidden"  # type: ignore[union-attr]
        session.commit()

    picked = TestClient(app).get("/api/voice/daily", params={"voter": "daily-guest-3"}).json()
    assert picked["card"]["id"] != recording_id
    # Picked once: every visitor gets the same one that day
    again = TestClient(app).get("/api/voice/daily", params={"voter": "daily-guest-4"}).json()
    assert again["card"]["id"] == picked["card"]["id"]
