import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { getTranslations, setRequestLocale } from "next-intl/server";

import InfoPage from "@/components/InfoPage";
import { Link } from "@/i18n/navigation";
import { parseResult } from "@/lib/voiceResult";

export async function generateMetadata({
  params,
}: PageProps<"/[locale]/games/voice/result/[score]">): Promise<Metadata> {
  const { locale, score } = await params;
  const result = parseResult(score);
  if (!result) return {};
  const t = await getTranslations({ locale, namespace: "Voice" });
  const title = t("total", result);
  return {
    title,
    description: t("resultText"),
    robots: { index: false },
    openGraph: { title, description: t("resultText") },
  };
}

/** A shared result of a round: what the friend scored, and a way to play. */
export default async function VoiceResultPage({
  params,
}: PageProps<"/[locale]/games/voice/result/[score]">) {
  const { locale, score } = await params;
  setRequestLocale(locale);
  const result = parseResult(score);
  if (!result) notFound();
  const t = await getTranslations("Voice");
  return (
    <InfoPage title={t("total", result)}>
      <p>{t("resultText")}</p>
      <Link
        href="/games/voice"
        className="inline-block rounded-md bg-violet-600 px-4 py-2 font-medium text-white !no-underline hover:bg-violet-700"
      >
        {t("resultPlay")}
      </Link>
    </InfoPage>
  );
}
