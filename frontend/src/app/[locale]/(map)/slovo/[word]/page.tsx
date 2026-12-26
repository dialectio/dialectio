import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { getTranslations, setRequestLocale } from "next-intl/server";
import { cache } from "react";

import DialectWordView from "@/components/DialectWordView";
import JsonLd from "@/components/JsonLd";
import { getDialectWord, isUkrainianDialectWord, localized, meaningOf } from "@/lib/api";
import { pageMetadata } from "@/lib/metadata";
import { dialectWordData } from "@/lib/structuredData";

// generateMetadata and the page both need the word; fetch it once per request.
const loadWord = cache(getDialectWord);

export async function generateMetadata({
  params,
}: PageProps<"/[locale]/slovo/[word]">): Promise<Metadata> {
  const { locale, word } = await params;
  const entry = await loadWord(decodeURIComponent(word));
  if (!entry) return {};
  const t = await getTranslations({ locale, namespace: "DialectWord" });
  const meanings = entry.meanings.map((m) => meaningOf(m, locale)).join(", ");
  const dialects = [
    ...new Set(
      entry.meanings.flatMap((m) => m.dialects.map((d) => localized(locale, d.name_en, d.name_uk, d.names))),
    ),
  ].join(", ");
  // German, English ... areas are not Ukrainian dialects
  const ukrainian = entry.meanings.every(isUkrainianDialectWord);
  return pageMetadata(
    locale,
    `/slovo/${encodeURIComponent(entry.word.toLowerCase())}`,
    t(ukrainian ? "pageTitle" : "pageTitleRegional", { word: entry.word }),
    t(ukrainian ? "pageDescription" : "pageDescriptionRegional", {
      word: entry.word,
      meaning: meanings,
      dialects,
    }),
    entry.index_locales,
  );
}

export default async function DialectWordPage({ params }: PageProps<"/[locale]/slovo/[word]">) {
  const { locale, word } = await params;
  setRequestLocale(locale);
  const entry = await loadWord(decodeURIComponent(word));
  if (!entry) notFound();
  return (
    <>
      <JsonLd data={dialectWordData(entry, locale)} />
      <DialectWordView key={word} entry={entry} />
    </>
  );
}
