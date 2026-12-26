import time
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, text
from sqlalchemy.orm import Session, selectinload

from app.api.families import latin_form, word_families
from app.api.labels import build_labels
from app.api.schemas import (
    AudioOut,
    ConceptDetail,
    ConceptLink,
    ConceptPage,
    ConceptSummary,
    FeaturedConcept,
    FormOut,
    LanguageForms,
    SearchHit,
)
from app.api.votes import Tally, comment_counts, tallies
from app.db.session import get_session
from app.indexing import concept_locales
from app.models import PENDING, PUBLIC_STATUSES, Concept, Form, Region, Variety

router = APIRouter(prefix="/api", tags=["lexicon"])

# Sources whose words nobody has checked; shown with an "approximate" mark on the site.
MACHINE_SOURCE_NAME = "Dialectio machine drafts (unverified)"
UNVERIFIED_SOURCES = {
    "Wikidata item labels",
    MACHINE_SOURCE_NAME,
    # Croatian/Bosnian guessed from Wiktionary's joint Serbo-Croatian table
    "Wiktionary translations (Serbo-Croatian, unverified)",
}

SessionDep = Annotated[Session, Depends(get_session)]

# Rank: exact spelling 3, the same word without accents or in Latin script ("Worterbuch",
# "kartoplia") 2.8, prefix 2.5, prefix ignoring accents/script 2, else trigram similarity.
# Matching uses search_key() (SQL function: no accents, Latin script; indexed on spellings).
# Matches word spellings in any language and concept glosses (en/uk).
SEARCH = text("""
    WITH candidates AS (
        SELECT f.concept_id, f.spelling AS matched, f.variety_id, f.is_primary
        FROM form f
        WHERE f.status IN ('approved', 'pending')
          AND (search_key(f.spelling) LIKE :key_prefix ESCAPE '\\'
               OR search_key(f.spelling) % :key)
        UNION ALL
        SELECT c.id, g.gloss, NULL, true
        FROM concept c, LATERAL (VALUES (c.gloss_en), (c.gloss_uk)) AS g(gloss)
        WHERE g.gloss IS NOT NULL
          AND (search_key(g.gloss) LIKE :key_prefix ESCAPE '\\'
               OR similarity(search_key(g.gloss), :key) > 0.4)
    ), scored AS (
        SELECT *,
               CASE WHEN lower(matched) = :q THEN 3
                    WHEN search_key(matched) = :key THEN 2.8
                    WHEN lower(matched) LIKE :prefix ESCAPE '\\' THEN 2.5
                    WHEN search_key(matched) LIKE :key_prefix ESCAPE '\\' THEN 2
                    ELSE similarity(search_key(matched), :key) END AS score
        FROM candidates
    )
    SELECT DISTINCT ON (concept_id) concept_id, matched, variety_id, score,
           -- a concept name (gloss) or a word of the preferred language
           coalesce(variety_id = (SELECT id FROM variety WHERE iso639_3 = :prefer), true)
               AS preferred
    FROM scored
    ORDER BY concept_id, score DESC,
             variety_id = (SELECT id FROM variety WHERE iso639_3 = :prefer) DESC NULLS LAST,
             is_primary DESC
""")


SIMILARITY = "0.4"  # minimal trigram similarity of a fuzzy match


LOOKALIKE_BELOW = 2  # score of a prefix match ignoring accents/script


def is_lookalike(row) -> bool:
    """Only a similar spelling in another language than the visitor's."""
    return row.score < LOOKALIKE_BELOW and not row.preferred


def like_prefix(q: str) -> str:
    escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"{escaped}%"


@router.get("/search")
def search(
    session: SessionDep,
    q: Annotated[str, Query(min_length=1, max_length=100)],
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
    # ISO 639-3 code of the language to prefer when the same spelling exists in several
    # languages (e.g. "вода" is both Ukrainian and Russian); usually the UI language.
    prefer: Annotated[str, Query(max_length=3)] = "ukr",
) -> list[SearchHit]:
    needle = q.strip().lower()
    if not needle:
        return []
    key = session.scalar(text("SELECT search_key(:q)"), {"q": needle}) or needle
    params = {
        "q": needle,
        "prefix": like_prefix(needle),
        "key": key,
        "key_prefix": like_prefix(key),
        "prefer": prefer,
    }
    # "%" (trigram similarity above this threshold) can use the trigram index on spellings.
    session.execute(
        text("SELECT set_config('pg_trgm.similarity_threshold', :t, true)"), {"t": SIMILARITY}
    )
    rows = session.execute(SEARCH, params).all()
    # Exact and prefix matches, and anything in the visitor's language, come first; fuzzy
    # look-alikes in other languages ("pancake" -> Italian "panca", bench) after them.
    rows = sorted(rows, key=lambda r: (is_lookalike(r), -r.score, not r.preferred))[:limit]

    concepts = {
        c.id: c
        for c in session.scalars(
            select(Concept).where(Concept.id.in_([r.concept_id for r in rows]))
        )
    }
    varieties = {
        v.id: v
        for v in session.scalars(
            select(Variety).where(Variety.id.in_({r.variety_id for r in rows if r.variety_id}))
        )
    }
    hits = []
    for row in rows:
        variety = varieties.get(row.variety_id)
        hits.append(
            SearchHit(
                concept=ConceptSummary.model_validate(concepts[row.concept_id]),
                matched_spelling=row.matched,
                matched_language_en=variety.name_en if variety else "English",
                matched_language_uk=variety.name_uk if variety else None,
                matched_language_names=variety.names if variety else {},
                lookalike=is_lookalike(row),
            )
        )
    return hits


