import type { FeatureCollection, Point } from "geojson";

import type { Deck } from "@/lib/feedback";

export const API_URL =
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
/** API address for server-side rendering (can be an internal URL in production). */
const SERVER_API_URL = process.env.API_INTERNAL_URL || API_URL;
/** Public address of the site, used for canonical URLs and the sitemap. */
export const SITE_URL =
  process.env.NEXT_PUBLIC_SITE_URL || "http://localhost:3000";
/** How long server-rendered pages may reuse API data, in seconds (the page also refreshes
 * its data in the browser, so visitors see edits right away; this mainly bounds staleness
 * for search engines). */
const SERVER_REVALIDATE = 300;

export type ConceptSummary = {
  id: number;
  wikidata_id: string | null;
  slug: string | null;
  gloss_en: string;
  gloss_uk: string | null;
  glosses?: Names;
  description_en: string | null;
  description_uk: string | null;
  descriptions?: Names;
  /** Where our descriptions come from, by locale: "wiktionary" or "machine" (translation) */
  description_origins?: Names;
};

export type SearchHit = {
  concept: ConceptSummary;
  matched_spelling: string;
  matched_language_en: string;
  matched_language_uk: string | null;
  matched_language_names?: Names;
  /** Only a similar spelling in another language: listed under its own heading */
  lookalike?: boolean;
};

export type Audio = {
  url: string;
  license: string;
  speaker: string | null;
  is_synthetic: boolean;
};

export type Form = {
  id: number;
  spelling: string;
  ipa: string | null;
  transliteration: string | null;
  is_primary: boolean;
  external_id: string | null;
  source: string | null;
  /** Not checked by a person or a dictionary: shown as possibly inaccurate. */
  unverified: boolean;
  /** Visitors' "do people say it like this?" votes */
  votes_yes: number;
  votes_no: number;
  /** "confirmed" by speakers' votes, or "disputed" */
  community: "confirmed" | "disputed" | null;
  /** Visible comments in the word's discussion */
  comments: number;
  audio: Audio[];
};

export type LanguageForms = {
  variety_id: number;
  /** "ukr", or a dialect like "ukr-hutsul" */
  code: string;
  kind: "language" | "dialect_group" | "dialect";
  parent_code: string | null;
  iso639_3: string | null;
  name_en: string;
  name_uk: string | null;
  names?: Names;
  region_codes: string[];
  /** Countries of its first-level regions (a dialect's oblasts → "UKR") */
  country_codes?: string[];
  forms: Form[];
  /** Word family (languages whose words look related; 0 = largest), for the "by origin" map */
  family?: number | null;
};

export type LabelProps = {
  code: string;
  /** "country", or "adm1" for first-level regions (oblasts) shown when zoomed in */
  level: "country" | "adm1";
  parent_code: string | null;
  /** The label shows dialect words */
  dialect: boolean;
  text: string;
  name_en: string;
  name_uk: string | null;
  names?: Names;
  /** Label importance, lower = more important; labels arrive sorted by it. */
  rank: number;
};

export type ConceptDetail = ConceptSummary & {
  languages: LanguageForms[];
  labels: FeatureCollection<Point, LabelProps>;
  /** Other word pages to link to */
  related?: ConceptLink[];
  /** Interface languages in which search engines may index the page */
  index_locales: string[];
};

/** UI locale -> ISO 639-3 code used to break ties between identical spellings. */
export const LOCALE_LANGUAGE: Record<string, string> = {
  uk: "ukr",
  en: "eng",
  pl: "pol",
  de: "deu",
  es: "spa",
  fr: "fra",
};

async function getJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(`${API_URL}${path}`, { signal });
  if (!response.ok) throw new Error(`${response.status} ${path}`);
  return response.json() as Promise<T>;
}

export function searchWords(q: string, locale: string, signal?: AbortSignal) {
  const params = new URLSearchParams({
    q,
    prefer: LOCALE_LANGUAGE[locale] ?? "eng",
  });
  return getJson<SearchHit[]>(`/api/search?${params}`, signal);
}

export function getConcept(id: number, signal?: AbortSignal) {
  return getJson<ConceptDetail>(`/api/concepts/${id}`, signal);
}

export type ConceptLink = {
  slug: string;
  gloss_en: string;
  gloss_uk: string | null;
  glosses?: Names;
};

