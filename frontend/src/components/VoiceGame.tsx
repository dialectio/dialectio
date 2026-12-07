"use client";

import { useLocale, useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useState } from "react";

import { useAccount } from "@/components/Account";
import { NewAchievements } from "@/components/Achievements";
import GuessMap, { type LngLat, type MarkPair } from "@/components/GuessMap";
import { Link } from "@/i18n/navigation";
import {
  audioUrl,
  COUNTRY_BONUS,
  defaultLanguage,
  type GuessResult,
  LANGUAGE_BOUNDS,
  loadRound,
  placeName,
  sceneImage,
  sendGuess,
  STEPS,
  type VoiceCard,
  type VoiceCredit,
  type VoiceLanguage,
  VOICE_LANGUAGES,
} from "@/lib/voice";

/** "Ukrainian", "англійська" ...: the language's own name in the interface language. */
export function useLanguageName() {
  const locale = useLocale();
  const names = useMemo(() => new Intl.DisplayNames([locale], { type: "language" }), [locale]);
  return (language: string) => {
    const name = names.of(ISO_639_1[language] ?? language) ?? language;
    return name.charAt(0).toLocaleUpperCase(locale) + name.slice(1);
  };
}

const ISO_639_1: Record<string, string> = {
  ukr: "uk",
  eng: "en",
  pol: "pl",
  deu: "de",
  spa: "es",
  fra: "fr",
};

export function LanguagePicker({
  value,
  onChange,
}: {
  value: VoiceLanguage;
  onChange: (language: VoiceLanguage) => void;
}) {
  const languageName = useLanguageName();
  return (
    <div className="flex flex-wrap gap-2">
      {VOICE_LANGUAGES.map((language) => (
        <button
          key={language}
          type="button"
          onClick={() => onChange(language)}
          aria-pressed={language === value}
          className={`rounded-full border px-3 py-1 text-sm ${
            language === value
              ? "border-violet-600 bg-violet-600 text-white"
              : "border-black/15 hover:bg-black/5 dark:border-white/20 dark:hover:bg-white/10"
          }`}
        >
          {languageName(language)}
        </button>
      ))}
    </div>
  );
}

/** The picture and the voice describing it; an archive recording has no picture but a credit. */
export function VoiceCardView({ card }: { card: VoiceCard }) {
  const t = useTranslations("Voice");
  return (
    <div className="space-y-2">
      {card.scene ? (
        /* eslint-disable-next-line @next/next/no-img-element -- a small static SVG */
        <img
          src={sceneImage(card.scene)}
          alt={t(`scene.${card.scene}`)}
          className="aspect-[8/5] w-full rounded-lg border border-black/10 dark:border-white/15"
        />
      ) : (
        <div className="flex items-center gap-3 rounded-lg border border-sky-500/30 bg-sky-500/5 p-4">
          <span aria-hidden="true" className="text-3xl">
            🎧
          </span>
          <p className="text-sm">{t(card.credit?.words ? "archiveWordsCard" : "archiveCard")}</p>
        </div>
      )}
      <audio key={card.id} controls preload="none" src={audioUrl(card.audio)} className="w-full" />
      {card.credit && <CreditLine credit={card.credit} />}
    </div>
  );
}

/** "Recording: author · license"; before the mark the author is still hidden. */
function CreditLine({ credit }: { credit: VoiceCredit }) {
  const t = useTranslations("Voice");
  return (
    <p className="text-xs opacity-70">
      {credit.author ? t("credit", { author: credit.author }) : t("creditAfterAnswer")} ·{" "}
      {credit.license_url ? (
        <a href={credit.license_url} target="_blank" rel="noopener noreferrer" className="underline">
          {credit.license}
        </a>
      ) : (
        credit.license
      )}
    </p>
  );
}

