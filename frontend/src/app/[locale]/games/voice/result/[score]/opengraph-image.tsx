import { getTranslations } from "next-intl/server";

import { OG_SIZE, renderCard } from "@/lib/og";
import { parseResult } from "@/lib/voiceResult";

export const size = OG_SIZE;
export const contentType = "image/png";
export const alt = "Dialectio";

/** The preview of a shared result: "320 points for 5 voices". */
export default async function Image({
  params,
}: {
  params: Promise<{ locale: string; score: string }>;
}) {
  const { locale, score } = await params;
  const t = await getTranslations({ locale, namespace: "Voice" });
  const result = parseResult(score) ?? { points: 0, count: 0 };
  return renderCard({
    kicker: t("title"),
    title: t("total", result),
    secondary: [t("resultText")],
    footer: "dialectio.org",
  });
}