async function getServerJson<T>(path: string): Promise<T | null> {
  const response = await fetch(`${SERVER_API_URL}${path}`, {
    next: { revalidate: SERVER_REVALIDATE },
  });
  if (response.status === 404) return null;
  if (!response.ok) throw new Error(`${response.status} ${path}`);
  return response.json() as Promise<T>;
}

/** Server-side: concept page data, or null when the slug does not exist. */
export function getConceptBySlug(slug: string) {
  return getServerJson<ConceptDetail>(
    `/api/concepts/by-slug/${encodeURIComponent(slug)}`,
  );
}

/** A page and the interface languages in which search engines may index it. */
type Indexed = { index_locales: string[] };

/** Server-side: every concept that has a page. */
export async function listConceptLinks() {
  return (await getServerJson<(ConceptLink & Indexed)[]>("/api/concepts")) ?? [];
}

/** First letter in upper case: "гуцульський говір" -> "Гуцульський говір" (for headings). */
export function capitalize(text: string): string {
  return text.charAt(0).toLocaleUpperCase() + text.slice(1);
}

/** The text in the interface language only (no English fallback on Ukrainian pages):
 * for descriptions, where a sentence in another language reads worse than none. */
export function inLocale(
  locale: string,
  en: string | null,
  uk: string | null,
  names?: Names | null,
): string | null {
  if (locale === "uk") return uk;
  if (locale === "en") return en;
  return names?.[locale] ?? null;
}

/** Names in the other interface languages: {"pl": "...", "de": "...", "es": ..., "fr": ...} */
export type Names = Record<string, string>;

/** Pick the name in the interface language: Ukrainian and English have their own fields,
 * other languages are in `names`; falls back to English. */
export function localized(
  locale: string,
  en: string,
  uk: string | null,
  names?: Names | null,
): string;
export function localized(
  locale: string,
  en: string | null,
  uk: string | null,
  names?: Names | null,
): string | null;
export function localized(
  locale: string,
  en: string | null,
  uk: string | null,
  names?: Names | null,
) {
  if (locale === "uk") return uk ?? en;
  if (locale === "en") return en ?? uk;
  return names?.[locale] ?? en ?? uk;
}

export type SourceStats = {
  name: string;
  url: string | null;
  license: string;
  words: number;
  recordings: number;
  /** Concept descriptions taken or machine-translated from this source */
  descriptions?: number;
};

export type Stats = {
  concepts: number;
  languages: number;
  dialects: number;
  words: number;
  recordings: number;
  synthetic_recordings: number;
  sources: SourceStats[];
};

/** Server-side: site-wide numbers and data sources. */
export function getStats() {
  return getServerJson<Stats>("/api/stats");
}

export type FeaturedConcept = ConceptLink & { id: number; examples: string[] };

/** Server-side: concepts with the most different dialect words of a language (home page). */
export async function listFeaturedConcepts(language = "ukr", limit = 12) {
  return (
    (await getServerJson<FeaturedConcept[]>(
      `/api/concepts/featured?limit=${limit}&language=${language}`,
    )) ?? []
  );
}

export type DialectSummary = {
  code: string;
  /** "regional": a regional language (Welsh, Sicilian ...), shown like a dialect */
  kind: "dialect_group" | "dialect" | "regional";
  name_en: string;
  name_uk: string | null;
  names?: Names;
  parent_code: string | null;
  words: number;
  region_codes: string[];
  /** The country of its (first) region, for grouping regional languages */
  country_code?: string | null;
  country_en?: string | null;
  country_uk?: string | null;
  country_names?: Names | null;
};

export type DialectWord = {
  slug: string;
  gloss_en: string;
  gloss_uk: string | null;
  glosses?: Names;
  spelling: string;
  /** The standard Ukrainian word for the same concept */
  standard: string | null;
  unverified: boolean;
  has_audio: boolean;
};

export type DialectDetail = DialectSummary & {
  parent_name_en: string | null;
  parent_name_uk: string | null;
  parent_names?: Names;
  regions: {
    code: string;
    name_en: string;
    name_uk: string | null;
    names?: Names;
    lon: number;
    lat: number;
  }[];
  /** [west, south, east, north] */
  bounds: number[] | null;
  words_list: DialectWord[];
};

/** Server-side: all dialect groups and dialects. */
export async function listDialects() {
  return (await getServerJson<DialectSummary[]>("/api/dialects")) ?? [];
}

