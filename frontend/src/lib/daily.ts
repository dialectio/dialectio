/** The voice of the day (backend: GET /api/voice/daily): one recording a day for every player,
 * the player's results kept in the browser for the streak. */
import { API_URL } from "@/lib/api";
import { voterId } from "@/lib/feedback";
import type { VoiceAnswer, VoiceCard, VoiceMark } from "@/lib/voice";

export type Daily = {
  /** The day in Kyiv time, "2026-12-22" */
  day: string;
  number: number;
  card: VoiceCard;
  answer: VoiceAnswer | null;
  mark: VoiceMark | null;
  /** The player's own recording: they can't mark it */
  mine: boolean;
  players: number;
  average_km: number | null;
  /** % of the other players today who scored less; null while nobody else played */
  better_than: number | null;
};

export async function loadDaily(): Promise<Daily> {
  const query = new URLSearchParams({ voter: voterId() });
  const response = await fetch(`${API_URL}/api/voice/daily?${query}`, { credentials: "include" });
  if (!response.ok) throw new Error(`${response.status}`);
  return response.json() as Promise<Daily>;
}

const HISTORY = "dialectio-daily";

/** The player's points by day, in this browser. */
function history(): Record<string, number> {
  try {
    return JSON.parse(localStorage.getItem(HISTORY) ?? "{}") as Record<string, number>;
  } catch {
    return {};
  }
}

export function remember(day: string, points: number) {
  try {
    localStorage.setItem(HISTORY, JSON.stringify({ ...history(), [day]: points }));
  } catch {
    // private mode: no streak
  }
}

function previousDay(day: string): string {
  const d = new Date(`${day}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() - 1);
  return d.toISOString().slice(0, 10);
}

/** Days played in a row up to `day` (or up to the day before, while `day` is not played yet). */
export function streak(day: string): number {
  const played = history();
  let current = day in played ? day : previousDay(day);
  let days = 0;
  while (current in played) {
    days += 1;
    current = previousDay(current);
  }
  return days;
}

/** 🟩🟩🟩⬜⬜: how close the mark was, in the steps of the scoring table. */
export function closenessBar(points: number): string {
  const level = [100, 75, 50, 25, 10].filter((p) => points >= p).length;
  return "🟩".repeat(level) + "⬜".repeat(5 - level);
}

/** Hours and minutes until midnight in Kyiv, when the next voice comes. */
export function untilNext(now = new Date()): { hours: number; minutes: number } {
  const parts = new Intl.DateTimeFormat("en-GB", {
    timeZone: "Europe/Kyiv",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(now);
  const hour = Number(parts.find((p) => p.type === "hour")?.value ?? 0);
  const minute = Number(parts.find((p) => p.type === "minute")?.value ?? 0);
  const left = 24 * 60 - (hour * 60 + minute);
  return { hours: Math.floor(left / 60), minutes: left % 60 };
}
