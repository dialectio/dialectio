"use client";

import { useLocale, useTranslations } from "next-intl";
import { type FormEvent, useCallback, useEffect, useMemo, useState } from "react";

import { useAccount } from "@/components/Account";
import Captcha from "@/components/Captcha";
import CoinMap from "@/components/CoinMap";
import { ShareButton, ShareCall, useCoinReason } from "@/components/CoinShare";
import PlacePicker, { type Where } from "@/components/PlacePicker";
import { Link, usePathname, useRouter } from "@/i18n/navigation";
import {
  type CoinRound,
  type CoinWord,
  currentRound,
  keepVote,
  MAX_EXPLANATION,
  MAX_WORD,
  proposeWord,
  reportWord,
  shuffled,
  takeVote,
  voteWord,
  withdrawWord,
} from "@/lib/coin";

const FIELD =
  "w-full rounded-md border border-black/15 bg-transparent px-3 py-2 dark:border-white/20";
const BUTTON =
  "rounded-md bg-violet-600 px-4 py-2 font-medium text-white hover:bg-violet-700 disabled:opacity-50";

const MEDALS = ["🥇", "🥈", "🥉"];

/** The medal of each word by its votes: equal votes share one, no votes get none. */
function medalsOf(words: CoinWord[]): Map<number, string> {
  const scores = [...new Set(words.map((w) => w.votes ?? 0))]
    .filter((votes) => votes > 0)
    .sort((a, b) => b - a);
  return new Map(
    words.flatMap((w) => {
      const medal = MEDALS[scores.indexOf(w.votes ?? 0)];
      return medal ? [[w.id, medal] as const] : [];
    }),
  );
}

function WordRow({
  word,
  round,
  medal,
  most,
  justVoted,
  canReport,
  onVote,
  onRound,
}: {
  word: CoinWord;
  round: CoinRound;
  /** 🥇🥈🥉 once the vote is over */
  medal?: string;
  /** The leader's votes, for the length of the bars */
  most: number;
  /** The member has just voted for it: the call to share goes here, where they are looking */
  justVoted: boolean;
  canReport: boolean;
  onVote: (id: number) => void;
  onRound: (round: CoinRound) => void;
}) {
  const t = useTranslations("Coin");
  const reason = useCoinReason();
  const [reporting, setReporting] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const chosen = round.my_vote === word.id;

  const report = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const text = String(new FormData(e.currentTarget).get("reason") ?? "");
    try {
      await reportWord(word.id, text);
      setNote(t("reported"));
      setReporting(false);
    } catch (error) {
      setNote(reason(error));
    }
  };

  const withdraw = async () => {
    if (!window.confirm(t("withdrawConfirm", { word: word.word }))) return;
    try {
      onRound(await withdrawWord(word.id));
    } catch (error) {
      setNote(reason(error));
    }
  };

  return (
    <li
      className={`rounded-lg border p-3 ${
        chosen ? "border-violet-600 bg-violet-500/10" : "border-black/10 dark:border-white/15"
      }`}
    >
      <div className="flex items-start gap-3">
        <div className="min-w-0 flex-1">
          <p className="font-serif text-xl font-semibold break-words">
            {medal && `${medal} `}
            {word.word}
          </p>
          <p className="text-sm break-words">{word.explanation}</p>
          <p className="text-xs opacity-60">
            {word.author ?? t("noAuthor")}
            {word.place && ` · ${word.place}`}
            {word.mine && ` · ${t("yours")}`}
          </p>
        </div>
        <div className="shrink-0 text-right">
          {word.votes !== null && (
            <p className="text-sm font-semibold">{t("votes", { count: word.votes })}</p>
          )}
          {round.phase === "voting" && !word.mine && (
            <button
              type="button"
              onClick={() => onVote(word.id)}
              disabled={chosen}
              className={
                chosen
                  ? "text-sm font-medium text-violet-700 dark:text-violet-300"
                  : "rounded-md bg-violet-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-violet-700"
              }
            >
              {chosen ? t("yourVote") : t("vote")}
            </button>
          )}
        </div>
      </div>
      {word.votes !== null && (
        <div aria-hidden="true" className="mt-2 h-2 rounded-full bg-black/5 dark:bg-white/10">
          <div
            className={`h-full rounded-full ${medal === MEDALS[0] ? "bg-amber-500" : "bg-violet-500"}`}
            style={{ width: `${most > 0 ? (100 * word.votes) / most : 0}%` }}
          />
        </div>
      )}
      {justVoted && (
        <div className="mt-3">
          <ShareCall
            text={t("votedFor", { word: word.word, count: word.votes ?? 0 })}
            word={word}
          />
        </div>
      )}
      <div className="mt-1 flex flex-wrap gap-x-4 text-xs opacity-70">
        <ShareButton word={word} />
        {word.mine && round.phase === "proposing" && (
          <button type="button" onClick={withdraw} className="hover:underline">
            {t("withdraw")}
          </button>
        )}
        {canReport && !word.mine && !reporting && !note && (
          <button type="button" onClick={() => setReporting(true)} className="hover:underline">
            {t("report")}
          </button>
        )}
        {note && <span role="status">{note}</span>}
      </div>
      {reporting && (
        <form onSubmit={report} className="mt-2 flex flex-wrap gap-2 text-sm">
          <input
            name="reason"
            maxLength={500}
            placeholder={t("reportReason")}
            aria-label={t("reportReason")}
            className="min-w-0 flex-1 rounded border border-black/15 bg-transparent px-2 py-1 dark:border-white/20"
          />
          <button type="submit" className="rounded bg-red-700 px-2 py-1 text-white">
            {t("reportSend")}
          </button>
          <button type="button" onClick={() => setReporting(false)} className="opacity-70">
            {t("cancel")}
          </button>
        </form>
      )}
    </li>
  );
}

