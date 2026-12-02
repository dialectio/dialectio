"use client";

import { useTranslations } from "next-intl";
import { useEffect, useState } from "react";

import { useAccount } from "@/components/Account";
import { getMyScore, type MyScore } from "@/lib/voice";

/** The member's points on the games page. */
export default function GamesScore() {
  const t = useTranslations("Games");
  const { member } = useAccount();
  const [score, setScore] = useState<MyScore | null>(null);

  useEffect(() => {
    if (member) getMyScore().then(setScore).catch(() => setScore(null));
  }, [member]);

  if (!member || !score) return null;
  return (
    <p className="rounded-lg bg-black/5 p-3 dark:bg-white/10">
      {t("yourScore", { points: score.total })}
    </p>
  );
}
