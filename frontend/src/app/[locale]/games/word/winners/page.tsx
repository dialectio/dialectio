import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { connection } from "next/server";
import { getTranslations, setRequestLocale } from "next-intl/server";

import InfoPage from "@/components/InfoPage";
import { Link } from "@/i18n/navigation";
import { SITE_URL } from "@/lib/api";
import { COIN_LOCALE, coinWinners } from "@/lib/coin";

export async function generateMetadata({
  params,
}: PageProps<"/[locale]/games/word/winners">): Promise<Metadata> {
  const { locale } = await params;
  if (locale !== COIN_LOCALE) return {};
  await connection(); // needs the API: not at build time
  const [t, winners] = await Promise.all([
    getTranslations({ locale, namespace: "Coin" }),
    coinWinners(),
  ]);
  return {
    title: `${t("winnersTitle")} · Dialectio`,
    description: t("winnersIntro"),
    alternates: { canonical: `${SITE_URL}/${locale}/games/word/winners` },
    robots: { index: winners.length > 0 },
  };
}

/** The winners of all rounds of "A word is missing": a new round takes the game's own page. */
export default async function CoinWinnersPage({
  params,
}: PageProps<"/[locale]/games/word/winners">) {
  const { locale } = await params;
  if (locale !== COIN_LOCALE) notFound();
  setRequestLocale(locale);
  await connection();
  const [t, winners] = await Promise.all([getTranslations("Coin"), coinWinners()]);
  const languageNames = new Intl.DisplayNames([locale], { type: "language" });
  return (
    <InfoPage title={t("winnersTitle")}>
      <p>{winners.length > 0 ? t("winnersIntro") : t("winnersEmpty")}</p>
      {winners.length > 0 && (
        <ul className="list-none space-y-3 p-0">
          {winners.map((word) => (
            <li
              key={word.id}
              className="rounded-lg border border-violet-500/40 bg-violet-500/5 p-4"
            >
              <p className="text-sm">{word.situation}</p>
              <p className="font-serif text-2xl font-semibold break-words">
                <Link href={`/games/word/${word.id}`}>✨ {word.word}</Link>
              </p>
              <p className="text-sm break-words">{word.explanation}</p>
              <p className="mt-1 text-xs opacity-70">
                {[
                  word.author ?? t("noAuthor"),
                  word.winner?.place,
                  word.winner && t("votes", { count: word.winner.votes }),
                ]
                  .filter(Boolean)
                  .join(" · ")}
              </p>
              <p className="mt-1 text-xs opacity-70">
                {word.foreign_words
                  .map((w) => `${languageNames.of(w.language) ?? w.language}: ${w.word}`)
                  .join(" · ")}
              </p>
            </li>
          ))}
        </ul>
      )}
      <p>
        <Link href="/games/word">{t("go.finished")}</Link>
      </p>
      {winners.length > 0 && <p className="text-xs opacity-60">{t("winnersNote")}</p>}
    </InfoPage>
  );
}
