"use client";

import { useLocale, useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";

import Discussion from "@/components/Discussion";
import GuessMap, { type LngLat, type MarkPair } from "@/components/GuessMap";
import { ResultLine, ScoringHelp, useLanguageName, VoiceCardView } from "@/components/VoiceGame";
import { Link, useRouter } from "@/i18n/navigation";
import {
  deleteRecording,
  type GuessResult,
  getRecording,
  LANGUAGE_BOUNDS,
  placeName,
  type RecordingPage,
  reportRecording,
  sendGuess,
} from "@/lib/voice";

/** "Report": someone else's voice, a name or an address, abuse. */
function ReportRecording({ id }: { id: number }) {
  const t = useTranslations("Voice");
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [state, setState] = useState<"idle" | "sending" | "sent" | "error">("idle");
  if (state === "sent") return <p className="text-sm text-green-700 dark:text-green-400">{t("reported")}</p>;
  if (!open) {
    return (
      <button type="button" onClick={() => setOpen(true)} className="text-sm opacity-60 hover:underline">
        {t("report")}
      </button>
    );
  }
  return (
    <form
      className="flex flex-wrap gap-2 text-sm"
      onSubmit={async (e) => {
        e.preventDefault();
        setState("sending");
        try {
          await reportRecording(id, reason.trim());
          setState("sent");
        } catch {
          setState("error");
        }
      }}
    >
      <input
        value={reason}
        onChange={(e) => setReason(e.target.value)}
        maxLength={1000}
        placeholder={t("reportReason")}
        aria-label={t("reportReason")}
        className="min-w-0 flex-1 rounded border border-black/15 bg-transparent px-2 py-1 dark:border-white/20"
      />
      <button
        type="submit"
        disabled={state === "sending"}
        className="rounded border border-current/30 px-2 py-1 disabled:opacity-50"
      >
        {t("reportSend")}
      </button>
      <button type="button" onClick={() => setOpen(false)} className="opacity-60 hover:underline">
        {t("cancel")}
      </button>
      {state === "error" && <span className="text-red-600">{t("error")}</span>}
    </form>
  );
}

/** One recording: anyone can mark it once; the speaker sees how players did. */
export default function VoiceRecordingView({ id }: { id: number }) {
  const t = useTranslations("Voice");
  const locale = useLocale();
  const languageName = useLanguageName();
  const router = useRouter();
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
  const remove = async () => {
    if (!window.confirm(t("deleteConfirm"))) return;
    try {
      await deleteRecording(page.card.id);
      router.push("/account");
    } catch {
      setFailed(true);
    }
  };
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
      {page.mine && page.hidden && (
        <p className="rounded-lg border border-red-500/40 bg-red-500/5 p-3 text-sm">
          {t("hiddenNote")}
        </p>
      )}
      <VoiceCardView card={page.card} />
      {page.mine && page.answer && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-violet-500/30 bg-violet-500/5 p-3 text-sm">
          <p>{t("mine", { place: placeName(page.answer.place_names, locale) })}</p>
          <button
            type="button"
            onClick={remove}
            className="text-red-700 hover:underline dark:text-red-400"
          >
            {t("delete")}
          </button>
        </div>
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
      {!page.mine && <ReportRecording id={page.card.id} />}
      <section className="space-y-1">
        <h2 className="text-lg font-semibold">{t("discussionTitle")}</h2>
        <Discussion thread={{ recordingId: page.card.id }} className="text-sm" />
      </section>
      <ScoringHelp />
    </div>
  );
}
