"""Regional words from Wiktionary's usage labels (German "Paradeiser" (Austria), Spanish
"pochoclo" (Río de la Plata), French "septante" (Belgium, Switzerland), English "lorry" (UK)).

Our Wiktionary import skips translations labelled with a region or "dialectal"; this importer
collects them, plus the regional senses of the German, Spanish, French and Polish Wiktionaries,
and ties each to one of our concepts only when the evidence agrees:

- a regional translation of an English word counts when the rest of that translation table
  matches the concept's words in other languages;
- a regional sense of a word counts when at least two clues point to the same concept: its
  English translation, its synonyms, a one-word definition ("Erdapfel: Kartoffel"), its own
  translation table.

`build` reads the dumps already used by `wiktionary` and `definitions` (data/raw/wiktionary/)
and writes data/wiktionary_regional_<language>.json ({concept slug: {area: [words]}}, the same
format as regional_words_<language>.json), to be reviewed in git. `load` adds them as drafts
("≈", status pending) under the source "Wiktionary regional usage (draft)" for speakers and
editors to check; re-runnable like `regional_words`. Run after `dialects`:

    uv run python -m app.importers.wiktionary_regional build
    uv run python -m app.importers.wiktionary_regional load [language ...]
"""

import gzip
import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator
from pathlib import Path
from urllib.parse import quote

from sqlalchemy import select

from app.db.session import SessionLocal
from app.importers.common import RAW_DIR
from app.importers.regional_words import WIKTIONARY_REGIONAL_SOURCE, load_file
from app.importers.wikidata_lexemes import DATA_DIR
from app.importers.wiktionary import DUMP_PATH, clean_translation, plain_spelling
from app.models import PUBLIC_STATUSES, Concept, Form, Variety

SOURCE_NAME = WIKTIONARY_REGIONAL_SOURCE
SOURCE_URL = "https://www.wiktionary.org/"
SOURCE_LICENSE = "CC BY-SA 4.0"

WIKT_CODES = {
    "de": "deu",
    "en": "eng",
    "es": "spa",
    "fr": "fra",
    "pl": "pol",
    "pt": "por",
    "it": "ita",
    "uk": "ukr",
}
NATIVE_DUMPS = {"deu": "de", "spa": "es", "fra": "fr", "pol": "pl"}  # <code>-extract.jsonl.gz
# Other languages' words in English Wiktionary (English definitions), kaikki-<Name>.jsonl
ENGLISH_DUMPS = {"ukr": "Ukrainian", "ita": "Italian", "por": "Portuguese"}

