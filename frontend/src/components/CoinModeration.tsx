"use client";

import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";

import { coinRound, type EditorCoinRound, type EditorCoinWord, moderateCoin } from "@/lib/editor";

/** Editor: reported and hidden words of the game "A word is missing", and its winner. */
export default function CoinModeration({ token }: { token: string }) {
  const t = useTranslations("Editor");
  const [round, setRound] = useState<EditorCoinRound | null>(null);
  const [error, setError] = useState(false);

  const load = useCallback(
    () =>
      coinRound(token)
        .then(setRound)
        .catch(() => setError(true)),
    [token],
  );
  useEffect(() => {
    void load();
  }, [load]);

  const act = async (word: EditorCoinWord, action: "hide" | "restore" | "win") => {
    if (action === "win" && !window.confirm(t("coinWinConfirm", { word: word.word }))) return;
    setError(false);
    try {
      await moderateCoin(token, word.id, action);
      await load();
    } catch {
      setError(true);
    }
  };

  if (!error && (!round || (round.words.length === 0 && round.leaders.length === 0))) return null;
  const row = (word: EditorCoinWord, leading: boolean) => (
    <li key={`${leading}-${word.id}`} className="text-sm">
      <span className="font-semibold">
        {leading && "🏆 "}
        {word.word}
      </span>{" "}
      — {word.explanation}{" "}
      <span className="opacity-60">
        {word.author ?? "—"} · {word.votes}
      </span>
      {word.reasons.map((reason, i) => (
        <div key={i} className="text-xs opacity-80">
          ⚑ {reason || "—"}
        </div>
      ))}
      <div className="mt-1 flex gap-4 text-xs">
        {leading && (
          <button type="button" onClick={() => act(word, "win")} className="font-medium underline">
            {t("coinWin")}
          </button>
        )}
        {(word.hidden || word.reasons.length > 0) && (
          <button type="button" onClick={() => act(word, "restore")} className="underline">
            {t("commentRestore")}
          </button>
        )}
        {!word.hidden && (
          <button type="button" onClick={() => act(word, "hide")} className="underline">
            {t("commentHide")}
          </button>
        )}
      </div>
    </li>
  );
  return (
    <section className="mb-6 rounded-lg border border-amber-500/40 bg-amber-500/5 p-3">
      {error && <p className="text-sm text-red-600">{t("saveError")}</p>}
      {round && (
        <>
          <h2 className="font-semibold">
            {t("coin", { phase: round.phase, count: round.words.length })}
          </h2>
          <p className="mb-2 text-sm opacity-70">{round.situation}</p>
          <ul className="space-y-3">
            {round.leaders.map((w) => row(w, true))}
            {round.words.map((w) => row(w, false))}
          </ul>
        </>
      )}
    </section>
  );
}
