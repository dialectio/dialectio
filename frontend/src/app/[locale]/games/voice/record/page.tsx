import type { Metadata } from "next";
import { getTranslations, setRequestLocale } from "next-intl/server";

import InfoPage from "@/components/InfoPage";
import VoiceRecorder from "@/components/VoiceRecorder";

export async function generateMetadata({
  params,
}: PageProps<"/[locale]/games/voice/record">): Promise<Metadata> {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "Voice" });
  return { title: `${t("recordTitle")} · Dialectio`, robots: { index: false } };
}

export default async function RecordPage({
  params,
}: PageProps<"/[locale]/games/voice/record">) {
  const { locale } = await params;
  setRequestLocale(locale);
  const t = await getTranslations("Voice");
  return (
    <InfoPage title={t("recordTitle")}>
      <VoiceRecorder />
    </InfoPage>
  );
}
