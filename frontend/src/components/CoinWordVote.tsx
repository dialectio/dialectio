"use client";

import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";

import { useAccount } from "@/components/Account";
import { ShareButton, ShareCall, useCoinReason } from "@/components/CoinShare";
import { Link, usePathname, useRouter } from "@/i18n/navigation";
import {
  type CoinRound,
  currentRound,
  keepVote,
  type SharedWord,
  takeVote,
  voteWord,
} from "@/lib/coin";

/** A shared word's page: vote for it right there (a guest signs in and comes back with the vote
 * counted), then share it. */
export default function CoinWordVote({ word }: { word: SharedWord }) {
  const t = useTranslations("Coin");
  const reason = useCoinReason();
  const router = useRouter();
  const pathname = usePathname();
  const { member } = useAccount();
  const [round, setRound] = useState<CoinRound | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const memberId = member?.id;
  const voting = word.phase === "voting";

  const vote = useCallback(async () => {
    setError(null);
    if (memberId === undefined) {
      keepVote(word.id);
      router.push(`/login?next=${encodeURIComponent(pathname)}`);
      return;
    }
    setBusy(true);
    try {
      setRound(await voteWord(word.id));
    } catch (err) {
      setError(reason(err));
    } finally {
      setBusy(false);
    }
    // `reason` only reads messages
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [memberId, pathname, router, word.id]);

  useEffect(() => {
    if (!voting || memberId === undefined) return;
    let cancelled = false;
    currentRound()
      .then((r) => {
        if (cancelled) return;
        setRound(r);
        // Back from signing in: the vote they had pressed
        if (takeVote() === word.id) void vote();
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [voting, memberId, vote, word.id]);

  const own = round?.words.find((w) => w.id === word.id) ?? null;
  const voted = round?.my_vote === word.id;
  const moving = round !== null && round.my_vote !== null && !voted;
  const known = member !== undefined && (memberId === undefined || round !== null);

  return (
    <div className="space-y-4">
      {word.winner && (
        <ShareButton word={{ id: word.id, word: word.word, mine: false }} won big />
      )}
      {voting &&
        (own && (voted || own.mine) ? (
          <ShareCall
            text={
              voted ? t("votedFor", { word: word.word, count: own.votes ?? 0 }) : t("yoursInVote")
            }
            word={own}
          />
        ) : (
          <button
            type="button"
            onClick={vote}
            disabled={busy || !known}
            className="w-full rounded-lg bg-violet-600 px-5 py-3 text-lg font-semibold break-words text-white hover:bg-violet-700 disabled:opacity-50 sm:w-auto"
          >
            {t(moving ? "moveVote" : "voteFor", { word: word.word })}
          </button>
        ))}
      {voting && member === null && <p className="text-sm opacity-70">{t("voteSignIn")}</p>}
      {error && (
        <p role="alert" className="text-sm text-red-700 dark:text-red-300">
          {error}{" "}
          {member && !member.email_verified && <Link href="/account">{t("profile")}</Link>}
        </p>
      )}
      <Link href="/games/word" className="inline-block font-medium">
        {t(`go.${word.phase}`)} →
      </Link>
    </div>
  );
}