US = ("eng-us-newengland", "eng-us-midatlantic", "eng-us-south", "eng-us-midwest", "eng-us-west")
UK = (
    "eng-uk-northeast",
    "eng-uk-northwest",
    "eng-uk-yorkshire",
    "eng-uk-eastmidlands",
    "eng-uk-westmidlands",
    "eng-uk-south",
    "eng-uk-southwest",
    "eng-uk-scotland",
)
# Wiktionary label (tags and raw_tags, case-insensitive) -> our areas
AREAS: dict[str, dict[str, tuple[str, ...]]] = {
    "deu": {
        "austrian german": ("deu-austria",),
        "austria": ("deu-austria",),
        "österreichisch": ("deu-austria",),
        "swiss standard german": ("deu-switzerland",),
        "switzerland": ("deu-switzerland",),
        "schweizerisch": ("deu-switzerland",),
        "bayern": ("deu-bavarian",),
        "bairisch": ("deu-bavarian",),
        "bavaria": ("deu-bavarian",),
        "süddeutschland": ("deu-bavarian", "deu-swabian"),
        "süddeutsch": ("deu-bavarian", "deu-swabian"),
        "southern germany": ("deu-bavarian", "deu-swabian"),
        "südwestdeutsch": ("deu-swabian",),
        "schwäbisch": ("deu-swabian",),
        "norddeutschland": ("deu-north", "deu-northeast"),
        "norddeutsch": ("deu-north", "deu-northeast"),
        "northern germany": ("deu-north", "deu-northeast"),
        "nordostdeutsch": ("deu-northeast",),
        "berlinisch": ("deu-berlin",),
        "berlin": ("deu-berlin",),
        "ostmitteldeutsch": ("deu-central-east",),
        "sächsisch": ("deu-central-east",),
        "westmitteldeutsch": ("deu-central-west",),
        "rhine-franconian": ("deu-central-west",),
        "rheinisch": ("deu-northrhine",),
    },
    "eng": {
        "us": US,
        "uk": UK,
        "scotland": ("eng-uk-scotland",),
        "northern-england": ("eng-uk-northeast", "eng-uk-northwest", "eng-uk-yorkshire"),
        "geordie": ("eng-uk-northeast",),
        "yorkshire": ("eng-uk-yorkshire",),
        "cockney": ("eng-uk-south",),
        "southern-us": ("eng-us-south",),
        "appalachia": ("eng-us-south",),
        "new-england": ("eng-us-newengland",),
        "new-york": ("eng-us-midatlantic",),
        "new-york-city": ("eng-us-midatlantic",),
        "midwestern-us": ("eng-us-midwest",),
    },
    "spa": {
        "spain": ("spa-spain",),
        "españa": ("spa-spain",),
        "mexico": ("spa-mexico",),
        "méxico": ("spa-mexico",),
        "argentina": ("spa-rioplatense",),
        "uruguay": ("spa-rioplatense",),
        "río-de-la-plata": ("spa-rioplatense",),
        "rioplatense": ("spa-rioplatense",),
        "chile": ("spa-chile",),
        "colombia": ("spa-colombia",),
        "venezuela": ("spa-venezuela",),
        "peru": ("spa-andes",),
        "perú": ("spa-andes",),
        "bolivia": ("spa-andes",),
        "ecuador": ("spa-andes",),
        "cuba": ("spa-caribbean",),
        "puerto-rico": ("spa-caribbean",),
        "dominican-republic": ("spa-caribbean",),
        "república-dominicana": ("spa-caribbean",),
        "central-america": ("spa-centralamerica",),
        "guatemala": ("spa-centralamerica",),
        "honduras": ("spa-centralamerica",),
        "el-salvador": ("spa-centralamerica",),
        "nicaragua": ("spa-centralamerica",),
        "costa-rica": ("spa-centralamerica",),
        "panama": ("spa-centralamerica",),
        "panamá": ("spa-centralamerica",),
    },
    "fra": {
        "québec": ("fra-quebec",),
        "quebec": ("fra-quebec",),
        "canada": ("fra-quebec",),
        "acadie": ("fra-quebec",),
        "belgique": ("fra-belgium",),
        "belgium": ("fra-belgium",),
        "suisse": ("fra-switzerland",),
        "switzerland": ("fra-switzerland",),
        "midi": ("fra-southwest",),
        "sud-ouest": ("fra-southwest",),
        "occitanie": ("fra-southwest",),
    },
    "pol": {
        "poznań": ("pol-greater-poland",),
        "wielkopolska": ("pol-greater-poland",),
        "śląsk": ("pol-silesia",),
        "silesia": ("pol-silesia",),
        "kraków": ("pol-lesser-poland",),
        "małopolska": ("pol-lesser-poland",),
        "warszawa": ("pol-mazovia",),
        "mazowsze": ("pol-mazovia",),
    },
    "por": {
        "brazil": ("por-brazil",),
        "brazilian portuguese": ("por-brazil",),
        "portugal": ("por-portugal",),
        "european portuguese": ("por-portugal",),
        "brazilian": ("por-brazil",),
        "south-brazil": ("por-brazil",),
        "northeast-brazil": ("por-brazil",),
        "north-brazil": ("por-brazil",),
        "são-paulo": ("por-brazil",),
        "rio-de-janeiro": ("por-brazil",),
        "azores": ("por-portugal",),
        "madeira": ("por-portugal",),
    },
    "ita": {
        "tuscany": ("ita-tuscany",),
        "florence": ("ita-tuscany",),
        "sicily": ("ita-sicily",),
        "sardinia": ("ita-sardinia",),
        "rome": ("ita-center",),
        "lazio": ("ita-center",),
        "central italy": ("ita-center",),
        "naples": ("ita-south",),
        "campania": ("ita-south",),
        "southern italy": ("ita-south",),
        "southern": ("ita-south", "ita-sicily"),
        "northern": ("ita-northwest", "ita-lombardy", "ita-northeast", "ita-emilia"),
        "northern italy": ("ita-northwest", "ita-lombardy", "ita-northeast", "ita-emilia"),
        "lombardy": ("ita-lombardy",),
        "milan": ("ita-lombardy",),
        "veneto": ("ita-northeast",),
        "venice": ("ita-northeast",),
        "piedmont": ("ita-northwest",),
        "turin": ("ita-northwest",),
        "liguria": ("ita-northwest",),
        "genoa": ("ita-northwest",),
        "emilia-romagna": ("ita-emilia",),
        "bologna": ("ita-emilia",),
    },
    "ukr": {
        "hutsul": ("ukr-hutsul",),
        "lemko": ("ukr-lemko",),
        "boyko": ("ukr-boyko",),
        "bukovina": ("ukr-pokuttia-bukovyna",),
        "bukovinian": ("ukr-pokuttia-bukovyna",),
        "pokuttia": ("ukr-pokuttia-bukovyna",),
        "transcarpathia": ("ukr-transcarpathian",),
        "transcarpathian": ("ukr-transcarpathian",),
        "zakarpattia": ("ukr-transcarpathian",),
        "volhynia": ("ukr-volhynian",),
        "volhynian": ("ukr-volhynian",),
        "podolia": ("ukr-podillian",),
        "podillia": ("ukr-podillian",),
        "polesia": ("ukr-polissia-west", "ukr-polissia-central", "ukr-polissia-east"),
        "polissia": ("ukr-polissia-west", "ukr-polissia-central", "ukr-polissia-east"),
        "slobozhanshchyna": ("ukr-slobozhan",),
        "western ukraine": ("ukr-southwest",),
        "west ukraine": ("ukr-southwest",),
        "galicia": ("ukr-southwest",),
        "southwestern": ("ukr-southwest",),
        "south-western": ("ukr-southwest",),
        "northern": ("ukr-north",),
        "southeastern": ("ukr-southeast",),
    },
}
# Labels that make a sense unusable (old, rare, rude or figurative words)
SKIP_LABELS = {
    "obsolete",
    "archaic",
    "dated",
    "outdated",
    "rare",
    "historical",
    "humorous",
    "derogatory",
    "pejorative",
    "vulgar",
    "offensive",
    "slang",
    "figurative",
    "figuratively",
    "euphemistic",
    "poetic",
    "literary",
    "ironic",
    "form-of",
    "alt-of",
    "abbreviation",
    "error-misspelling",
}
EXCLUDED = {
    tuple(line.split(maxsplit=2))
    for line in (DATA_DIR / "excluded_wiktionary_regional.txt").read_text("utf-8").splitlines()
    if line.strip() and not line.startswith("#")
}
MAX_WORDS = 3  # words in a regional expression
MIN_AGREEMENT = 2  # matching translations a table needs to be the concept's


