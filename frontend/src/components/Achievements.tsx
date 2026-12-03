"use client";

import { useTranslations } from "next-intl";

import { ACHIEVEMENTS } from "@/lib/voice";

const ICONS: Record<string, string> = {
  first_recording: "🎙️",
  first_from_region: "🚩",
  five_recordings: "📼",
  bullseye: "🎯",
  streak: "🔥",
  region_expert: "🧭",
};

const known = (code: string) => (ACHIEVEMENTS as readonly string[]).includes(code);

/** "🏅 New achievement: Bullseye!" after a mark or a recording. */
export function NewAchievements({ codes }: { codes: string[] | undefined }) {
  const t = useTranslations("Voice");
  const shown = (codes ?? []).filter(known);
  if (shown.length === 0) return null;
  return (
    <div className="space-y-1 rounded-lg border border-amber-500/40 bg-amber-400/10 p-3 text-sm">
      {shown.map((code) => (
        <p key={code}>
          {ICONS[code]} <strong>{t("newAchievement", { name: t(`achievement.${code}.name`) })}</strong>{" "}
          <span className="opacity-80">{t(`achievement.${code}.text`)}</span>
        </p>
      ))}
    </div>
  );
}

/** All achievements, earned ones in colour (the profile). */
export function AchievementList({ earned }: { earned: string[] }) {
  const t = useTranslations("Voice");
  return (
    <ul className="grid gap-2 text-sm sm:grid-cols-2">
      {ACHIEVEMENTS.map((code) => {
        const has = earned.includes(code);
        return (
          <li
            key={code}
            className={`flex gap-2 rounded-lg border p-2 ${
              has
                ? "border-amber-500/40 bg-amber-400/10"
                : "border-black/10 opacity-50 grayscale dark:border-white/15"
            }`}
          >
            <span className="text-xl" aria-hidden>
              {ICONS[code]}
            </span>
            <span>
              <span className="block font-medium">{t(`achievement.${code}.name`)}</span>
              <span className="block text-xs opacity-80">{t(`achievement.${code}.text`)}</span>
            </span>
          </li>
        );
      })}
    </ul>
  );
}
