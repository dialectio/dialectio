"use client";

import { useTranslations } from "next-intl";
import { useEffect, useState } from "react";

import { useAccount } from "@/components/Account";
import { useLanguageName } from "@/components/VoiceGame";
import { Link } from "@/i18n/navigation";
import {
  getLeaderboard,
  type LeaderboardEntry,
  VOICE_LANGUAGES,
  type VoiceLanguage,
} from "@/lib/voice";

/** The API sends the top 50, then the member if they are further down */
const TOP = 50;

const pill = (active: boolean) =>
  `rounded-full border px-3 py-1 text-sm ${
    active
      ? "border-violet-600 bg-violet-600 text-white"
      : "border-black/15 hover:bg-black/5 dark:border-white/20 dark:hover:bg-white/10"
  }`;

/** The games' leaderboard: this week or all time, all languages or one. */
export default function Leaderboard() {
  const t = useTranslations("Games");
  const languageName = useLanguageName();
  const { member } = useAccount();
  const [period, setPeriod] = useState<"week" | "all">("week");
  const [language, setLanguage] = useState<VoiceLanguage | null>(null);
  const [entries, setEntries] = useState<LeaderboardEntry[] | null>(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    let cancelled = false;
    getLeaderboard(period, language)
      .then((result) => {
        if (cancelled) return;
        setEntries(result);
        setError(false);
      })
      .catch(() => !cancelled && setError(true));
    return () => {
      cancelled = true;
    };
  }, [period, language, member?.id]);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-2">
        {(["week", "all"] as const).map((p) => (
          <button
            key={p}
            type="button"
            aria-pressed={period === p}
            onClick={() => setPeriod(p)}
            className={pill(period === p)}
          >
            {t(p === "week" ? "thisWeek" : "allTime")}
          </button>
        ))}
      </div>
      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          aria-pressed={language === null}
          onClick={() => setLanguage(null)}
          className={pill(language === null)}
        >
          {t("allLanguages")}
        </button>
        {VOICE_LANGUAGES.map((l) => (
          <button
            key={l}
            type="button"
            aria-pressed={language === l}
            onClick={() => setLanguage(l)}
            className={pill(language === l)}
          >
            {languageName(l)}
          </button>
        ))}
      </div>

      {error && <p className="text-red-700 dark:text-red-300">{t("leaderboardError")}</p>}
      {entries === null && !error && <p className="opacity-70">…</p>}
      {entries && entries.length === 0 && <p className="opacity-70">{t("leaderboardEmpty")}</p>}
      {entries && entries.length > 0 && (
        <ol className="divide-y divide-black/5 rounded-lg border border-black/10 dark:divide-white/10 dark:border-white/15">
          {entries.map((e, i) => (
            <li
              key={`${e.rank}-${i}`}
              className={`flex items-baseline gap-3 px-3 py-2 ${
                e.me ? "bg-violet-500/10 font-semibold" : ""
              } ${i === TOP && e.me ? "border-t-4" : ""}`}
            >
              <span className="w-10 text-right tabular-nums opacity-70">
                {e.rank <= 3 ? ["🥇", "🥈", "🥉"][e.rank - 1] : `${e.rank}.`}
              </span>
              <span className="min-w-0 flex-1 truncate">
                {e.name}
                {e.me && <span className="opacity-70"> · {t("you")}</span>}
              </span>
              <span className="tabular-nums">{t("pointsShort", { points: e.points })}</span>
            </li>
          ))}
        </ol>
      )}
      <p className="text-sm opacity-70">{t("leaderboardNote")}</p>
      {!member && (
        <p className="text-sm">
          {t("leaderboardGuest")}{" "}
          <Link href="/login" className="font-medium underline">
            {t("signIn")}
          </Link>
        </p>
      )}
    </div>
  );
}
