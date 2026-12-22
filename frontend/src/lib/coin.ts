/** The game "A word is missing" (backend: app/api/coin.py): coin a Ukrainian word for a
 * situation other languages have a word for. In Ukrainian only, so far. */
import { apiCall } from "@/lib/account";
import { API_URL } from "@/lib/api";
import { voterId } from "@/lib/feedback";

/** The interface language the game exists in */
export const COIN_LOCALE = "uk";
export const MAX_WORD = 40;
export const MAX_EXPLANATION = 200;

export type CoinWord = {
  id: number;
  word: string;
  explanation: string;
  /** null: the author deleted the account */
  author: string | null;
  place: string | null;
  mine: boolean;
  /** null until the member votes */
  votes: number | null;
};

export type ForeignWord = {
  word: string;
  language: string;
  literal: string;
  source_url: string;
  lng: number;
  lat: number;
};

export type CoinRound = {
  id: number;
  situation: string;
  phase: "proposing" | "voting" | "counting" | "finished";
  foreign_words: ForeignWord[];
  examples: { word: string; explanation: string }[];
  proposals_until: string;
  voting_until: string | null;
  words: CoinWord[];
  words_needed: number;
  votes_needed: number;
  my_vote: number | null;
  words_left: number;
  /** New words are welcome: in the first stage, and in the vote except its last days */
  takes_words: boolean;
  words_until: string | null;
  winner: {
    id: number;
    word: string;
    author: string | null;
    place: string | null;
    votes: number;
    lng: number;
    lat: number;
  } | null;
  /** Finished rounds with a winner, for the link to "New words" */
  winners: number;
};

export type SharedWord = {
  id: number;
  word: string;
  explanation: string;
  author: string | null;
  situation: string;
  phase: CoinRound["phase"];
  foreign_words: ForeignWord[];
  /** Its place on the map, when it won */
  winner: CoinRound["winner"];
};

/** A winner found by the search box */
export type CoinHit = { id: number; word: string; situation: string; exact: boolean };

export const searchCoined = (q: string) =>
  apiCall<CoinHit[]>(`/api/coin/search?${new URLSearchParams({ q })}`);

export const currentRound = () => apiCall<CoinRound>("/api/coin/current");

export const proposeWord = (data: {
  round_id: number;
  word: string;
  explanation: string;
  settlement_id: number | null;
  region: string;
  print_ok: boolean;
  captcha: string;
}) => apiCall<CoinRound>("/api/coin/words", "POST", data);

export const withdrawWord = (id: number) =>
  apiCall<CoinRound>(`/api/coin/words/${id}`, "DELETE");

export const voteWord = (id: number) => apiCall<CoinRound>(`/api/coin/words/${id}/vote`, "POST");

export const reportWord = (id: number, reason: string) =>
  apiCall<null>(`/api/coin/words/${id}/report`, "POST", { reason });

/** A shared word for its page and preview, on the server; null when it is hidden or gone. */
export async function sharedWord(id: string): Promise<SharedWord | null> {
  if (!/^\d{1,9}$/.test(id)) return null;
  const base = process.env.API_INTERNAL_URL || API_URL;
  const response = await fetch(`${base}/api/coin/words/${id}`, { cache: "no-store" });
  if (response.status === 404) return null;
  if (!response.ok) throw new Error(`${response.status}`);
  return response.json() as Promise<SharedWord>;
}

/** The winners of all rounds, the newest first, on the server. */
export async function coinWinners(): Promise<SharedWord[]> {
  const base = process.env.API_INTERNAL_URL || API_URL;
  const response = await fetch(`${base}/api/coin/winners`, { cache: "no-store" });
  if (!response.ok) throw new Error(`${response.status}`);
  return response.json() as Promise<SharedWord[]>;
}

/** The words in an order of the visitor's own, so that no word is first for everybody. */
export function shuffled(words: CoinWord[]): CoinWord[] {
  const voter = voterId();
  const rank = (id: number) => {
    let hash = 2166136261;
    for (const char of `${voter}:${id}`) {
      hash = Math.imul(hash ^ char.charCodeAt(0), 16777619);
    }
    return hash >>> 0;
  };
  return [...words].sort((a, b) => rank(a.id) - rank(b.id));
}

// A guest's vote waits here while they sign in
const PENDING = "dialectio.coinVote";
const PENDING_MS = 60 * 60 * 1000;

export function keepVote(id: number) {
  try {
    localStorage.setItem(PENDING, JSON.stringify({ id, at: Date.now() }));
  } catch {
    // no storage: they vote again after signing in
  }
}

/** The vote kept before signing in, once. */
export function takeVote(): number | null {
  try {
    const kept = JSON.parse(localStorage.getItem(PENDING) ?? "null") as {
      id: number;
      at: number;
    } | null;
    localStorage.removeItem(PENDING);
    return kept && Date.now() - kept.at < PENDING_MS ? kept.id : null;
  } catch {
    return null;
  }
}
