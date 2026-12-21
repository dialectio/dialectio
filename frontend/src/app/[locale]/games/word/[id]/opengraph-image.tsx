import { getTranslations } from "next-intl/server";

import { COIN_LOCALE, sharedWord } from "@/lib/coin";
import { OG_SIZE, renderCard } from "@/lib/og";

export const size = OG_SIZE;
export const contentType = "image/png";
export const alt = "Dialectio";

/** The preview of a shared word. Networks keep it, so it says the same at every stage. */
export default async function Image({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const t = await getTranslations({ locale: COIN_LOCALE, namespace: "Coin" });
  const word = await sharedWord(id).catch(() => null);
  if (!word) {
    return renderCard({ kicker: t("ogKicker"), title: t("title"), footer: "dialectio.org" });
  }
  return renderCard({
    kicker: word.situation,
    title: word.word,
    highlight: [t(word.winner ? "ogWon" : "ogNew")],
    footer: `${t("title")} · dialectio.org`,
  });
}