# What app/indexing.py needs to know about each concept
COVERAGE = text("""
    SELECT f.concept_id,
           count(DISTINCT v.id) FILTER (WHERE v.kind = 'language') AS languages,
           coalesce(
               array_agg(DISTINCT split_part(v.code, '-', 1)) FILTER (WHERE v.kind = 'dialect'),
               '{}'
           ) AS dialect_languages
    FROM form f JOIN variety v ON v.id = f.variety_id
    WHERE f.status IN ('approved', 'pending')
    GROUP BY f.concept_id
""")


@router.get("/concepts")
def list_concepts(session: SessionDep) -> list[ConceptPage]:
    """All concepts that have a page (used for the sitemap)."""
    concepts = session.scalars(
        select(Concept).where(Concept.slug.is_not(None)).order_by(Concept.slug)
    )
    coverage = {
        row.concept_id: (row.languages, row.dialect_languages) for row in session.execute(COVERAGE)
    }
    return [
        ConceptPage(
            slug=c.slug,
            gloss_en=c.gloss_en,
            gloss_uk=c.gloss_uk,
            glosses=c.glosses,
            index_locales=concept_locales(c, *coverage.get(c.id, (0, []))),
        )
        for c in concepts
    ]


# Concepts whose dialect words differ the most in one language: the home page's word of the
# day and examples (Ukrainian: potato -> бульба, бараболя, крумплі; German: Brötchen ->
# Semmel, Schrippe, Weckle). Words equal to one of the language's own words don't count.
FEATURED = text("""
    SELECT c.id, c.slug, c.gloss_en, c.glosses,
           -- concepts without a Ukrainian label fall back to the main Ukrainian word
           coalesce(c.gloss_uk, (
               SELECT f.spelling FROM form f JOIN variety v ON v.id = f.variety_id
               WHERE f.concept_id = c.id AND v.code = 'ukr' AND f.is_primary
                 AND f.status IN ('approved', 'pending')
               LIMIT 1)) AS gloss_uk,
           array_agg(w.spelling ORDER BY w.varieties DESC, w.spelling) AS examples
    FROM (
        SELECT f.concept_id, min(f.spelling) AS spelling, count(*) AS varieties
        FROM form f JOIN variety v ON v.id = f.variety_id
        WHERE v.kind = 'dialect' AND v.code LIKE :language || '-%'
          AND f.status IN ('approved', 'pending')
          AND NOT EXISTS (
              SELECT 1 FROM form s JOIN variety u ON u.id = s.variety_id
              WHERE s.concept_id = f.concept_id AND u.code = :language
                AND lower(s.spelling) = lower(f.spelling)
                AND s.status IN ('approved', 'pending'))
        GROUP BY f.concept_id, lower(f.spelling)
    ) w
    JOIN concept c ON c.id = w.concept_id
    WHERE c.slug IS NOT NULL
    GROUP BY c.id
    HAVING count(*) >= :min_words
    ORDER BY count(*) DESC, c.slug
    LIMIT :limit
""")


@router.get("/concepts/featured")
def featured_concepts(
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=50)] = 12,
    language: Annotated[str, Query(pattern="^[a-z]{3}$")] = "ukr",
) -> list[FeaturedConcept]:
    """Concepts with the most different dialect words of a language (default Ukrainian)."""
    params = {"min_words": 2, "limit": limit, "language": language}
    return [FeaturedConcept(**row) for row in session.execute(FEATURED, params).mappings()]


@router.get("/concepts/by-slug/{slug}")
def concept_by_slug(session: SessionDep, slug: str) -> ConceptDetail:
    concept = session.scalar(select(Concept).where(Concept.slug == slug))
    if concept is None:
        raise HTTPException(status_code=404, detail="Concept not found")
    return build_detail(session, concept)


@router.get("/concepts/{concept_id}")
def concept_detail(session: SessionDep, concept_id: int) -> ConceptDetail:
    concept = session.get(Concept, concept_id)
    if concept is None:
        raise HTTPException(status_code=404, detail="Concept not found")
    return build_detail(session, concept)


