"use client";

import { useLocale, useTranslations } from "next-intl";
import { useEffect, useState } from "react";

import { useLanguageName } from "@/components/VoiceGame";
import { Link } from "@/i18n/navigation";
import {
  audioUrl,
  deleteRecording,
  getMyScore,
  listMyRecordings,
  type MyRecording,
  type MyScore,
} from "@/lib/voice";

/** The profile's game section: the member's points and recordings (to listen to or delete). */
export default function MyVoice() {
  const t = useTranslations("Voice");
  const locale = useLocale();
  const languageName = useLanguageName();
  const [score, setScore] = useState<MyScore | null>(null);
  const [recordings, setRecordings] = useState<MyRecording[] | null>(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    getMyScore()
      .then(setScore)
      .catch(() => setError(true));
    listMyRecordings()
      .then(setRecordings)
      .catch(() => setError(true));
  }, []);

  const remove = async (id: number) => {
    if (!window.confirm(t("deleteConfirm"))) return;
    try {
      await deleteRecording(id);
      setRecordings((all) => all?.filter((r) => r.id !== id) ?? null);
    } catch {
      setError(true);
    }
  };

  const date = (iso: string) =>
    new Intl.DateTimeFormat(locale, { dateStyle: "medium" }).format(new Date(iso));
  const languages = Object.entries(score?.by_language ?? {}).sort((a, b) => b[1] - a[1]);

  return (
    <section className="space-y-3">
      <h2 className="text-xl font-semibold">{t("profileTitle")}</h2>
      <p className="text-sm">
        {t("profilePoints", { points: score?.total ?? 0 })}
        {languages.length > 0 && (
          <span className="opacity-70">
            {" ("}
            {languages.map(([lang, points]) => `${languageName(lang)}: ${points}`).join(", ")}
            {")"}
          </span>
        )}
      </p>
      {error && <p className="text-sm text-red-700 dark:text-red-300">{t("error")}</p>}
      {recordings && recordings.length > 0 ? (
        <ul className="space-y-3 text-sm">
          {recordings.map((r) => (
            <li key={r.id} className="space-y-1">
              <div className="flex flex-wrap items-baseline gap-x-3">
                <Link href={`/games/voice/${r.id}`} className="font-medium underline">
                  {t(`scene.${r.scene}`)}
                </Link>
                <span className="opacity-70">
                  {languageName(r.language)} · {date(r.created_at)} ·{" "}
                  {t("guesses", { count: r.guesses })}
                  {r.corpus && <> · CC BY</>}
                </span>
                {r.status === "hidden" && (
                  <span className="text-red-700 dark:text-red-400">{t("hiddenShort")}</span>
                )}
                <button
                  type="button"
                  onClick={() => remove(r.id)}
                  className="text-red-700 hover:underline dark:text-red-400"
                >
                  {t("delete")}
                </button>
              </div>
              <audio controls preload="none" src={audioUrl(r.audio)} className="h-8 w-full" />
            </li>
          ))}
        </ul>
      ) : (
        recordings && <p className="text-sm opacity-60">{t("noRecordings")}</p>
      )}
      <div className="flex flex-wrap gap-4 text-sm">
        <Link href="/games/voice/record" className="underline">
          {t("recordYours")}
        </Link>
        <Link href="/games/voice" className="underline">
          {t("play")}
        </Link>
      </div>
    </section>
  );
}
