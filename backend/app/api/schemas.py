from typing import Any

from pydantic import BaseModel, ConfigDict


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ConceptSummary(ORMModel):
    id: int
    wikidata_id: str | None
    slug: str | None
    gloss_en: str
    gloss_uk: str | None
    description_en: str | None
    description_uk: str | None
    # Names and descriptions in the other interface languages ({"pl": ..., "de": ...})
    glosses: dict[str, str] = {}
    descriptions: dict[str, str] = {}
    description_origins: dict[str, str] = {}


class ConceptLink(ORMModel):
    slug: str
    gloss_en: str
    gloss_uk: str | None
    glosses: dict[str, str] = {}


class ConceptPage(ConceptLink):
    # Interface languages in which search engines may index the page (app/indexing.py)
    index_locales: list[str]


class FeaturedConcept(BaseModel):
    id: int
    slug: str
    gloss_en: str
    gloss_uk: str | None
    glosses: dict[str, str] = {}
    examples: list[str]  # distinct dialect words, most widespread first


class SearchHit(BaseModel):
    concept: ConceptSummary
    matched_spelling: str
    matched_language_en: str
    matched_language_uk: str | None
    matched_language_names: dict[str, str] = {}
    # Only a similar spelling in another language (Italian "panca" for "pancake"): listed apart
    lookalike: bool = False


class AudioOut(ORMModel):
    url: str
    license: str
    speaker: str | None
    is_synthetic: bool


class FormOut(BaseModel):
    id: int
    spelling: str
    ipa: str | None
    transliteration: str | None
    is_primary: bool
    external_id: str | None
    source: str | None = None
    # True for words not checked by a person or a dictionary (taken from concept labels or
    # generated automatically); the site marks them as possibly inaccurate.
    unverified: bool = False
    # Visitors' "do people say it like this?" votes and the resulting mark
    votes_yes: int = 0
    votes_no: int = 0
    community: str | None = None  # "confirmed" or "disputed"
    comments: int = 0  # visible comments in its discussion
    audio: list[AudioOut]


class LanguageForms(BaseModel):
    variety_id: int
    code: str
    # "language", "dialect_group" or "dialect"
    kind: str
    parent_code: str | None
    iso639_3: str | None
    name_en: str
    name_uk: str | None
    names: dict[str, str] = {}
    region_codes: list[str]
    # Countries of its first-level regions (a dialect's oblasts → "UKR"), so a country
    # filter shows its dialects and regional languages too
    country_codes: list[str] = []
    forms: list[FormOut]
    # Word family (languages whose words look related, largest family 0), for colouring the
    # map by the word's origin; None if the word has no relative among the languages
    family: int | None = None


class ConceptDetail(ConceptSummary):
    languages: list[LanguageForms]
    # GeoJSON FeatureCollection of points: one label per region with its primary spellings
    labels: dict[str, Any]
    # Other word pages to link to: words with dialect variants, then alphabetical neighbours
    related: list[ConceptLink] = []
    # Interface languages in which search engines may index the page (app/indexing.py)
    index_locales: list[str] = []
