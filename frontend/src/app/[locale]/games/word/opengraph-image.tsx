import { getTranslations } from "next-intl/server";

import { COIN_LOCALE } from "@/lib/coin";
import { OG_SIZE, renderCard } from "@/lib/og";

export const size = OG_SIZE;
export const contentType = "image/png";
export const alt = "Dialectio";

/** The preview of the game "A word is missing". */
export default async function Image() {
  const t = await getTranslations({ locale: COIN_LOCALE, namespace: "Coin" });
  return renderCard({
    kicker: t("ogKicker"),
    title: `💡 ${t("title")}`,
    highlight: [t("ogCoin"), t("ogVote"), t("ogMap")],
    footer: "dialectio.org",
  });
}
