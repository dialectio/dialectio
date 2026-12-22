"""The game "A word is missing": proposing, voting, reports, the winner."""

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select, update

from app.api import accounts, coin, feedback
from app.config import settings
from app.db.session import SessionLocal
from app.main import app
from app.models import FINISHED, CoinedWord, CoinRound, CoinVote, User
from tests.test_lexicon_api import pytestmark  # noqa: F401  (skip without data)

EDITOR = {"X-Editor-Token": "test-token"}


@pytest.fixture(autouse=True)
def round_id(monkeypatch: pytest.MonkeyPatch) -> Iterator[int]:
    """A test round, the newest one going on; small numbers move it to the next stage."""
    monkeypatch.setattr(settings, "editor_token", "test-token")
    monkeypatch.setattr(coin, "MIN_WORDS", 2)
    monkeypatch.setattr(coin, "MIN_VOTES", 3)
    feedback._recent.clear()
    with SessionLocal() as session:
        round_ = CoinRound(
            slug=f"test-{uuid.uuid4().hex[:8]}",
            situation="Тестова ситуація",
            foreign_words=[],
            examples=[{"word": "приклад", "explanation": "для початку"}],
            proposals_until=datetime.now(UTC) + timedelta(days=7),
        )
        session.add(round_)
        session.commit()
        id_ = round_.id
    yield id_
    with SessionLocal() as session:
        session.execute(delete(CoinRound).where(CoinRound.slug.like("test-%")))
        session.execute(delete(User).where(User.email.like("test-%@example.org")))
        session.commit()


def new_member(name: str = "Мовець", verified: bool = True) -> TestClient:
    accounts._attempts.clear()
    browser = TestClient(app)
    email = f"test-{uuid.uuid4().hex[:10]}@example.org"
    response = browser.post(
        "/api/auth/register", json={"email": email, "password": "secret123", "name": name}
    )
    assert response.status_code == 201
    if verified:
        with SessionLocal() as session:
            session.execute(
                update(User).where(User.email == email).values(email_verified_at=func.now())
            )
            session.commit()
    return browser


def propose(member: TestClient, round_id: int, word: str, **fields: object):
    data = {"round_id": round_id, "word": word, "explanation": "смішне слово", **fields}
    return member.post("/api/coin/words", json=data)


def word_id(data: dict, word: str) -> int:
    return next(w["id"] for w in data["words"] if w["word"] == word)


def winner_ids(browser: TestClient) -> list[int]:
    return [w["id"] for w in browser.get("/api/coin/winners").json()]


def end_stage(round_id: int) -> None:
    past = datetime.now(UTC) - timedelta(minutes=1)
    with SessionLocal() as session:
        round_ = session.get(CoinRound, round_id)
        round_.proposals_until = past
        if round_.voting_until:
            round_.voting_until = past
        session.commit()


def test_members_propose_new_words_only(round_id: int) -> None:
    guest = TestClient(app)
    assert guest.get("/api/coin/current").json()["id"] == round_id
    assert propose(guest, round_id, "тестослово").status_code == 401
    assert propose(new_member(verified=False), round_id, "тестослово").json()["detail"] == (
        "email_not_verified"
    )

    olena = new_member("Олена")
    data = propose(olena, round_id, "  Тестослово ").json()
    (word,) = data["words"]
    assert (word["word"], word["author"], word["mine"]) == ("тестослово", "Олена", True)
    assert word["votes"] is None and data["words_left"] == 2 and data["words_needed"] == 1

    for bad, reason in [
        ("два слова", "bad_word"),
        ("word", "bad_word"),
        ("ы", "bad_word"),
        ("картопля", "known_word"),
        ("гудимець", "known_word"),  # only in Hrinchenko's dictionary or a dialect
        ("тестослово", "taken"),
    ]:
        assert propose(olena, round_id, bad).json()["detail"] == reason, bad
    link = propose(olena, round_id, "тестолінк", explanation="дивись https://spam.example")
    assert link.json()["detail"] == "bad_explanation"

    # Three words each; one's own can be taken back, somebody else's can't
    assert propose(olena, round_id, "тестослівце").is_success
    assert propose(olena, round_id, "тестосум").is_success
    assert propose(olena, round_id, "тестодім").json()["detail"] == "too_many_words"
    path = f"/api/coin/words/{word['id']}"
    assert new_member().delete(path).status_code == 404
    assert olena.delete(path).json()["words_left"] == 1


