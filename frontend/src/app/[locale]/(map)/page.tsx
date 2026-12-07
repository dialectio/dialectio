import type { Metadata } from "next";
import { connection } from "next/server";
import { getTranslations, setRequestLocale } from "next-intl/server";

import HomePanel from "@/components/HomePanel";
import JsonLd from "@/components/JsonLd";
import { getConceptBySlug, listFeaturedConcepts } from "@/lib/api";
import { pageMetadata } from "@/lib/metadata";
import { siteData } from "@/lib/structuredData";
import { dialectLanguage } from "@/lib/visitor";

const DAY_MS = 24 * 60 * 60 * 1000;

/** Days since the epoch (UTC): the word of the day changes at midnight UTC. */
function dayNumber() {
  return Math.floor(Date.now() / DAY_MS);
}

/** The home page's title names what people search for ("dialect map"), not only the brand. */
export async function generateMetadata({ params }: PageProps<"/[locale]">): Promise<Metadata> {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "Metadata" });
  // canonical and hreflang like the other pages, with the full title (no " · Dialectio")
  return { ...pageMetadata(locale, "", "", t("description")), title: t("homeTitle") };
}

export default async function Home({ params }: PageProps<"/[locale]">) {
  const { locale } = await params;
  setRequestLocale(locale);
  await connection(); // needs the API: render per request, not at build time

  // Word of the day: the featured concepts take turns, one per (UTC) day. They are the
  // regional words of the visitor's language: Ukrainian dialects, German Semmel / Schrippe ...
  const language = dialectLanguage(locale);
  const featured = await listFeaturedConcepts(language).catch(() => []);
  const wordOfDay =
    featured.length > 0 ? featured[dayNumber() % featured.length] : null;
  const preview = wordOfDay
    ? await getConceptBySlug(wordOfDay.slug).catch(() => null)
    : null;

  const t = await getTranslations({ locale, namespace: "Metadata" });
  return (
    <>
      <JsonLd data={siteData(locale, t("description"))} />
      <HomePanel featured={featured} preview={preview} language={language} />
    </>
  );
}
