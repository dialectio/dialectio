"use client";

import { useLocale, useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";

import GuessMap, { type LngLat, type MarkPair } from "@/components/GuessMap";
import { ResultLine, ScoringHelp, useLanguageName, VoiceCardView } from "@/components/VoiceGame";
import { Link } from "@/i18n/navigation";
import {
  type GuessResult,
  getRecording,
  LANGUAGE_BOUNDS,
  placeName,
  type RecordingPage,
  sendGuess,
} from "@/lib/voice";

/** One recording: anyone can mark it once; the speaker sees how players did. */
export default function VoiceRecordingView({ id }: { id: number }) {
  const t = useTranslations("Voice");
  const locale = useLocale();
  const languageName = useLanguageName();
  const [page, setPage] = useState<RecordingPage | null>(null);
  const [failed, setFailed] = useState(false);
  const [mark, setMark] = useState<LngLat | null>(null);
  const [result, setResult] = useState<GuessResult | null>(null);
  const [sending, setSending] = useState(false);

  useEffect(() => {
    getRecording(id)
      .then(setPage)
      .catch(() => setFailed(true));
  }, [id]);

  // A mark from before (this page or a round) counts as the result
  const shown: GuessResult | null = useMemo(
    () =>
      result ??
      (page?.answer && page.mark ? { answer: page.answer, mark: page.mark, repeated: true } : null),
    [result, page],
  );

  const pairs: MarkPair[] = useMemo(() => {
    const answer = shown?.answer ?? page?.answer ?? null;
    const own = shown ? ([shown.mark.lng, shown.mark.lat] as LngLat) : mark;
    return [{ mark: own, answer: answer ? [answer.lng, answer.lat] : null }];
  }, [shown, page, mark]);

  if (failed) return <p>{t("notFound")}</p>;
  if (!page) return <p className="opacity-70">{t("loading")}</p>;

  const canMark = !page.mine && !shown;
  const answerNow = async () => {
    if (!mark) return;
    setSending(true);
    try {
      setResult(await sendGuess(page.card.id, mark[0], mark[1]));
    } catch {
      setFailed(true);
    } finally {
      setSending(false);
    }
  };

  return (
    <div className="space-y-4">
      <p className="text-sm opacity-70">
        {languageName(page.card.language)} · {t("guesses", { count: page.guesses })}
        {page.average_km !== null && <> · {t("average", { km: page.average_km })}</>}
      </p>
      <VoiceCardView card={page.card} />
      {page.mine && page.answer && (
        <p className="rounded-lg border border-violet-500/30 bg-violet-500/5 p-3 text-sm">
          {t("mine", { place: placeName(page.answer.place_names, locale) })}
        </p>
      )}
      {canMark && <p className="text-sm">{t("markHint")}</p>}
      <GuessMap
        bounds={LANGUAGE_BOUNDS[page.card.language]}
        pairs={pairs}
        onMark={canMark ? setMark : undefined}
      />
      {canMark && (
        <button
          type="button"
          onClick={answerNow}
          disabled={!mark || sending}
          className="rounded-md bg-violet-600 px-4 py-2 font-medium text-white hover:bg-violet-700 disabled:opacity-50"
        >
          {t("answer")}
        </button>
      )}
      {shown && <ResultLine result={shown} />}
      <div className="flex flex-wrap gap-4">
        <Link href="/games/voice" className="font-medium underline">
          {t("play")}
        </Link>
        <Link href="/games/voice/record" className="underline">
          {t("recordYours")}
        </Link>
      </div>
      <ScoringHelp />
    </div>
  );
}