/** "Lviv (Lviv Oblast) · 470 km · +35" after a mark. */
export function ResultLine({ result }: { result: GuessResult }) {
  const t = useTranslations("Voice");
  const locale = useLocale();
  const place = placeName(result.answer.place_names, locale);
  const region = placeName(result.answer.region_names, locale);
  return (
    <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/5 p-3">
      <p>
        {t("from")} <strong>{place}</strong>
        {region !== place && <span className="opacity-70"> ({region})</span>}
      </p>
      <p className="text-sm">
        {t("distance", { km: Math.round(result.mark.distance_km) })} ·{" "}
        <strong className="text-violet-700 dark:text-violet-300">
          {t("points", { points: result.mark.points })}
        </strong>
        {result.repeated && <span className="opacity-70"> · {t("repeated")}</span>}
      </p>
      {result.answer.source_url && (
        <p className="text-sm">
          <a href={result.answer.source_url} target="_blank" rel="noopener noreferrer" className="underline">
            {/* a Lingua Libre speaker's Commons category, else the video's file page */}
            {t(result.answer.source_url.includes("Lingua_Libre") ? "archiveWordsSource" : "archiveSource")}
          </a>
        </p>
      )}
      {result.answer.credit && (
        <div className="mt-1">
          <CreditLine credit={result.answer.credit} />
        </div>
      )}
      {result.achievements && result.achievements.length > 0 && (
        <div className="mt-2">
          <NewAchievements codes={result.achievements} />
        </div>
      )}
    </div>
  );
}

export function ScoringHelp() {
  const t = useTranslations("Voice");
  return (
    <details className="text-sm">
      <summary className="cursor-pointer opacity-70">{t("scoringTitle")}</summary>
      <ul className="mt-2 space-y-0.5">
        {STEPS.map(([km, points]) => (
          <li key={km}>{t("scoringStep", { km, points })}</li>
        ))}
        <li>{t("scoringCountry", { points: COUNTRY_BONUS })}</li>
      </ul>
      <p className="mt-2 opacity-70">{t("scoringScale")}</p>
    </details>
  );
}

type Phase = "loading" | "error" | "empty" | "playing" | "done";

