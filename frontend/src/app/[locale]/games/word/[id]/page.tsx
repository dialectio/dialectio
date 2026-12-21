import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { getTranslations, setRequestLocale } from "next-intl/server";

import CoinMap from "@/components/CoinMap";
import InfoPage from "@/components/InfoPage";
import { Link } from "@/i18n/navigation";
import { COIN_LOCALE, sharedWord } from "@/lib/coin";

export async function generateMetadata({
  params,
}: PageProps<"/[locale]/games/word/[id]">): Promise<Metadata> {
  const { locale, id } = await params;
  const word = locale === COIN_LOCALE ? await sharedWord(id) : null;
  if (!word) return {};
  const t = await getTranslations({ locale, namespace: "Coin" });
  const title = t("sharedTitle", { word: word.word });
  return {
    title,
    description: word.situation,
    // Only winners stay: the rest is of interest while the round lasts
    robots: { index: word.winner !== null },
    openGraph: { title, description: word.situation },
  };
}

/** A shared word: what it means, who coined it, and the way to the vote. */
export default async function CoinedWordPage({
  params,
}: PageProps<"/[locale]/games/word/[id]">) {
  const { locale, id } = await params;
  const word = locale === COIN_LOCALE ? await sharedWord(id) : null;
  if (!word) notFound();
  setRequestLocale(locale);
  const t = await getTranslations("Coin");
  return (
    <InfoPage title={word.winner ? `✨ ${word.word}` : word.word}>
      <p className="text-sm opacity-70">
        {t(word.winner ? "sharedWon" : "sharedCoined", { author: word.author ?? t("noAuthor") })}
      </p>
      <p className="font-serif text-xl">{word.situation}</p>
      <p>{word.explanation}</p>
      <CoinMap foreign={word.foreign_words} winner={word.winner} />
      <p className="text-xs opacity-60">{t("mapNote")}</p>
      <Link
        href="/games/word"
        className="inline-block rounded-md bg-violet-600 px-4 py-2 font-medium text-white !no-underline hover:bg-violet-700"
      >
        {t(`go.${word.phase}`)}
      </Link>
    </InfoPage>
  );
}
