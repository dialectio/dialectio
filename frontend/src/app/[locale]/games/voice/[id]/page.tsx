import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { getTranslations, setRequestLocale } from "next-intl/server";

import InfoPage from "@/components/InfoPage";
import VoiceRecordingView from "@/components/VoiceRecordingView";

export async function generateMetadata({
  params,
}: PageProps<"/[locale]/games/voice/[id]">): Promise<Metadata> {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "Voice" });
  // Members' voices: shared by link, not listed in search engines
  return { title: `${t("title")} · Dialectio`, robots: { index: false } };
}

export default async function RecordingPage({
  params,
}: PageProps<"/[locale]/games/voice/[id]">) {
  const { locale, id } = await params;
  setRequestLocale(locale);
  const recordingId = Number(id);
  if (!Number.isInteger(recordingId) || recordingId <= 0) notFound();
  const t = await getTranslations("Voice");
  return (
    <InfoPage title={t("title")}>
      <VoiceRecordingView id={recordingId} />
    </InfoPage>
  );
}