def build_detail(session: Session, concept: Concept) -> ConceptDetail:
    forms = session.scalars(
        select(Form)
        .where(Form.concept_id == concept.id, Form.status.in_(PUBLIC_STATUSES))
        .options(
            selectinload(Form.audio),
            selectinload(Form.source),
            selectinload(Form.variety).selectinload(Variety.regions),
            selectinload(Form.variety).selectinload(Variety.parent),
        )
        .order_by(Form.variety_id, Form.is_primary.desc(), Form.spelling)
    ).all()

    votes = tallies(session, [f.id for f in forms])
    discussed = comment_counts(session, [f.id for f in forms])

    countries = dict(
        session.execute(select(Region.id, Region.code).where(Region.level == "country")).all()
    )
    languages: dict[int, LanguageForms] = {}
    for form in forms:
        variety = form.variety
        entry = languages.get(variety.id)
        if entry is None:
            entry = languages[variety.id] = LanguageForms(
                variety_id=variety.id,
                code=variety.code,
                kind=variety.kind,
                parent_code=variety.parent.code if variety.parent else None,
                iso639_3=variety.iso639_3,
                name_en=variety.name_en,
                name_uk=variety.name_uk,
                names=variety.names,
                region_codes=sorted(r.code for r in variety.regions),
                country_codes=sorted(
                    {countries[r.parent_id] for r in variety.regions if r.parent_id in countries}
                ),
                forms=[],
            )
        source = form.source.name if form.source else None
        tally = votes.get(form.id, Tally())
        entry.forms.append(
            FormOut(
                id=form.id,
                spelling=form.spelling,
                ipa=form.ipa,
                transliteration=form.transliteration,
                is_primary=form.is_primary,
                external_id=form.external_id,
                source=source,
                unverified=source in UNVERIFIED_SOURCES or form.status == PENDING,
                votes_yes=tally.yes,
                votes_no=tally.no,
                community=tally.community,
                comments=discussed.get(form.id, 0),
                audio=[AudioOut.model_validate(a) for a in form.audio],
            )
        )

    # Word families among languages (not dialects): colours for the "by origin" map.
    latin = {
        lang.code: word
        for lang in languages.values()
        if lang.kind == "language"
        and (word := latin_form(lang.code, lang.forms[0].spelling, lang.forms[0].transliteration))
    }
    for code, family in word_families(latin).items():
        next(lang for lang in languages.values() if lang.code == code).family = family

    labels = build_labels(session, concept.id)
    summary = ConceptSummary.model_validate(concept)
    return ConceptDetail(
        **summary.model_dump(),
        languages=sort_languages(list(languages.values())),
        labels=labels,
        related=related_concepts(session, concept),
        index_locales=concept_locales(
            concept,
            sum(lang.kind == "language" for lang in languages.values()),
            {lang.code.split("-")[0] for lang in languages.values() if lang.kind == "dialect"},
        ),
    )


RELATED_FEATURED = 6
# Words with regional variants in these languages are linked from every word page
RELATED_LANGUAGES = ("ukr", "deu", "eng", "spa", "fra", "ita")
RELATED_POOL = 40
NEIGHBOURS = text("""
    (SELECT slug, gloss_en, gloss_uk, glosses FROM concept
     WHERE slug < :slug ORDER BY slug DESC LIMIT 1)
    UNION ALL
    (SELECT slug, gloss_en, gloss_uk, glosses FROM concept
     WHERE slug > :slug ORDER BY slug LIMIT 1)
""")


# The pool is the same for every page: computing it took ~40 % of a word page's time
RELATED_CACHE_SECONDS = 600
_related_pool: tuple[float, list[dict]] = (0.0, [])


def related_pool(session: Session) -> list[dict]:
    global _related_pool
    if time.monotonic() - _related_pool[0] < RELATED_CACHE_SECONDS:
        return _related_pool[1]
    # A concept can have regional variants in several languages (bun): list it once
    pool = list(
        {
            row["id"]: dict(row)
            for language in RELATED_LANGUAGES
            for row in session.execute(
                FEATURED, {"min_words": 2, "limit": RELATED_POOL + 1, "language": language}
            ).mappings()
        }.values()
    )
    _related_pool = (time.monotonic(), pool)
    return pool


def related_concepts(session: Session, concept: Concept) -> list[ConceptLink]:
    """Links from a word page to other word pages.

    Words with dialect variants come first; each page shows a different window of them, so
    links spread over all of them. The alphabetical neighbours chain every page to the next,
    so crawlers can reach all of them.
    """
    if not concept.slug:
        return []
    pool = [row for row in related_pool(session) if row["id"] != concept.id]
    start = concept.id % len(pool) if pool else 0
    window = (pool[start:] + pool[:start])[:RELATED_FEATURED]
    related = [
        ConceptLink(
            slug=r["slug"], gloss_en=r["gloss_en"], gloss_uk=r["gloss_uk"], glosses=r["glosses"]
        )
        for r in window
    ]
    seen = {link.slug for link in related}
    for row in session.execute(NEIGHBOURS, {"slug": concept.slug}).mappings():
        if row["slug"] not in seen:
            related.append(ConceptLink(**row))
    return related


def sort_languages(languages: list[LanguageForms]) -> list[LanguageForms]:
    """Languages by English name; each language's dialects right after it, by name."""
    roots = {lang.code: lang.code.split("-")[0] for lang in languages}
    names = {lang.code: lang.name_en for lang in languages}

    def key(lang: LanguageForms) -> tuple[str, bool, str]:
        root = roots[lang.code]
        return (names.get(root, lang.name_en), lang.code != root, lang.name_en)

    return sorted(languages, key=key)
