"""Integration tests against the local database with imported data.

Skipped when the database is not reachable or the importers have not been run.
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from app.db.session import engine
from app.main import app


def _has_data() -> bool:
    try:
        with engine.connect() as conn:
            return bool(conn.execute(text("SELECT EXISTS (SELECT 1 FROM form)")).scalar())
    except OperationalError:
        return False


pytestmark = pytest.mark.skipif(not _has_data(), reason="database with imported data required")

client = TestClient(app)


def search(q: str, **params: str) -> list[dict]:
    response = client.get("/api/search", params={"q": q, **params})
    assert response.status_code == 200
    return response.json()


def test_search_finds_same_concept_from_any_language() -> None:
    concept_ids = {search(q)[0]["concept"]["wikidata_id"] for q in ("water", "Wasser", "woda")}
    assert concept_ids == {"Q283"}


def test_search_prefers_requested_language_on_shared_spelling() -> None:
    assert search("вода", prefer="ukr")[0]["matched_language_en"] == "Ukrainian"
    assert search("вода", prefer="rus")[0]["matched_language_en"] == "Russian"


def test_search_treats_like_wildcards_literally() -> None:
    assert search("%") == []


def test_concept_detail_has_forms_and_map_labels() -> None:
    concept_id = search("water")[0]["concept"]["id"]
    detail = client.get(f"/api/concepts/{concept_id}").json()

    english = next(lang for lang in detail["languages"] if lang["iso639_3"] == "eng")
    assert english["forms"][0]["spelling"] == "water"
    assert english["forms"][0]["is_primary"]
    assert "GBR" in english["region_codes"]

    labels = {
        f["properties"]["code"]: f["properties"]["text"] for f in detail["labels"]["features"]
    }
    # Ukrainian first; Crimean Tatar is also mapped to Ukraine at country level
    assert labels["UKR"].split(" / ")[0] == "вода"


def test_concept_detail_404() -> None:
    assert client.get("/api/concepts/999999999").status_code == 404


def test_country_vector_tile() -> None:
    response = client.get("/api/regions/tiles/0/0/0.mvt")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/vnd.mapbox-vector-tile"
    assert len(response.content) > 1000
    # Layer name and attribute names are stored as strings inside the protobuf
    assert b"countries" in response.content and b"UKR" in response.content


def test_vector_tile_out_of_range() -> None:
    assert client.get("/api/regions/tiles/1/2/0.mvt").status_code == 404


def test_labels_use_curated_point_and_rank() -> None:
    concept_id = search("water")[0]["concept"]["id"]
    labels = client.get(f"/api/concepts/{concept_id}").json()["labels"]["features"]
    russia = next(f for f in labels if f["properties"]["code"] == "RUS")
    lng, lat = russia["geometry"]["coordinates"]
    assert lng < 60  # European Russia, not the middle of Siberia
    ranks = [f["properties"]["rank"] for f in labels]
    assert ranks == sorted(ranks)


def test_concept_by_slug_and_listing() -> None:
    water = client.get("/api/concepts/by-slug/water").json()
    assert water["wikidata_id"] == "Q283"
    assert water["slug"] == "water"
    assert client.get("/api/concepts/by-slug/no-such-word").status_code == 404

    slugs = {c["slug"] for c in client.get("/api/concepts").json()}
    assert {"water", "bark-q38681", "bark-q184453"} <= slugs


def test_region_labels_show_dialect_words() -> None:
    from sqlalchemy import select

    from app.db.session import SessionLocal
    from app.models import Concept, Form, Variety

    with SessionLocal() as session:
        concept = session.scalar(select(Concept).where(Concept.wikidata_id == "Q283"))
        hutsul = session.scalar(select(Variety).where(Variety.code == "ukr-hutsul"))
        form = Form(concept=concept, variety=hutsul, spelling="тестводиця", is_primary=True)
        session.add(form)
        session.commit()
        form_id = form.id
    try:
        labels = {
            f["properties"]["code"]: f["properties"]
            for f in client.get("/api/concepts/by-slug/water").json()["labels"]["features"]
        }
        # Hutsul is mapped to Ivano-Frankivsk, Chernivtsi and Transcarpathia
        # the dialect's word first, then the standard one: the dialect covers only part of it
        assert labels["UA-26"]["text"] == "тестводиця / вода"
        assert labels["UA-26"]["dialect"] and labels["UA-26"]["parent_code"] == "UKR"
        # other oblasts inherit the standard Ukrainian word; Crimea adds Crimean Tatar
        assert labels["UA-63"]["text"] == "вода" and not labels["UA-63"]["dialect"]
        assert labels["UA-43"]["text"].split(" / ")[0] == "вода"
        assert len(labels["UA-43"]["text"].split(" / ")) == 2
    finally:
        with SessionLocal() as session:
            session.delete(session.get(Form, form_id))
            session.commit()


def test_stats_count_public_data_and_list_sources() -> None:
    stats = client.get("/api/stats").json()
    assert stats["concepts"] > 100
    assert stats["languages"] > 40
    assert stats["dialects"] >= 15
    names = {s["name"] for s in stats["sources"]}
    assert {"Wikidata Lexemes", "Wikimedia Commons"} <= names
    assert stats["words"] == sum(s["words"] for s in stats["sources"])


def test_featured_concepts_have_several_dialect_words() -> None:
    featured = client.get("/api/concepts/featured", params={"limit": 5}).json()
    assert 0 < len(featured) <= 5
    assert all(len(c["examples"]) >= 2 for c in featured)
    counts = [len(c["examples"]) for c in featured]
    assert counts == sorted(counts, reverse=True)


def test_concept_links_to_related_word_pages() -> None:
    detail = client.get("/api/concepts/by-slug/water").json()
    slugs = [link["slug"] for link in detail["related"]]
    assert "water" not in slugs
    assert len(slugs) == len(set(slugs)) >= 3


def test_dialect_list_and_page() -> None:
    dialects = client.get("/api/dialects").json()
    codes = {d["code"] for d in dialects}
    assert {"ukr-hutsul", "ukr-lemko", "ukr-southwest"} <= codes

    hutsul = client.get("/api/dialects/ukr-hutsul").json()
    assert hutsul["parent_code"] == "ukr-southwest"
    assert "UA-26" in {r["code"] for r in hutsul["regions"]}
    west, south, east, north = hutsul["bounds"]
    assert west < east and south < north
    assert hutsul["words"] == len(hutsul["words_list"]) > 0
    assert client.get("/api/dialects/ukr-southwest").status_code == 404  # a group, not a dialect
    assert client.get("/api/dialects/nope").status_code == 404


def test_regional_languages_have_pages_like_dialects() -> None:
    regional = {d["code"]: d for d in client.get("/api/dialects").json() if d["kind"] == "regional"}
    assert {"cym", "bre", "scn"} <= set(regional)
    assert regional["gsw"]["country_code"] == "CHE"  # the country with most of its regions
    assert "deu" not in regional and "rue" not in regional  # whole-country / left-out languages

    welsh = client.get("/api/dialects/cym").json()
    assert welsh["kind"] == "regional" and welsh["country_code"] == "GBR"
    assert [r["code"] for r in welsh["regions"]] == ["GB-WLS"]
    assert 0 < len(welsh["words_list"]) <= 300 <= welsh["words"]
    assert client.get("/api/dialects/deu").status_code == 404  # a national language


def test_dialect_word_page() -> None:
    words = {w["word"]: w["index_locales"] for w in client.get("/api/dialect-words").json()}
    assert words["бараболя"] == ["uk"]  # indexed only on pages in its own language
    assert words["schrippe"] == ["de"]
    assert "картопля" not in words  # standard Ukrainian words have no dialect-word page

    page = client.get("/api/dialect-words/Бараболя").json()  # case-insensitive
    meaning = next(m for m in page["meanings"] if m["slug"] == "potato")
    assert meaning["standard"] == "картопля"
    assert {"ukr-podillian", "ukr-dniester"} <= {d["code"] for d in meaning["dialects"]}
    assert "бульба" in {o["word"] for o in meaning["others"]}
    assert all(isinstance(d["form_id"], int) and "votes_yes" in d for d in meaning["dialects"])
    assert page["regions"] and page["bounds"]
    assert client.get("/api/dialect-words/немаєтакогослова").status_code == 404


def test_pages_open_to_search_engines() -> None:
    pages = {c["slug"]: c["index_locales"] for c in client.get("/api/concepts").json()}
    assert "uk" in pages["potato"]  # has Ukrainian dialect words
    assert [] in pages.values()  # few languages, no regional words
    for slug in ("potato", "water", "bark-q184453"):
        detail = client.get(f"/api/concepts/by-slug/{slug}").json()
        assert detail["index_locales"] == pages[slug]


def test_index_rules() -> None:
    from app.indexing import concept_locales, dialect_word_locales
    from app.models import Concept

    concept = Concept(
        description_en="a tree",
        descriptions={"de": "ein Baum", "fr": "un arbre"},
        description_origins={"fr": "machine"},
    )
    assert concept_locales(concept, 60, []) == ["en", "de"]
    assert concept_locales(concept, 59, []) == []
    assert concept_locales(concept, 5, ["ukr", "ita"]) == ["uk"]
    assert dialect_word_locales({"deu", "ukr"}) == ["uk", "de"]
    assert dialect_word_locales({"ita"}) == ["en"]


def test_dialect_word_audio_is_not_repeated() -> None:
    for meaning in client.get("/api/dialect-words/бараболя").json()["meanings"]:
        urls = [a["url"] for a in meaning["audio"]]
        assert len(urls) == len(set(urls))


def test_concept_names_are_unique_and_readable() -> None:
    links = client.get("/api/concepts").json()
    uk = [c["gloss_uk"] for c in links]
    assert None not in uk
    assert len(set(uk)) == len(uk)  # homonyms get a hint: "помідор (плід)"
    assert len({c["gloss_en"] for c in links}) == len(links)
    names = {c["slug"]: c["gloss_uk"] for c in links}
    assert names["duck"] == "качка" and names["butterfly"] == "метелик"


def test_names_in_extra_interface_languages() -> None:
    detail = client.get("/api/concepts/by-slug/potato").json()
    assert detail["glosses"]["pl"] == "ziemniak"
    assert detail["glosses"]["de"] == "Kartoffel"
    ukrainian = next(lang for lang in detail["languages"] if lang["code"] == "ukr")
    assert ukrainian["names"]["pl"] == "ukraiński"
    label = next(f for f in detail["labels"]["features"] if f["properties"]["code"] == "POL")
    assert label["properties"]["names"]["de"] == "Polen"

    hutsul = client.get("/api/dialects/ukr-hutsul").json()
    assert hutsul["names"]["pl"] == "gwara huculska"
    lviv = client.get("/api/dialects/ukr-boyko").json()["regions"]
    assert {r["code"]: r["names"]["pl"] for r in lviv}["UA-46"] == "obwód lwowski"


def test_search_ignores_accents_and_script() -> None:
    assert search("Worterbuch")[0]["matched_spelling"] == "Wörterbuch"
    assert search("zrodlo")[0]["matched_spelling"] == "źródło"
    assert search("kartoplia")[0]["concept"]["slug"] == "potato"  # Latin for "картопля"
    assert search("картопля")[0]["matched_spelling"] == "картопля"  # exact spelling first


def test_false_friends() -> None:
    from app.api.false_friends import same_root, sound_key

    assert sound_key("pol", "dywan") == sound_key("ukr", "диван")
    assert sound_key("rus", "неделя") == sound_key("ukr", "неділя")
    assert sound_key("pol", "szczur") == sound_key("ukr", "щур")
    assert sound_key("ces", "ženatý") != sound_key("ukr", "згинати")  # ž is not z + h
    assert same_root("dokładnie", "докладний") and same_root("czytać", "читач")
    assert not same_root("dywan", "диван")

    languages = {lang["code"]: lang["count"] for lang in client.get("/api/false-friends").json()}
    assert languages["pol"] > 10 and languages["rus"] > 5
    pairs = client.get("/api/false-friends/rus").json()["pairs"]
    words = {(p["foreign"]["spelling"], p["ukrainian"]["spelling"]) for p in pairs}
    assert ("неделя", "неділя") in words
    assert not any(f == "рука" for f, _ in words)  # one Ukrainian word for both concepts
    assert len(words) == len(pairs)  # no repeated pairs
    assert client.get("/api/false-friends/eng").status_code == 404


def test_word_families_colour_the_map_by_origin() -> None:
    from app.api.families import latin_form, word_families

    words = {
        code: latin_form(code, word, None)
        for code, word in {
            "eng": "tea",
            "nob": "te",  # links tea and Tee, as in the real data
            "deu": "Tee",
            "ukr": "чай",
            "tur": "çay",
            "ces": "čaj",
        }.items()
    }
    families = word_families(words)
    assert families["eng"] == families["deu"] != families["ukr"]
    assert families["ukr"] == families["tur"] == families["ces"]

    tea = client.get("/api/concepts/by-slug/tea").json()
    assert any(lang["family"] is not None for lang in tea["languages"])


def test_german_regional_words_compare_with_standard_german() -> None:
    bavaria = client.get("/api/dialects/deu-bavarian").json()
    words = {w["spelling"]: w["standard"] for w in bavaria["words_list"]}
    assert words["Semmel"] == "Brötchen"  # compared with German, not Ukrainian

    semmel = client.get("/api/dialect-words/semmel").json()
    meaning = next(m for m in semmel["meanings"] if m["slug"] == "bun")
    assert {"deu-bavarian", "deu-austria"} <= {d["code"] for d in meaning["dialects"]}
    assert "Schrippe" in {o["spelling"] for o in meaning["others"]}
    # Schrippe is Berlin's, not Brandenburg's (Deutscher Sprachatlas)
    berlin = client.get("/api/dialects/deu-berlin").json()
    assert berlin["region_codes"] == ["DE-BE"]
    assert "Schrippe" in {w["spelling"] for w in berlin["words_list"]}
    northeast = client.get("/api/dialects/deu-northeast").json()
    assert "Schrippe" not in {w["spelling"] for w in northeast["words_list"]}
    # The standard German word is not a dialect word
    assert client.get("/api/dialect-words/brötchen").status_code == 404


def test_italian_regional_words_and_new_concepts() -> None:
    tuscany = client.get("/api/dialects/ita-tuscany").json()
    words = {w["spelling"]: w["standard"] for w in tuscany["words_list"]}
    assert "cocomero" in words and "babbo" in words

    # Concepts that regional words need come from the extra word list
    apricot = client.get("/api/concepts/by-slug/apricot").json()
    austria = next(lang for lang in apricot["languages"] if lang["code"] == "deu-austria")
    assert austria["forms"][0]["spelling"] == "Marille"
    # Our names win over Wiktionary's first translation
    assert client.get("/api/concepts/by-slug/cauliflower").json()["gloss_uk"] == "цвітна капуста"


def test_english_regional_words_in_the_us_and_britain() -> None:
    pop = client.get("/api/dialect-words/pop").json()
    meaning = next(m for m in pop["meanings"] if m["slug"] == "soda")
    areas = {d["code"] for d in meaning["dialects"]}
    assert {"eng-us-midwest", "eng-uk-yorkshire"} <= areas
    south = client.get("/api/dialects/eng-us-south").json()
    assert "US-TX" in south["region_codes"]
    assert "y'all" in {w["spelling"] for w in south["words_list"]}
    # England is split into its regions; the old single region is gone
    voter = {r["code"] for r in client.get("/api/regions/voter").json()}
    assert {"GB-NW", "GB-YH", "US-CA"} <= voter and "GB-ENG" not in voter


def test_spanish_and_french_regional_words() -> None:
    pochoclo = client.get("/api/dialect-words/pochoclo").json()
    meaning = next(m for m in pochoclo["meanings"] if m["slug"] == "popcorn")
    assert meaning["standard"] == "palomitas"  # the main word set in "_main"
    others = {o["spelling"] for o in meaning["others"]}
    assert {"cabritas", "canchita"} <= others and "pop-corn" not in others  # same language only

    septante = client.get("/api/dialect-words/septante").json()
    areas = {d["code"] for m in septante["meanings"] for d in m["dialects"]}
    assert {"fra-belgium", "fra-switzerland"} <= areas

    # A country-wide dialect replaces its language's word on the country label
    labels = client.get("/api/concepts/by-slug/popcorn").json()["labels"]["features"]
    argentina = next(f for f in labels if f["properties"]["code"] == "ARG")
    assert argentina["properties"]["text"] == "pochoclo"


def test_featured_regional_words_by_language() -> None:
    german = client.get("/api/concepts/featured", params={"language": "deu"}).json()
    bun = next(c for c in german if c["slug"] == "bun")
    assert "Semmel" in bun["examples"] and "Brötchen" not in bun["examples"]  # standard word
    ukrainian = client.get("/api/concepts/featured").json()  # Ukrainian by default
    assert all(not any(ch.isascii() and ch.isalpha() for ch in c["examples"][0]) for c in ukrainian)
    # Word pages link to words with regional variants of every language
    assert client.get("/api/concepts/by-slug/candy").status_code == 200


def test_swiss_cantons_show_their_own_languages() -> None:
    labels = {
        f["properties"]["code"]: f["properties"]["text"]
        for f in client.get("/api/concepts/by-slug/potato").json()["labels"]["features"]
    }
    # Idiotikon: French for the Romandie, Italian for Ticino, no Italian in Valais
    assert labels["CH-TI"] == "patata"
    assert labels["CH-GE"] == "pomme de terre"
    assert "patata" not in labels["CH-VS"] and "pomme de terre" in labels["CH-VS"]
    assert labels["CH-ZH"] == "Härdöpfel / Kartoffel"


def test_belgian_and_canadian_regions_show_their_own_languages() -> None:
    labels = {
        f["properties"]["code"]: f["properties"]["text"]
        for f in client.get("/api/concepts/by-slug/potato").json()["labels"]["features"]
    }
    assert labels["BE-VLG"] == "aardappel"
    assert "aardappel" not in labels["BE-WAL"] and "pomme de terre" in labels["BE-WAL"]
    assert "aardappel" in labels["BE-BRU"] and "pomme de terre" in labels["BE-BRU"]
    assert labels["CA-QC"] == "pomme de terre"
    assert labels["CA-ON"] == "potato"


def test_search_lists_lookalikes_from_other_languages_last() -> None:
    hits = search("pancake", prefer="eng")
    assert hits[0]["concept"]["gloss_en"].startswith("pancake")
    assert not hits[0]["lookalike"]
    flags = [hit["lookalike"] for hit in hits]
    assert flags == sorted(flags)  # look-alikes only after the real matches
    assert any(flags)  # Italian "panca" (bench) ...