function ProposeForm({
  round,
  onAdded,
}: {
  round: CoinRound;
  onAdded: (round: CoinRound) => void;
}) {
  const t = useTranslations("Coin");
  const reason = useCoinReason();
  const [word, setWord] = useState("");
  const [explanation, setExplanation] = useState("");
  const [withPlace, setWithPlace] = useState(false);
  const [where, setWhere] = useState<Where | null>(null);
  const [printOk, setPrintOk] = useState(false);
  const [captcha, setCaptcha] = useState("");
  const [captchaRound, setCaptchaRound] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    const place = withPlace ? where : null;
    try {
      onAdded(
        await proposeWord({
          round_id: round.id,
          word,
          explanation,
          settlement_id: place?.kind === "settlement" ? place.settlement.id : null,
          region: place?.kind === "region" ? place.region.code : "",
          print_ok: printOk,
          captcha,
        }),
      );
      setWord("");
      setExplanation("");
    } catch (err) {
      setError(reason(err));
    } finally {
      setBusy(false);
      setCaptchaRound((n) => n + 1);
    }
  };

  if (round.words_left === 0) return <p className="text-sm opacity-80">{t("noneLeft")}</p>;
  return (
    <form
      onSubmit={submit}
      className="space-y-3 rounded-lg border border-violet-500/40 bg-violet-500/5 p-4"
    >
      <label className="block text-sm font-medium">
        {t("yourWord")}
        <input
          value={word}
          onChange={(e) => setWord(e.target.value)}
          required
          minLength={3}
          maxLength={MAX_WORD}
          autoComplete="off"
          className={`${FIELD} mt-1 font-serif text-xl`}
        />
      </label>
      <label className="block text-sm font-medium">
        {t("explanation")}
        <input
          value={explanation}
          onChange={(e) => setExplanation(e.target.value)}
          required
          minLength={3}
          maxLength={MAX_EXPLANATION}
          placeholder={t("explanationHint")}
          autoComplete="off"
          className={`${FIELD} mt-1 font-normal`}
        />
      </label>
      <label className="flex gap-2 text-sm">
        <input type="checkbox" checked={withPlace} onChange={(e) => setWithPlace(e.target.checked)} />
        {t("withPlace")}
      </label>
      {withPlace && <PlacePicker regionCode={null} value={where} onChange={setWhere} />}
      <label className="flex gap-2 text-sm">
        <input type="checkbox" checked={printOk} onChange={(e) => setPrintOk(e.target.checked)} />
        {t("printOk")}
      </label>
      <Captcha onToken={setCaptcha} resetKey={captchaRound} />
      {error && (
        <p role="alert" className="text-sm text-red-700 dark:text-red-300">
          {error}
        </p>
      )}
      <div className="flex flex-wrap items-center gap-3">
        <button type="submit" disabled={busy} className={BUTTON}>
          {t("propose")}
        </button>
        <span className="text-xs opacity-60">{t("wordsLeft", { count: round.words_left })}</span>
      </div>
      <p className="text-xs opacity-60">{t("publicNote")}</p>
    </form>
  );
}

