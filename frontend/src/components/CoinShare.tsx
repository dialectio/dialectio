"use client";

import { useLocale, useTranslations } from "next-intl";
import { useState } from "react";

import { AccountError } from "@/lib/account";
import type { CoinWord } from "@/lib/coin";

/** The API's reason as a message of the game. */
export function useCoinReason() {
  const t = useTranslations("Coin");
  return (error: unknown) => {
    const code = error instanceof AccountError ? error.message : "";
    if (code.startsWith("Too many")) return t("errors.tooMany");
    return t.has(`errors.${code}`) ? t(`errors.${code}`) : t("errors.other");
  };
}

/** "I coined «горесало». Vote!": the phone's share sheet, else the text goes to the clipboard.
 * `big` where sharing is the next thing to do: after a vote, a new word, a win. */
export function ShareButton({
  word,
  won = false,
  big = false,
}: {
  word: Pick<CoinWord, "id" | "word" | "mine">;
  won?: boolean;
  big?: boolean;
}) {
  const t = useTranslations("Coin");
  const locale = useLocale();
  const [copied, setCopied] = useState(false);
  const share = async () => {
    const url = `${window.location.origin}/${locale}/games/word/${word.id}`;
    const text = t(won ? "shareWon" : word.mine ? "shareMine" : "shareOther", { word: word.word });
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
    <button
      type="button"
      onClick={share}
      className={
        big
          ? "w-full rounded-lg bg-violet-600 px-5 py-3 text-lg font-semibold text-white hover:bg-violet-700 sm:w-auto"
          : "hover:underline"
      }
    >
      {big && "📣 "}
      {copied ? t("copied") : t(big ? "shareBig" : "share")}
    </button>
  );
}

/** "Your vote is counted. Call your friends": shown right after a vote or a new word. */
export function ShareCall({ text, word }: { text: string; word: CoinWord }) {
  return (
    <div
      role="status"
      className="space-y-3 rounded-lg border border-violet-500/40 bg-violet-500/10 p-4"
    >
      <p className="font-medium">{text}</p>
      <ShareButton word={word} big />
    </div>
  );
}
