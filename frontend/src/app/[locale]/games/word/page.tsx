import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { getTranslations, setRequestLocale } from "next-intl/server";

import CoinGame from "@/components/CoinGame";
import InfoPage from "@/components/InfoPage";
import { SITE_URL } from "@/lib/api";
import { COIN_LOCALE } from "@/lib/coin";

export async function generateMetadata({
  params,
}: PageProps<"/[locale]/games/word">): Promise<Metadata> {
  const { locale } = await params;
  if (locale !== COIN_LOCALE) return {};
  const t = await getTranslations({ locale, namespace: "Coin" });
  return {
    title: `${t("title")} · Dialectio`,
    description: t("metaDescription"),
    // One language only: no hreflang alternates
    alternates: { canonical: `${SITE_URL}/${locale}/games/word` },
  };
}

/** The game "A word is missing", in the Ukrainian interface only. */
export default async function CoinPage({ params }: PageProps<"/[locale]/games/word">) {
  const { locale } = await params;
  if (locale !== COIN_LOCALE) notFound();
  setRequestLocale(locale);
  const t = await getTranslations("Coin");
  return (
    <InfoPage title={t("title")}>
      <p>{t("intro")}</p>
      <CoinGame />
    </InfoPage>
  );
}