def areas_of(language: str, labels: Iterable[str]) -> set[str]:
    table = AREAS[language]
    found: set[str] = set()
    for label in labels:
        for part in re.split(r"[,;]\s*", label.lower()):
            part = part.strip().removeprefix("in ")  # "in Naples"
            found.update(table.get(part, ()))
    return found


def usable(labels: Iterable[str]) -> bool:
    return not {label.lower() for label in labels} & SKIP_LABELS


def clean(code: str, word: str | None) -> str | None:
    if not word:
        return None
    word = clean_translation(plain_spelling(code, word.strip()))
    if word is None or len(word.split()) > MAX_WORDS or len(word) > 40:
        return None
    return word


def index_matches(index: str | None, sense_index: str | None) -> bool:
    """Whether a synonym / translation given for sense "1-2" or "1, 3" belongs to sense 2."""
    if not index or not sense_index:
        return True
    wanted = sense_index.strip()
    for part in re.split(r"[,;]\s*", index):
        if "-" in part:
            start, _, end = part.partition("-")
            if start.isdigit() and end.isdigit() and wanted.isdigit():
                if int(start) <= int(wanted) <= int(end):
                    return True
        elif part.strip() == wanted:
            return True
    return False


# Spelling differences that are not different words: colour / color, utilise / utilize,
# centre / center, contacto / contato, humidade / umidade
SPELLING_RULES = {
    "eng": ((r"our\b", "or"), (r"is(e|ing|ed|ation)\b", r"iz\1"), (r"tre\b", "ter"), ("ll", "l")),
    "por": ((r"c(?=[tç])", ""), (r"p(?=[tç])", ""), (r"^h", "")),
}


