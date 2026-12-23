import type { MetadataRoute } from "next";
import { connection } from "next/server";

import { INFO_PAGES } from "@/components/InfoPage";
import { routing } from "@/i18n/routing";
import { COIN_LOCALE, coinWinners } from "@/lib/coin";
import {
  listConceptLinks,
  listDialects,
  listDialectWords,
  listFalseFriendLanguages,
  SITE_URL,
} from "@/lib/api";

function alternates(path: string) {
  return {
    languages: Object.fromEntries(routing.locales.map((l) => [l, `${SITE_URL}/${l}${path}`])),
  };
}

/** One file per interface language (/sitemaps/sitemap/uk.xml ...), listed in /sitemap.xml
 * (app/sitemap.xml/route.ts): search engines take at most 50 000 addresses a file. */
export async function generateSitemaps() {
  return routing.locales.map((id) => ({ id }));
}

export default async function sitemap({
  id,
}: {
  id: Promise<string>;
}): Promise<MetadataRoute.Sitemap> {
  const locale = await id;
  await connection(); // needs the API: render per request, not at build time
  const [concepts, dialects, dialectWords, falseFriends, winners] = await Promise.all([
    listConceptLinks(),
    listDialects(),
    listDialectWords(),
    listFalseFriendLanguages(),
    coinWinners(),
  ]);
  const paths = [
    "",
    // The Impressum holds the operator's address: reachable from every page, not from search.
    ...INFO_PAGES.filter((page) => page !== "imprint").map((page) => `/${page}`),
    "/games/daily",
    "/games/voice",
    "/games/leaderboard",
    ...dialects.filter((d) => d.kind === "dialect").map((d) => `/dialects/${d.code}`),
    ...concepts.map((c) => `/word/${c.slug}`),
    ...dialectWords.map((word) => `/slovo/${encodeURIComponent(word)}`),
    ...falseFriends.map((language) => `/false-friends/${language.code}`),
  ];

  const pages = paths.map((path) => ({
    url: `${SITE_URL}/${locale}${path}`,
    alternates: alternates(path),
  }));
  if (locale !== COIN_LOCALE) return pages;
  // The game of coined words exists in one language
  const game = `${SITE_URL}/${COIN_LOCALE}/games/word`;
  const coined = winners.length > 0 ? ["/winners", ...winners.map((w) => `/${w.id}`)] : [];
  return [...pages, ...["", ...coined].map((path) => ({ url: `${game}${path}` }))];
}
