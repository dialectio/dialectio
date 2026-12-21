"use client";

import { useLocale, useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useState } from "react";

import { useAccount } from "@/components/Account";
import GuessMap, { type LngLat, type MarkPair } from "@/components/GuessMap";
import {
  ResultLine,
  ScoringHelp,
  useLanguageName,
  VoiceCardView,
} from "@/components/VoiceGame";
import { Link } from "@/i18n/navigation";
import {
  closenessBar,
  type Daily,
  loadDaily,
  remember,
  streak,
  untilNext,
} from "@/lib/daily";
import { type GuessResult, LANGUAGE_BOUNDS, sendGuess } from "@/lib/voice";

type Phase = "loading" | "error" | "empty" | "ready";

/** The voice of the day: one recording for everyone, one mark, how the player did against
 * the others, the streak and a result to share. */
export default function DailyVoice() {
  const t = useTranslations("Daily");
  const tv = useTranslations("Voice");
  const locale = useLocale();
  const languageName = useLanguageName();
  const { member } = useAccount();
  const [daily, setDaily] = useState<Daily | null>(null);
  const [phase, setPhase] = useState<Phase>("loading");
  const [mark, setMark] = useState<LngLat | null>(null);
  const [result, setResult] = useState<GuessResult | null>(null);
  const [sending, setSending] = useState(false);
  const [copied, setCopied] = useState(false);

  const load = useCallback(() => {
    loadDaily()
      .then((d) => {
        setDaily(d);
        if (d.mark) remember(d.day, d.mark.points);
        setPhase("ready");
      })
      .catch((e: Error) => setPhase(e.message === "404" ? "empty" : "error"));
  }, []);

  useEffect(load, [load]);

  const answer = async () => {
    if (!daily || !mark) return;
    setSending(true);
    try {
      setResult(await sendGuess(daily.card.id, mark[0], mark[1]));
      load(); // today's players and the comparison
    } catch {
      setPhase("error");
    } finally {
      setSending(false);
    }
  };

  // The mark from the server (a reload, another visit) or the one just sent
  const done: GuessResult | null = useMemo(
    () =>
      result ??
      (daily?.mark && daily.answer
        ? { answer: daily.answer, mark: daily.mark, repeated: false }
        : null),
    [result, daily],
  );

  const pairs: MarkPair[] = useMemo(() => {
    if (daily?.mine && daily.answer) {
      return [{ mark: null, answer: [daily.answer.lng, daily.answer.lat] }];
    }
    return [
      {
        mark: done ? [done.mark.lng, done.mark.lat] : mark,
        answer: done ? [done.answer.lng, done.answer.lat] : null,
      },
    ];
  }, [daily, done, mark]);

  if (phase === "loading") return <p className="opacity-70">{tv("loading")}</p>;
  if (phase === "empty") return <p>{t("empty")}</p>;
  if (phase === "error" || !daily) {
    return (
      <p className="text-red-700 dark:text-red-300">
        {tv("error")}{" "}
        <button type="button" className="underline" onClick={load}>
          {tv("again")}
        </button>
      </p>
    );
  }

  const days = streak(daily.day);
  const next = untilNext();

  const share = async () => {
    if (!done) return;
    const url = `${window.location.origin}/${locale}/games/daily`;
    const lines = [
      t("shareTitle", { number: daily.number }),
      `${closenessBar(done.mark.points)} ${tv("distance", { km: Math.round(done.mark.distance_km) })}`,
      ...(days > 1 ? [t("streak", { days })] : []),
    ];
    const text = lines.join("\n");
    try {
      if (navigator.share) await navigator.share({ text, url });
      else {
        await navigator.clipboard.writeText(`${text}\n${url}`);
        setCopied(true);
      }
    } catch {
      // the visitor closed the share sheet
    }
  };

  return (
    <div className="space-y-4">
      <p>{t("intro")}</p>
      <p className="text-sm opacity-70">
        {t("number", { number: daily.number })} · {t("language", { language: languageName(daily.card.language) })}
        {days > 0 && <> · {t("streak", { days })}</>}
      </p>
      <VoiceCardView card={done ? { ...daily.card, credit: done.answer.credit } : daily.card} />

      {daily.mine ? (
        <p className="rounded-lg border border-violet-500/30 bg-violet-500/5 p-3">{t("mine")}</p>
      ) : (
        !done && <p className="text-sm">{tv("markHint")}</p>
      )}
      <GuessMap
        bounds={LANGUAGE_BOUNDS[daily.card.language]}
        pairs={pairs}
        onMark={done || daily.mine ? undefined : setMark}
      />

      {!done && !daily.mine && (
        <button
          type="button"
          onClick={answer}
          disabled={!mark || sending}
          className="rounded-md bg-violet-600 px-4 py-2 font-medium text-white hover:bg-violet-700 disabled:opacity-50"
        >
          {tv("answer")}
        </button>
      )}

      {done && (
        <section className="space-y-3">
          <ResultLine result={{ ...done, repeated: false }} />
          <p className="text-2xl" aria-hidden="true">
            {closenessBar(done.mark.points)}
          </p>
          <ul className="space-y-0.5 text-sm">
            <li>{t("players", { count: daily.players })}</li>
            {daily.average_km !== null && <li>{t("average", { km: daily.average_km })}</li>}
            <li>
              {daily.better_than !== null
                ? t("betterThan", { percent: daily.better_than })
                : t("firstToday")}
            </li>
            <li className="opacity-70">{t("next", next)}</li>
          </ul>
          {!member && (
            <p className="rounded-lg border border-violet-500/30 bg-violet-500/5 p-3 text-sm">
              {tv("guestHint")}{" "}
              <Link href="/login" className="font-medium underline">
                {tv("signIn")}
              </Link>
            </p>
          )}
          <div className="flex flex-wrap items-center gap-3">
            <button
              type="button"
              onClick={share}
              className="rounded-md bg-violet-600 px-4 py-2 font-medium text-white hover:bg-violet-700"
            >
              {copied ? t("copied") : t("share")}
            </button>
            <Link
              href="/games/voice"
              className="rounded-md border border-black/15 px-4 py-2 !no-underline dark:border-white/20"
            >
              {t("more")}
            </Link>
            <Link href={`/games/voice/${daily.card.id}`} className="text-sm underline">
              {tv("discuss")}
            </Link>
          </div>
        </section>
      )}

      <ScoringHelp />
    </div>
  );
}
