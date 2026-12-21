import { getTranslations } from "next-intl/server";

import { OG_SIZE, renderCard } from "@/lib/og";

export const size = OG_SIZE;
export const contentType = "image/png";
export const alt = "Dialectio";

/** The preview of the voice of the day: its name and the three steps of a game. */
export default async function Image({ params }: { params: Promise<{ locale: string }> }) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "Daily" });
  return renderCard({
    kicker: t("ogKicker"),
    title: `🎧 ${t("title")}`,
    highlight: [t("ogListen"), t("ogMark"), t("ogCompare")],
    footer: "dialectio.org",
  });
}
