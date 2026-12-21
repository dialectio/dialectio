import type { Metadata } from "next";
import { getTranslations, setRequestLocale } from "next-intl/server";

import DailyVoice from "@/components/DailyVoice";
import InfoPage from "@/components/InfoPage";
import { pageMetadata } from "@/lib/metadata";

export async function generateMetadata({
  params,
}: PageProps<"/[locale]/games/daily">): Promise<Metadata> {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "Daily" });
  return pageMetadata(locale, "/games/daily", t("title"), t("metaDescription"));
}

export default async function DailyVoicePage({ params }: PageProps<"/[locale]/games/daily">) {
  const { locale } = await params;
  setRequestLocale(locale);
  const t = await getTranslations("Daily");
  return (
    <InfoPage title={t("title")}>
      <DailyVoice />
    </InfoPage>
  );
}