def test_a_round_runs_from_words_to_a_winner_on_the_map(round_id: int) -> None:
    author = new_member("Авторка")
    place = author.get("/api/settlements", params={"q": "Полтава"}).json()[0]
    data = propose(author, round_id, "тестогоре", settlement_id=place["id"]).json()
    best = word_id(data, "тестогоре")
    assert author.post(f"/api/coin/words/{best}/vote").json()["detail"] == "stage_over"

    # The week is over, but one word is not enough to vote
    end_stage(round_id)
    assert author.get("/api/coin/current").json()["phase"] == "proposing"
    other = word_id(propose(new_member(), round_id, "тестопуз").json(), "тестопуз")
    data = author.get("/api/coin/current").json()
    assert data["phase"] == "voting" and data["examples"] == []

    # Words still come in during the vote, except its last days
    assert data["takes_words"]
    late = propose(author, round_id, "тестопізно").json()
    assert late["phase"] == "voting" and late["words_left"] == 1
    with SessionLocal() as session:
        session.get(CoinRound, round_id).voting_until = datetime.now(UTC) + timedelta(days=1)
        session.execute(delete(CoinedWord).where(CoinedWord.word == "тестопізно"))
        session.commit()
    assert not author.get("/api/coin/current").json()["takes_words"]
    assert propose(author, round_id, "тестопізно").json()["detail"] == "stage_over"

    # Votes show only after one's own; one vote each, and it can move
    guest = TestClient(app)
    assert guest.post(f"/api/coin/words/{best}/vote").status_code == 401
    assert author.post(f"/api/coin/words/{best}/vote").json()["detail"] == "own_word"
    voters = [new_member() for _ in range(3)]
    assert voters[0].get("/api/coin/current").json()["words"][0]["votes"] is None
    voters[0].post(f"/api/coin/words/{other}/vote")
    moved = voters[0].post(f"/api/coin/words/{best}/vote").json()
    assert moved["my_vote"] == best and moved["votes_needed"] == 2
    assert {w["id"]: w["votes"] for w in moved["words"]} == {best: 1, other: 0}
    voters[1].post(f"/api/coin/words/{best}/vote")
    end_stage(round_id)
    assert guest.get("/api/coin/current").json()["phase"] == "voting"  # too few votes
    voters[2].post(f"/api/coin/words/{other}/vote")

    # An editor confirms the word that leads, and only that one
    data = guest.get("/api/coin/current").json()
    assert data["phase"] == "counting" and data["winner"] is None
    leaders = guest.get("/api/editor/coin", headers=EDITOR).json()["leaders"]
    assert [w["id"] for w in leaders] == [best]
    assert guest.post(f"/api/editor/coin/words/{best}/win").status_code == 401
    refused = guest.post(f"/api/editor/coin/words/{other}/win", headers=EDITOR)
    assert refused.json()["detail"] == "not_leading"
    assert guest.post(f"/api/editor/coin/words/{best}/win", headers=EDITOR).is_success

    with SessionLocal() as session:  # a real round may be going on beside the test's
        round_ = session.get(CoinRound, round_id)
        assert round_.phase == FINISHED
        winner = coin.round_out(session, round_, None).winner
    assert (winner.word, winner.author, winner.place, winner.votes) == (
        "тестогоре", "Авторка", "Полтава", 2,
    )  # fmt: skip
    assert abs(winner.lng - 34.55) < 0.2 and abs(winner.lat - 49.59) < 0.2
    assert guest.get(f"/api/coin/words/{best}").json()["winner"]["place"] == "Полтава"
    assert guest.get(f"/api/coin/words/{other}").json()["winner"] is None
    assert winner_ids(guest)[0] == best and other not in winner_ids(guest)
    assert guest.get("/api/coin/current").json()["winners"] == len(winner_ids(guest))
    path = f"/api/editor/coin/words/{best}"
    assert guest.post(f"{path}/hide", headers=EDITOR).is_success
    assert best not in winner_ids(guest)
    assert guest.post(f"{path}/restore", headers=EDITOR).is_success

    # The search box finds the winner (in Latin letters too), never the other words
    def found(q: str) -> list[tuple[int, bool]]:
        hits = guest.get("/api/coin/search", params={"q": q}).json()
        return [(h["id"], h["exact"]) for h in hits if h["situation"] == "Тестова ситуація"]

    assert found("Тестогоре") == [(best, True)] and found("testoh") == [(best, False)]
    assert found("тестопуз") == [] and found("те") == [] and found("%%%") == []
    words = guest.get("/api/search", params={"q": "тестогоре"}).json()
    assert all(h["matched_spelling"] != "тестогоре" for h in words)

    # The word outlives its author's account, without the name; so do the votes
    assert author.delete("/api/auth/me").status_code == 204
    assert voters[1].delete("/api/auth/me").status_code == 204
    assert guest.get(f"/api/coin/words/{best}").json()["author"] is None
    with SessionLocal() as session:
        votes = select(func.count()).where(CoinVote.word_id == best)
        assert session.scalar(votes) == 2


def test_three_members_hide_a_word_until_an_editor_decides(round_id: int) -> None:
    author = new_member()
    bad = word_id(propose(author, round_id, "тестолайка").json(), "тестолайка")
    path = f"/api/coin/words/{bad}/report"
    assert TestClient(app).post(path, json={}).status_code == 401
    assert author.post(path, json={}).status_code == 403

    rivals = [new_member() for _ in range(3)]
    for _ in range(2):  # reporting twice counts once
        for rival in rivals[:2]:
            assert rival.post(path, json={"reason": "лайка"}).status_code == 204
    guest = TestClient(app)
    assert guest.get(f"/api/coin/words/{bad}").status_code == 200
    rivals[2].post(path, json={})
    assert guest.get(f"/api/coin/words/{bad}").status_code == 404
    assert guest.get("/api/coin/current").json()["words"] == []

    (row,) = guest.get("/api/editor/coin", headers=EDITOR).json()["words"]
    assert row["hidden"] and row["reasons"] == ["лайка", "лайка", ""]
    assert guest.post(f"/api/editor/coin/words/{bad}/restore", headers=EDITOR).is_success
    # The same rivals can't hide it again
    for rival in rivals:
        rival.post(path, json={})
    assert guest.get(f"/api/coin/words/{bad}").status_code == 200
    with SessionLocal() as session:
        assert session.get(CoinedWord, bad).status == "visible"
