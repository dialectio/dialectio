import type { Metadata } from "next";
import { getTranslations, setRequestLocale } from "next-intl/server";

import InfoPage from "@/components/InfoPage";
import Leaderboard from "@/components/Leaderboard";
import { pageMetadata } from "@/lib/metadata";

export async function generateMetadata({
  params,
}: PageProps<"/[locale]/games/leaderboard">): Promise<Metadata> {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "Games" });
  return pageMetadata(locale, "/games/leaderboard", t("leaderboardTitle"), t("leaderboardMeta"));
}

export default async function LeaderboardPage({
  params,
}: PageProps<"/[locale]/games/leaderboard">) {
  const { locale } = await params;
  setRequestLocale(locale);
  const t = await getTranslations("Games");
  return (
    <InfoPage title={t("leaderboardTitle")}>
      <Leaderboard />
    </InfoPage>
  );
}
