from collections import defaultdict

from app.importers import wiktionary_regional as wr


def test_areas_of_reads_tags_and_comma_lists():
    assert wr.areas_of("deu", ["Austrian German", "regional"]) == {"deu-austria"}
    assert wr.areas_of("fra", ["Belgique, Suisse"]) == {"fra-belgium", "fra-switzerland"}
    assert wr.areas_of("spa", ["Río-de-la-Plata"]) == {"spa-rioplatense"}
    assert wr.areas_of("eng", ["US"]) == set(wr.US)
    assert wr.areas_of("deu", ["colloquial"]) == set()


def test_usable_skips_old_and_rude_senses():
    assert wr.usable(["Austrian German"])
    assert not wr.usable(["Austrian German", "dated"])
    assert not wr.usable(["vulgar"])


def test_index_matches():
    assert wr.index_matches("1-3", "2")
    assert wr.index_matches("1, 4", "4")
    assert not wr.index_matches("1, 4", "2")
    assert wr.index_matches(None, "2")  # given for the whole entry
    assert wr.index_matches("2", None)


def test_first_words():
    assert wr.first_words("Kartoffel") == "kartoffel"
    assert wr.first_words("Palomita, grano de maíz tostado") == "palomita"
    assert wr.first_words("A truck.") == "truck"
    assert wr.first_words("als Gemüse verwendete rote Frucht") is None


def test_spelling_variants_are_not_regional_words():
    key = wr.spelling_key
    assert key("eng", "colour") == key("eng", "color")
    assert key("eng", "utilise") == key("eng", "utilize")
    assert key("por", "contacto") == key("por", "contato")
    assert key("por", "Fénix") == key("por", "fênix")
    assert key("deu", "Paradeiser") != key("deu", "Tomate")


class FakeLexicon(wr.Lexicon):
    def __init__(self) -> None:  # no database
        self.by_word = defaultdict(lambda: defaultdict(set))
        self.words = defaultdict(lambda: defaultdict(set))
        self.main = defaultdict(set)
        self.slugs = {1: "potato", 2: "tomato"}
        for concept_id, english, german in ((1, "potato", "kartoffel"), (2, "tomato", "tomate")):
            self.by_word["eng"][english].add(concept_id)
            self.by_word["deu"][german].add(concept_id)
            self.words[concept_id]["deu"].add(german)
            self.main[(concept_id, "deu")].add(german)


def test_regional_sense_needs_agreeing_clues():
    lexicon = FakeLexicon()
    found = wr.Found(lexicon)
    erdapfel = {
        "word": "Erdapfel",
        "senses": [{"glosses": ["Kartoffel"], "tags": ["Austrian German"], "sense_index": "1"}],
        "translations": [{"lang_code": "en", "word": "potato", "sense_index": "1"}],
    }
    wr.from_senses("deu", erdapfel, lexicon, found, site="de")
    # A one-word definition alone, with nothing else agreeing, is not enough for English
    vague = {"word": "spud", "senses": [{"glosses": ["A potato."], "tags": ["UK"]}]}
    wr.from_senses("eng", vague, lexicon, found)
    # The standard word itself is never a regional word
    tomate = {
        "word": "Tomate",
        "senses": [{"glosses": ["Tomate"], "tags": ["Austrian German"]}],
        "translations": [{"lang_code": "en", "word": "tomato"}],
    }
    wr.from_senses("deu", tomate, lexicon, found)
    assert found.words == {"deu": {"potato": {"deu-austria": ["Erdapfel"]}}}
    assert found.pages["deu"]["potato"] == {"Erdapfel": "https://de.wiktionary.org/wiki/Erdapfel"}


def test_page_url():
    assert wr.page_url("en", "ровер", "Ukrainian") == (
        "https://en.wiktionary.org/wiki/%D1%80%D0%BE%D0%B2%D0%B5%D1%80#Ukrainian"
    )
    assert wr.page_url("es", "maíz pira").endswith("/wiki/ma%C3%ADz_pira")