/** Server-side: a dialect page, or null when the code does not exist. */
export function getDialect(code: string) {
  return getServerJson<DialectDetail>(
    `/api/dialects/${encodeURIComponent(code)}`,
  );
}

export type DialectRef = {
  code: string;
  name_en: string;
  name_uk: string | null;
  names?: Names;
};

/** The dialect word in one dialect: the form visitors vote on. */
export type DialectUse = DialectRef & {
  form_id: number;
  unverified: boolean;
  votes_yes: number;
  votes_no: number;
  community: "confirmed" | "disputed" | null;
  /** Visible comments in the word's discussion */
  comments: number;
};

export type DialectWordMeaning = {
  slug: string;
  gloss_en: string;
  gloss_uk: string | null;
  glosses?: Names;
  standard: string | null;
  dialects: DialectUse[];
  unverified: boolean;
  audio: Audio[];
  /** Other dialect words for the same concept */
  others: { word: string; spelling?: string; dialects: DialectRef[] }[];
};

export type DialectWordDetail = {
  word: string;
  /** Interface languages in which search engines may index the page */
  index_locales: string[];
  meanings: DialectWordMeaning[];
  regions: DialectDetail["regions"];
  bounds: number[] | null;
};

/** What a dialect word means for the reader: the standard Ukrainian word, or English. */
export function meaningOf(meaning: DialectWordMeaning, locale: string): string {
  // The standard word means the same only for Ukrainian dialects on Ukrainian pages
  if (locale === "uk")
    return (
      (isUkrainianDialectWord(meaning) && meaning.standard) ||
      meaning.gloss_uk ||
      meaning.gloss_en
    );
  return localized(locale, meaning.gloss_en, null, meaning.glosses);
}

/** Whether the word belongs to Ukrainian dialects (not German areas ...). */
export function isUkrainianDialectWord(meaning: DialectWordMeaning): boolean {
  return meaning.dialects.every((use) => use.code.startsWith("ukr-"));
}

/** Server-side: every dialect word that has a page. */
export async function listDialectWords() {
  return (await getServerJson<({ word: string } & Indexed)[]>("/api/dialect-words")) ?? [];
}

/** Server-side: a dialect word page, or null when the word is unknown. */
export function getDialectWord(word: string) {
  return getServerJson<DialectWordDetail>(
    `/api/dialect-words/${encodeURIComponent(word)}`,
  );
}

/** Server-side: word sets for the "check words" game. */
export async function listCheckDecks() {
  return (await getServerJson<Deck[]>("/api/check/decks")) ?? [];
}

export type FalseFriendWord = {
  spelling: string;
  slug: string;
  gloss_en: string;
  gloss_uk: string | null;
  glosses?: Names;
  /** The concept's word in the other language of the pair */
  translation: string | null;
};

export type FalseFriendLanguage = {
  code: string;
  name_en: string;
  name_uk: string | null;
  names?: Names;
};

export type FalseFriendPair = {
  foreign: FalseFriendWord;
  ukrainian: FalseFriendWord;
};

/** Server-side: languages with false-friend pages and their number of pairs. */
export async function listFalseFriendLanguages() {
  return (
    (await getServerJson<(FalseFriendLanguage & { count: number })[]>(
      "/api/false-friends",
    )) ?? []
  );
}

/** Server-side: a language's false friends with Ukrainian, or null for other languages. */
export function getFalseFriends(code: string) {
  return getServerJson<FalseFriendLanguage & { pairs: FalseFriendPair[] }>(
    `/api/false-friends/${encodeURIComponent(code)}`,
  );
}

export type CommunityActivity = {
  code: string;
  name_en: string;
  name_uk: string | null;
  names?: Record<string, string>;
  votes: number;
};

export type Community = {
  totals: {
    votes: number;
    voters: number;
    recent_votes: number;
    reports: number;
    confirmed: number;
    words: number;
    recordings: number;
  };
  recent_days: number;
  regions: CommunityActivity[];
  dialects: CommunityActivity[];
  /** What the map holds */
  map?: {
    words: number;
    languages: number;
    dialects: number;
    pages: number;
    recordings: number;
  };
  /** Dialects with the most unverified ("≈") words */
  needs_help?: {
    code: string;
    name_en: string;
    name_uk: string | null;
    names: Names;
    words: number;
  }[];
  contributors: { name: string; words: number; recordings: number }[];
};

export function getCommunity() {
  return getServerJson<Community>("/api/community");
}
