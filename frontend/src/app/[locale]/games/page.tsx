import type { Metadata } from "next";
import { getTranslations, setRequestLocale } from "next-intl/server";

import GamesScore from "@/components/GamesScore";
import InfoPage from "@/components/InfoPage";
import { Link } from "@/i18n/navigation";
import { COIN_LOCALE } from "@/lib/coin";
import { pageMetadata } from "@/lib/metadata";

export async function generateMetadata({
  params,
}: PageProps<"/[locale]/games">): Promise<Metadata> {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "Games" });
  return pageMetadata(locale, "/games", t("title"), t("metaDescription"));
}

const CARD =
  "block rounded-lg border p-4 !no-underline hover:shadow-sm";

/** The games: where is this voice from, check the words, the leaderboard; the member's points. */
export default async function GamesPage({ params }: PageProps<"/[locale]/games">) {
  const { locale } = await params;
  setRequestLocale(locale);
  const t = await getTranslations("Games");
  return (
    <InfoPage title={t("title")}>
      <p>{t("intro")}</p>
      <GamesScore />
      <Link href="/games/daily" className={`${CARD} border-emerald-500/40 bg-emerald-500/5`}>
        <span className="block text-lg font-semibold">📅 {t("dailyTitle")}</span>
        <span className="block text-sm opacity-80">{t("dailyText")}</span>
      </Link>
      {locale === COIN_LOCALE && (
        <Link href="/games/word" className={`${CARD} border-amber-500/40 bg-amber-400/10`}>
          <span className="block text-lg font-semibold">💡 {t("coinTitle")}</span>
          <span className="block text-sm opacity-80">{t("coinText")}</span>
        </Link>
      )}
      <Link href="/games/voice" className={`${CARD} border-violet-500/30 bg-violet-500/5`}>
        <span className="block text-lg font-semibold">🎧 {t("voiceTitle")}</span>
        <span className="block text-sm opacity-80">{t("voiceText")}</span>
      </Link>
      <Link href="/games/voice/record" className={`${CARD} border-black/10 dark:border-white/15`}>
        <span className="block text-lg font-semibold">🎙️ {t("recordTitle")}</span>
        <span className="block text-sm opacity-80">{t("recordText")}</span>
      </Link>
      <Link href="/check" className={`${CARD} border-amber-500/40 bg-amber-400/10`}>
        <span className="block text-lg font-semibold">🎯 {t("checkTitle")}</span>
        <span className="block text-sm opacity-80">{t("checkText")}</span>
      </Link>
      <Link href="/games/leaderboard" className={`${CARD} border-black/10 dark:border-white/15`}>
        <span className="block text-lg font-semibold">🏆 {t("leaderboardTitle")}</span>
        <span className="block text-sm opacity-80">{t("leaderboardText")}</span>
      </Link>
    </InfoPage>
  );
}