/** A round of the game: ROUND_SIZE recordings of one language, a mark for each, a summary. */
export default function VoiceGame() {
  const t = useTranslations("Voice");
  const locale = useLocale();
  const { member } = useAccount();
  const [language, setLanguage] = useState<VoiceLanguage>(() => defaultLanguage(locale));
  const [cards, setCards] = useState<VoiceCard[]>([]);
  const [index, setIndex] = useState(0);
  const [phase, setPhase] = useState<Phase>("loading");
  const [mark, setMark] = useState<LngLat | null>(null);
  const [results, setResults] = useState<GuessResult[]>([]);
  const [sending, setSending] = useState(false);

  const load = useCallback((lang: VoiceLanguage) => {
    loadRound(lang)
      .then((r) => {
        setCards(r.cards);
        setPhase(r.cards.length > 0 ? "playing" : "empty");
      })
      .catch(() => setPhase("error"));
  }, []);

  /** A new round, in `lang` (another language, "play again", "try again"). */
  const start = (lang: VoiceLanguage) => {
    setLanguage(lang);
    setPhase("loading");
    setIndex(0);
    setMark(null);
    setResults([]);
    load(lang);
  };

  // The first round, in the interface's language
  useEffect(() => load(language), [load]); // eslint-disable-line react-hooks/exhaustive-deps

  const card = cards[index];
  const result = results[index] ?? null;
  const total = results.reduce((sum, r) => sum + r.mark.points, 0);

  const answer = async () => {
    if (!card || !mark) return;
    setSending(true);
    try {
      const r = await sendGuess(card.id, mark[0], mark[1]);
      setResults((all) => [...all, r]);
    } catch {
      setPhase("error");
    } finally {
      setSending(false);
    }
  };

  const next = () => {
    setMark(null);
    if (index + 1 < cards.length) setIndex(index + 1);
    else setPhase("done");
  };

  const pairs: MarkPair[] = useMemo(() => {
    if (phase === "done") {
      return results.map((r) => ({
        mark: [r.mark.lng, r.mark.lat],
        answer: [r.answer.lng, r.answer.lat],
      }));
    }
    return [
      {
        mark: result ? [result.mark.lng, result.mark.lat] : mark,
        answer: result ? [result.answer.lng, result.answer.lat] : null,
      },
    ];
  }, [phase, results, result, mark]);

  const share = async () => {
    const url = `${window.location.origin}/${locale}/games/voice/result/${total}-${results.length}`;
    const text = t("shareText", { points: total, count: results.length });
    try {
      if (navigator.share) await navigator.share({ text, url });
      else await navigator.clipboard.writeText(`${text} ${url}`);
    } catch {
      // the visitor closed the share sheet
    }
  };

  return (
    <div className="space-y-5">
      <p>{t("intro")}</p>
      <LanguagePicker value={language} onChange={start} />

      {phase === "loading" && <p className="opacity-70">{t("loading")}</p>}
      {phase === "error" && (
        <p className="text-red-700 dark:text-red-300">
          {t("error")}{" "}
          <button type="button" className="underline" onClick={() => start(language)}>
            {t("again")}
          </button>
        </p>
      )}
      {phase === "empty" && (
        <div className="rounded-lg border border-amber-500/40 bg-amber-400/10 p-4">
          <p>{t("empty")}</p>
          <Link href="/games/voice/record" className="mt-2 inline-block font-medium underline">
            {t("recordYours")}
          </Link>
        </div>
      )}

      {phase === "playing" && card && (
        <section className="space-y-3">
          <p className="text-sm opacity-70">
            {t("progress", { n: index + 1, of: cards.length })} ·{" "}
            {t("points", { points: total })}
          </p>
          <VoiceCardView card={card} />
          <p className="text-sm">{result ? t("seeAnswer") : t("markHint")}</p>
          <GuessMap
            bounds={LANGUAGE_BOUNDS[language]}
            pairs={pairs}
            onMark={result ? undefined : setMark}
          />
          {result ? (
            <>
              <ResultLine result={result} />
              <div className="flex flex-wrap items-center gap-3">
                <button
                  type="button"
                  onClick={next}
                  className="rounded-md bg-violet-600 px-4 py-2 font-medium text-white hover:bg-violet-700"
                >
                  {index + 1 < cards.length ? t("next") : t("summary")}
                </button>
                <Link href={`/games/voice/${card.id}`} className="text-sm underline">
                  {t("discuss")}
                </Link>
              </div>
            </>
          ) : (
            <button
              type="button"
              onClick={answer}
              disabled={!mark || sending}
              className="rounded-md bg-violet-600 px-4 py-2 font-medium text-white hover:bg-violet-700 disabled:opacity-50"
            >
              {t("answer")}
            </button>
          )}
        </section>
      )}

      {phase === "done" && (
        <section className="space-y-3">
          <h2 className="text-xl font-semibold">
            {t("total", { points: total, count: results.length })}
          </h2>
          <GuessMap bounds={LANGUAGE_BOUNDS[language]} pairs={pairs} />
          <ol className="space-y-1 text-sm">
            {results.map((r, i) => (
              <li key={cards[i]?.id ?? i}>
                {i + 1}. {placeName(r.answer.place_names, locale)} —{" "}
                {t("distance", { km: Math.round(r.mark.distance_km) })},{" "}
                {t("points", { points: r.mark.points })}{" "}
                {cards[i] && (
                  <Link href={`/games/voice/${cards[i].id}`} className="underline opacity-70">
                    {t("discuss")}
                  </Link>
                )}
              </li>
            ))}
          </ol>
          {!member && (
            <p className="rounded-lg border border-violet-500/30 bg-violet-500/5 p-3 text-sm">
              {t("guestHint")}{" "}
              <Link href="/login" className="font-medium underline">
                {t("signIn")}
              </Link>
            </p>
          )}
          <div className="flex flex-wrap gap-3">
            <button
              type="button"
              onClick={() => start(language)}
              className="rounded-md bg-violet-600 px-4 py-2 font-medium text-white hover:bg-violet-700"
            >
              {t("playAgain")}
            </button>
            <button
              type="button"
              onClick={share}
              className="rounded-md border border-black/15 px-4 py-2 dark:border-white/20"
            >
              {t("share")}
            </button>
            <Link href="/games/voice/record" className="self-center text-sm underline">
              {t("recordYours")}
            </Link>
          </div>
        </section>
      )}

      <ScoringHelp />
    </div>
  );
}
