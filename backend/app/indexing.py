"""Which pages search engines may index, in which interface languages.

Every page exists in every interface language, but most of these copies say little (a
Ukrainian dialect word on a German page): with all 46 000 of them open, Google stopped
showing the site (2026-10-28). Weak copies are `noindex` and left out of the sitemap;
visitors see them as before.
"""

from collections.abc import Collection

from app.locales import LOCALE_LANGUAGES
from app.models import Concept

# A word page without regional words of its reader's language is worth a search result only
# when its map is well filled and a person wrote the description.
MIN_LANGUAGES = 60


def described_in(concept: Concept, locale: str) -> bool:
    """Whether the concept has a description in the language, not a machine translation."""
    if locale == "uk":
        return bool(concept.description_uk)
    if locale == "en":
        return bool(concept.description_en)
    return (
        bool(concept.descriptions.get(locale))
        and concept.description_origins.get(locale) != "machine"
    )


def concept_locales(
    concept: Concept, language_count: int, dialect_languages: Collection[str]
) -> list[str]:
    """Locales in which a word page is indexed; `dialect_languages`: the languages (ISO 639-3)
    whose dialects have a word for the concept."""
    return [
        locale
        for locale, language in LOCALE_LANGUAGES.items()
        if language in dialect_languages
        or (language_count >= MIN_LANGUAGES and described_in(concept, locale))
    ]


def dialect_word_locales(languages: Collection[str]) -> list[str]:
    """Locales in which a dialect word's page is indexed: the word's own language, or English
    when the site has no interface in it (Italian, Portuguese)."""
    own = [locale for locale, language in LOCALE_LANGUAGES.items() if language in languages]
    return own or ["en"]