/** A round of "A word is missing": the situation, its map, and what its stage asks for. */
export default function CoinGame() {
  const t = useTranslations("Coin");
  const locale = useLocale();
  const reason = useCoinReason();
  const router = useRouter();
  const pathname = usePathname();
  const { member } = useAccount();
  const [round, setRound] = useState<CoinRound | null>(null);
  const [failed, setFailed] = useState<"none" | "error" | null>(null);
  const [error, setError] = useState<string | null>(null);
  // During the vote the form waits behind a button: voting comes first there
  const [adding, setAdding] = useState(false);
  // What the member just did, with a call to share it
  const [done, setDone] = useState<"voted" | "added" | null>(null);
  const memberId = member?.id;

  const vote = useCallback(
    async (id: number) => {
      setError(null);
      if (memberId === undefined) {
        keepVote(id);
        router.push(`/login?next=${encodeURIComponent(pathname)}`);
        return;
      }
      try {
        setRound(await voteWord(id));
        setDone("voted");
      } catch (err) {
        setError(reason(err));
      }
    },
    // `reason` only reads messages
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [memberId, pathname, router],
  );

  useEffect(() => {
    if (member === undefined) return; // still loading: the round depends on who asks
    let cancelled = false;
    currentRound()
      .then((r) => {
        if (cancelled) return;
        setRound(r);
        // Back from signing in: the vote they had pressed
        const kept = memberId === undefined ? null : takeVote();
        if (kept !== null && r.phase === "voting") void vote(kept);
      })
      .catch(
        (e: Error) => !cancelled && setFailed(e.message === "no_round" ? "none" : "error"),
      );
    return () => {
      cancelled = true;
    };
  }, [member, memberId, vote]);

  const languageNames = useMemo(
    () => new Intl.DisplayNames([locale], { type: "language" }),
    [locale],
  );
  const words = useMemo(() => {
    if (!round) return [];
    if (round.phase === "proposing") return round.words;
    const order = shuffled(round.words);
    return round.phase === "voting" ? order : order.sort((a, b) => (b.votes ?? 0) - (a.votes ?? 0));
  }, [round]);

  if (failed) return <p>{t(failed === "none" ? "noRound" : "errors.other")}</p>;
  if (!round) return <p className="opacity-70">{t("loading")}</p>;

  const date = (iso: string) =>
    new Intl.DateTimeFormat(locale, { day: "numeric", month: "long" }).format(new Date(iso));
  const capitalized = (name: string) =>
    name.charAt(0).toLocaleUpperCase(locale) + name.slice(1);
  const winner = round.winner;
  const over = round.phase === "counting" || round.phase === "finished";
  const medals = over ? medalsOf(round.words) : new Map<number, string>();
  const most = Math.max(0, ...round.words.map((w) => w.votes ?? 0));
  // The member's new word, to share (the newest of theirs: the list has it first)
  const added = done === "added" ? round.words.find((w) => w.mine) : undefined;

  return (
    <div className="space-y-5">
      <section className="rounded-lg border border-amber-500/40 bg-amber-400/10 p-4">
        <p className="text-sm opacity-70">{t("situation")}</p>
        <p className="font-serif text-2xl font-semibold">{round.situation}</p>
        {round.foreign_words.map((w) => (
          <p key={w.word} className="mt-2 text-sm">
            {t.rich("foreign", {
              language: capitalized(languageNames.of(w.language) ?? w.language),
              word: w.word,
              literal: w.literal,
              link: (chunks) => (
                <a href={w.source_url} target="_blank" rel="noopener noreferrer">
                  {chunks}
                </a>
              ),
            })}
          </p>
        ))}
      </section>

      {winner && (
        <section className="rounded-lg border border-violet-500/40 bg-violet-500/10 p-4">
          <p className="text-sm opacity-70">{t("winner")}</p>
          <p className="font-serif text-3xl font-semibold break-words">✨ {winner.word}</p>
          <p className="text-sm">
            {[winner.author ?? t("noAuthor"), winner.place, t("votes", { count: winner.votes })]
              .filter(Boolean)
              .join(" · ")}
          </p>
          <div className="mt-3">
            <ShareButton word={{ id: winner.id, word: winner.word, mine: false }} won big />
          </div>
        </section>
      )}

      <CoinMap foreign={round.foreign_words} winner={winner} />
      <p className="text-xs opacity-60">{t("mapNote")}</p>

      <p className="font-medium" role="status">
        {round.phase === "proposing" &&
          (round.words_needed > 0
            ? t("proposingNeeds", {
                date: date(round.proposals_until),
                count: round.words_needed,
              })
            : t("proposingUntil", { date: date(round.proposals_until) }))}
        {round.phase === "voting" &&
          round.voting_until &&
          (round.votes_needed > 0
            ? t("votingNeeds", { date: date(round.voting_until), count: round.votes_needed })
            : t("votingUntil", { date: date(round.voting_until) }))}
        {round.phase === "counting" && t("counting")}
        {round.phase === "finished" && t("finished")}
      </p>

      {member && !member.email_verified && round.phase !== "finished" && (
        <p className="rounded-lg border border-amber-500/40 bg-amber-400/10 p-3 text-sm">
          {t("errors.email_not_verified")} <Link href="/account">{t("profile")}</Link>
        </p>
      )}
      {round.takes_words &&
        (member ? (
          member.email_verified &&
          (round.phase === "proposing" || adding ? (
            <ProposeForm
              round={round}
              onAdded={(r) => {
                setRound(r);
                setAdding(false);
                setDone("added");
              }}
            />
          ) : (
            <button
              type="button"
              onClick={() => setAdding(true)}
              className="w-full rounded-lg border-2 border-dashed border-violet-500/60 px-4 py-3 font-medium text-violet-800 hover:bg-violet-500/10 dark:text-violet-300"
            >
              {t("addOwn")}
            </button>
          ))
        ) : (
          <Link
            href={`/login?next=${encodeURIComponent(pathname)}`}
            className={`${BUTTON} inline-block !no-underline`}
          >
            {t("signInToPropose")}
          </Link>
        ))}
      {round.phase === "voting" && round.words_until && (
        <p className="-mt-2 text-sm opacity-70">
          {round.takes_words
            ? t("wordsUntil", { date: date(round.words_until) })
            : t("wordsClosed")}
        </p>
      )}
      {round.phase === "voting" && round.my_vote === null && (
        <p className="text-sm opacity-80">{t("votesHidden")}</p>
      )}
      {error && (
        <p role="alert" className="text-sm text-red-700 dark:text-red-300">
          {error}
        </p>
      )}

      {added && <ShareCall text={t("addedCall", { word: added.word })} word={added} />}

      <section>
        <h2 className="!mt-0">{t("words", { count: round.words.length })}</h2>
        {round.words.length === 0 && <p className="mt-2 text-sm opacity-80">{t("beFirst")}</p>}
        <ul className="mt-3 space-y-2">
          {words.map((word) => (
            <WordRow
              key={word.id}
              word={word}
              round={round}
              medal={medals.get(word.id)}
              most={most}
              justVoted={done === "voted" && round.my_vote === word.id}
              canReport={Boolean(member?.email_verified)}
              onVote={vote}
              onRound={setRound}
            />
          ))}
        </ul>
        {round.examples.length > 0 && (
          <p className="mt-3 text-sm opacity-70">
            {t("examples")}{" "}
            {round.examples.map((e) => `${e.word} (${e.explanation})`).join(", ")}
          </p>
        )}
      </section>

      {round.winners > 0 && (
        <p>
          <Link href="/games/word/winners">{t("winnersLink")}</Link>
        </p>
      )}

      <details className="text-sm">
        <summary className="cursor-pointer opacity-70">{t("rulesTitle")}</summary>
        <ul className="mt-2 list-disc space-y-1 pl-5">
          {(["one", "votes", "reports", "separate", "account"] as const).map((rule) => (
            <li key={rule}>{t(`rules.${rule}`)}</li>
          ))}
        </ul>
      </details>
    </div>
  );
}