def spelling_key(language: str, word: str) -> str:
    """The word without accents, case and the language's spelling variation."""
    decomposed = unicodedata.normalize("NFD", word.lower())
    key = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    for pattern, replacement in SPELLING_RULES.get(language, ()):
        key = re.sub(pattern, replacement, key)
    return key


def first_words(gloss: str) -> str | None:
    """The defining word of a short gloss: "Kartoffel" -> "Kartoffel", "Endive." -> "Endive",
    "Palomita, grano de maíz ..." -> "Palomita", "A truck." -> "truck"."""
    head = re.split(r"[.;,:(]", gloss, maxsplit=1)[0].strip()
    head = re.sub(r"^(a|an|the|to)\s+", "", head, flags=re.IGNORECASE)
    if not head or len(head.split()) > 2:
        return None
    return head.lower()


class Lexicon:
    """Our concepts and public words, to tie Wiktionary's words to concepts."""

    def __init__(self) -> None:
        self.by_word: dict[str, dict[str, set[int]]] = defaultdict(lambda: defaultdict(set))
        self.words: dict[int, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
        self.main: dict[tuple[int, str], set[str]] = defaultdict(set)
        self.slugs: dict[int, str] = {}
        with SessionLocal() as session:
            for concept_id, slug, gloss in session.execute(
                select(Concept.id, Concept.slug, Concept.gloss_en).where(Concept.slug.is_not(None))
            ):
                self.slugs[concept_id] = slug
                english = re.sub(r"\s*\(.*\)$", "", gloss).lower()
                self.by_word["eng"][english].add(concept_id)
            rows = session.execute(
                select(Form.concept_id, Variety.code, Form.spelling, Form.is_primary)
                .join(Variety, Variety.id == Form.variety_id)
                .where(Form.status.in_(PUBLIC_STATUSES))
            )
            for concept_id, code, spelling, primary in rows:
                if concept_id not in self.slugs:
                    continue
                word = spelling.lower()
                self.words[concept_id][code].add(word)
                if "-" not in code:
                    self.by_word[code][word].add(concept_id)
                    if primary:
                        self.main[(concept_id, code)].add(word)

    def concepts(self, language: str, word: str) -> set[int]:
        return self.by_word[language].get(word.lower(), set())

    def concepts_of(self, language: str, words: Iterable[str | None]) -> set[int]:
        """Concepts having any of the words (each concept once)."""
        return {c for word in words if word for c in self.concepts(language, word)}

    def agreement(self, concept_id: int, table: dict[str, set[str]]) -> int:
        """How many languages of a translation table share a word with the concept."""
        words = self.words[concept_id]
        return sum(1 for code, spellings in table.items() if spellings & words.get(code, set()))


class Found:
    """{language: {slug: {area: [words]}}}, words in the order found."""

    def __init__(self, lexicon: Lexicon) -> None:
        self.lexicon = lexicon
        self.words: dict[str, dict[str, dict[str, list[str]]]] = defaultdict(
            lambda: defaultdict(lambda: defaultdict(list))
        )
        # {language: {slug: {word: the Wiktionary page it was found on}}}
        self.pages: dict[str, dict[str, dict[str, str]]] = defaultdict(lambda: defaultdict(dict))

    def add(self, language: str, concept_id: int, areas: set[str], word: str, page: str) -> None:
        if (language, self.lexicon.slugs[concept_id], word) in EXCLUDED:
            return
        standard = self.lexicon.main.get((concept_id, language), set())
        main = {spelling_key(language, w) for w in standard}
        if spelling_key(language, word) in main:
            return  # the standard word, or only another spelling of it, is not a regional word
        slug = self.lexicon.slugs[concept_id]
        self.pages[language][slug].setdefault(word, page)
        for area in areas:
            spellings = self.words[language][slug][area]
            if word not in spellings:
                spellings.append(word)

    def write(self) -> None:
        for language, by_slug in sorted(self.words.items()):
            data = {
                "_comment": (
                    "Regional words found by app.importers.wiktionary_regional from Wiktionary "
                    "usage labels (CC BY-SA 4.0), tied to concepts automatically: drafts to be "
                    "checked by speakers. Regenerate with `wiktionary_regional build`."
                )
            }
            for slug in sorted(by_slug):
                data[slug] = {a: by_slug[slug][a] for a in sorted(by_slug[slug])}
            data["_pages"] = {slug: self.pages[language][slug] for slug in sorted(by_slug)}
            path = DATA_DIR / f"wiktionary_regional_{language}.json"
            path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            count = sum(len(w) for by_area in by_slug.values() for w in by_area.values())
            print(f"{path.name}: {len(by_slug)} concepts, {count} area words")


def page_url(site: str, title: str, anchor: str = "") -> str:
    """The Wiktionary entry: page_url("de", "Erdapfel"), page_url("en", "ровер", "Ukrainian")."""
    url = f"https://{site}.wiktionary.org/wiki/{quote(title.replace(' ', '_'))}"
    return f"{url}#{anchor}" if anchor else url


def entries(path: Path, needle: str = "") -> Iterator[dict]:
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as lines:
        for n, line in enumerate(lines, 1):
            if n % 500_000 == 0:
                print(f"  {path.name}: {n:,} entries read")
            if needle and needle not in line:
                continue
            yield json.loads(line)


def translation_tables(entry: dict) -> dict[str, list[dict]]:
    """{sense description: translation items} of an English entry."""
    tables: dict[str, list[dict]] = defaultdict(list)
    items = list(entry.get("translations", []))
    for sense in entry.get("senses", []):
        items.extend(sense.get("translations", []))
    for item in items:
        tables[(item.get("sense") or "").strip()].append(item)
    return tables


def from_english_tables(entry: dict, lexicon: Lexicon, found: Found) -> None:
    """Regional translations in an English word's translation tables."""
    candidates = lexicon.concepts("eng", entry.get("word", ""))
    if not candidates:
        return
    for items in translation_tables(entry).values():
        neutral: dict[str, set[str]] = defaultdict(set)
        regional: list[tuple[str, set[str], str]] = []
        for item in items:
            code = WIKT_CODES.get(item.get("lang_code") or item.get("code") or "")
            labels = item.get("tags", []) + item.get("raw_tags", [])
            word = clean(code or "", item.get("word"))
            if not code or code == "eng" or word is None:
                continue
            areas = areas_of(code, labels)
            if areas and usable(labels):
                regional.append((code, areas, word))
            elif not labels or set(labels) <= {"masculine", "feminine", "neuter"}:
                neutral[code].add(word.lower())
        if not regional:
            continue
        # Other languages' neutral words of the table must match the concept
        scored = sorted(((lexicon.agreement(c, neutral), c) for c in candidates), reverse=True)
        best, concept_id = scored[0]
        if best < MIN_AGREEMENT or (len(scored) > 1 and scored[1][0] == best):
            continue
        for code, areas, word in regional:
            found.add(code, concept_id, areas, word, page_url("en", entry["word"]))


def sense_clues(
    language: str, entry: dict, sense: dict, lexicon: Lexicon, gloss_language: str
) -> Counter[int]:
    """Concepts a regional sense points to, each counted once per kind of clue."""
    index = sense.get("sense_index")
    clues: Counter[int] = Counter()
    # 1. English translations of the sense
    english = {
        t.get("word", "").lower()
        for t in entry.get("translations", []) + sense.get("translations", [])
        if (t.get("lang_code") or t.get("code")) == "en"
        and index_matches(t.get("sense_index"), index)
    }
    if language == "eng":
        english = set()
    clues.update(lexicon.concepts_of("eng", english))
    # 2. Synonyms of the sense
    synonyms = {
        s.get("word", "")
        for s in entry.get("synonyms", []) + sense.get("synonyms", [])
        if index_matches(s.get("sense_index"), index) and usable(s.get("tags") or [])
    }
    clues.update(lexicon.concepts_of(language, synonyms))
    # 3. A one- or two-word definition
    glosses = sense.get("glosses", [])[:1]
    heads = {first_words(g) for g in glosses} - {None}
    by_gloss = lexicon.concepts_of(gloss_language, heads)
    clues.update(by_gloss)
    # A definition that is just one word ("Kartoffel", "potato") is a strong clue by itself,
    # except for English words, whose short definitions are often vague ("A tap.")
    exact = glosses and glosses[0].strip(" .").lower() in heads
    if exact and len(by_gloss) == 1 and language != "eng":
        clues.update(by_gloss)
    # 4. The sense's own translation table (English Wiktionary's English words)
    if language == "eng" and sense.get("translations") and clues:
        table: dict[str, set[str]] = defaultdict(set)
        for t in sense["translations"]:
            code = WIKT_CODES.get(t.get("lang_code") or "") or t.get("lang_code")
            word = clean(code or "", t.get("word"))
            if word:
                table[code].add(word.lower())
        for concept_id in list(clues):
            if lexicon.agreement(concept_id, table) >= MIN_AGREEMENT:
                clues[concept_id] += 1
    return clues


def from_senses(
    language: str,
    entry: dict,
    lexicon: Lexicon,
    found: Found,
    gloss_language: str = "",
    site: str = "en",
    anchor: str = "",
) -> None:
    """Regional senses of a word of the language (definitions in gloss_language, by default
    the language itself)."""
    word = clean(language, entry.get("word"))
    if word is None:
        return
    for sense in entry.get("senses", []):
        labels = sense.get("tags", []) + sense.get("raw_tags", [])
        areas = areas_of(language, labels)
        if not areas or not usable(labels):
            continue
        clues = sense_clues(language, entry, sense, lexicon, gloss_language or language)
        ranked = clues.most_common(2)
        # English senses labelled "US" / "UK" are often only nuances of general words: they
        # need every kind of clue
        if not ranked or ranked[0][1] < (3 if language == "eng" else 2):
            continue
        if len(ranked) > 1 and ranked[1][1] == ranked[0][1]:
            continue  # two concepts fit equally well
        found.add(language, ranked[0][0], areas, word, page_url(site, entry["word"], anchor))


def build() -> None:
    lexicon = Lexicon()
    found = Found(lexicon)
    print(f"Reading {DUMP_PATH.name} (English Wiktionary) ...")
    for entry in entries(DUMP_PATH):
        if entry.get("lang_code") != "en":
            continue
        from_english_tables(entry, lexicon, found)
    for language, code in NATIVE_DUMPS.items():
        path = RAW_DIR / "wiktionary" / f"{code}-extract.jsonl.gz"
        if not path.exists():
            print(f"  {path.name} missing (run the definitions importer), skipped")
            continue
        print(f"Reading {path.name} ...")
        for entry in entries(path, needle='"senses"'):
            if entry.get("lang_code") == code:
                from_senses(language, entry, lexicon, found, site=code)
    for language, name in ENGLISH_DUMPS.items():
        path = RAW_DIR / "wiktionary" / f"kaikki-{name}.jsonl"
        if not path.exists():
            print(f"  {path.name} missing (kaikki.org/dictionary/{name}/), skipped")
            continue
        print(f"Reading {path.name} ...")
        for entry in entries(path, needle='"senses"'):
            from_senses(
                language, entry, lexicon, found, gloss_language="eng", site="en", anchor=name
            )
    found.write()


def main(command: str = "load", *languages: str) -> None:
    if command == "build":
        build()
        return
    files = sorted(DATA_DIR.glob("wiktionary_regional_*.json"))
    for language in languages or [f.stem.removeprefix("wiktionary_regional_") for f in files]:
        load_file(
            DATA_DIR / f"wiktionary_regional_{language}.json",
            language,
            (SOURCE_NAME, SOURCE_URL, SOURCE_LICENSE),
        )


if __name__ == "__main__":
    main(*sys.argv[1:])
