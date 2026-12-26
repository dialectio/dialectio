import type { Metadata } from "next";

import { routing } from "@/i18n/routing";
import { SITE_URL } from "@/lib/api";

/** Canonical address, hreflang links and, for weak copies of a page, `noindex`.
 * `indexLocales`: the languages in which search engines may index it (the API's
 * app/indexing.py); by default all. */
export function indexing(
  locale: string,
  path: string,
  indexLocales: readonly string[] = routing.locales,
): Pick<Metadata, "alternates" | "robots"> {
  const url = (l: string) => `${SITE_URL}/${l}${path}`;
  if (!indexLocales.includes(locale)) {
    return { alternates: { canonical: url(locale) }, robots: { index: false, follow: true } };
  }
  return { alternates: { canonical: url(locale), languages: hreflang(path, indexLocales) } };
}

/** The page's address in each language it is indexed in, for pages and the sitemap. */
export function hreflang(path: string, indexLocales: readonly string[] = routing.locales) {
  const fallback = [routing.defaultLocale, "en", ...indexLocales].find((l) =>
    indexLocales.includes(l),
  );
  return {
    ...Object.fromEntries(indexLocales.map((l) => [l, `${SITE_URL}/${l}${path}`])),
    ...(fallback && { "x-default": `${SITE_URL}/${fallback}${path}` }),
  };
}

/** Title, description and hreflang alternates for a page at `/<locale><path>`. */
export function pageMetadata(
  locale: string,
  path: string,
  title: string,
  description: string,
  indexLocales?: readonly string[],
): Metadata {
  return {
    title: `${title} · Dialectio`,
    description,
    ...indexing(locale, path, indexLocales),
  };
}
