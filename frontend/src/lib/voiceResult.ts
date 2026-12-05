import { ROUND_SIZE } from "@/lib/voice";

/** The best a mark can score: the top step and the country bonus */
const MAX_MARK = 110;

/** "320-5" (points, recordings) from a shared result's URL, or null. */
export function parseResult(score: string): { points: number; count: number } | null {
  const match = /^(\d{1,4})-(\d{1,2})$/.exec(score);
  if (!match) return null;
  const points = Number(match[1]);
  const count = Number(match[2]);
  if (count < 1 || count > ROUND_SIZE || points > count * MAX_MARK) return null;
  return { points, count };
}
