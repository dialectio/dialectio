"use client";

import { useLocale, useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";

import { useLanguageName } from "@/components/VoiceGame";
import { Link } from "@/i18n/navigation";
import { audioUrl, listMyGuesses, type MyGuess, placeName, type VoiceLanguage } from "@/lib/voice";

const PAGE = 20;

/** The profile's list of recordings the member has marked: to listen to again outside the game,
 * the worst marks first if they want to train their ear. */
export default function MyGuesses() {
  const t = useTranslations("Voice");
  const locale = useLocale();
  const languageName = useLanguageName();
  const [guesses, setGuesses] = useState<MyGuess[] | null>(null);
  const [error, setError] = useState(false);
  const [language, setLanguage] = useState<VoiceLanguage | null>(null);
  const [worstFirst, setWorstFirst] = useState(false);
  const [shown, setShown] = useState(PAGE);

  useEffect(() => {
    listMyGuesses()
      .then(setGuesses)
      .catch(() => setError(true));
  }, []);

  const languages = useMemo(
    () => [...new Set((guesses ?? []).map((g) => g.language))],
    [guesses],
  );
  const list = useMemo(() => {
    const picked = (guesses ?? []).filter((g) => !language || g.language === language);
    return worstFirst
      ? [...picked].sort((a, b) => a.points - b.points || b.distance_km - a.distance_km)
      : picked;
  }, [guesses, language, worstFirst]);

  const date = (iso: string) =>
    new Intl.DateTimeFormat(locale, { dateStyle: "medium" }).format(new Date(iso));
  const chip = (active: boolean) =>
    `rounded-full border px-3 py-0.5 ${
      active
        ? "border-violet-600 bg-violet-600 text-white"
        : "border-black/15 hover:bg-black/5 dark:border-white/20 dark:hover:bg-white/10"
    }`;

  return (
    <div className="space-y-2">
      <h3 className="font-semibold">{t("myGuesses")}</h3>
      {error && <p className="text-sm text-red-700 dark:text-red-300">{t("error")}</p>}
      {guesses && guesses.length === 0 && <p className="text-sm opacity-60">{t("noGuesses")}</p>}
      {guesses && guesses.length > 0 && (
        <>
          <p className="text-sm opacity-70">{t("myGuessesHint")}</p>
          <div className="flex flex-wrap gap-2 text-sm">
            {languages.length > 1 && (
              <>
                <button type="button" onClick={() => setLanguage(null)} className={chip(!language)}>
                  {t("allLanguages")}
                </button>
                {languages.map((code) => (
                  <button
                    key={code}
                    type="button"
                    onClick={() => setLanguage(code)}
                    className={chip(language === code)}
                  >
                    {languageName(code)}
                  </button>
                ))}
              </>
            )}
            <button
              type="button"
              onClick={() => setWorstFirst((w) => !w)}
              className={chip(worstFirst)}
            >
              {t("worstFirst")}
            </button>
          </div>
          <ul className="space-y-3 text-sm">
            {list.slice(0, shown).map((g) => (
              <li key={g.id} className="space-y-1">
                <div className="flex flex-wrap items-baseline gap-x-3">
                  <Link href={`/games/voice/${g.id}`} className="font-medium underline">
                    {placeName(g.place_names, locale)}
                  </Link>
                  <span className="opacity-70">
                    {languageName(g.language)} · {t("distance", { km: g.distance_km })} ·{" "}
                    {t("points", { points: g.points })} · {date(g.created_at)}
                  </span>
                </div>
                <audio controls preload="none" src={audioUrl(g.audio)} className="h-8 w-full" />
              </li>
            ))}
          </ul>
          {list.length > shown && (
            <button
              type="button"
              onClick={() => setShown((n) => n + PAGE)}
              className="text-sm underline"
            >
              {t("showMore", { count: list.length - shown })}
            </button>
          )}
        </>
      )}
    </div>
  );
}
