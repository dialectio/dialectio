import type { Metadata } from "next";
import { getTranslations, setRequestLocale } from "next-intl/server";

import InfoPage from "@/components/InfoPage";
import VoiceGame from "@/components/VoiceGame";
import { pageMetadata } from "@/lib/metadata";

export async function generateMetadata({
  params,
}: PageProps<"/[locale]/games/voice">): Promise<Metadata> {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "Voice" });
  return pageMetadata(locale, "/games/voice", t("title"), t("metaDescription"));
}

export default async function VoiceGamePage({ params }: PageProps<"/[locale]/games/voice">) {
  const { locale } = await params;
  setRequestLocale(locale);
  const t = await getTranslations("Voice");
  return (
    <InfoPage title={t("title")}>
      <VoiceGame />
    </InfoPage>
  );
}
