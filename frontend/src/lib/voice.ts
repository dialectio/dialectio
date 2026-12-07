/** The "Where is this voice from?" game (backend: app/api/voice.py). */
import { API_URL, LOCALE_LANGUAGE, localized, type Names } from "@/lib/api";
import { voterId } from "@/lib/feedback";

/** The game's languages, in the order the language picker lists them. */
export const VOICE_LANGUAGES = ["ukr", "eng", "pol", "deu", "spa", "fra"] as const;
export type VoiceLanguage = (typeof VOICE_LANGUAGES)[number];

export const ROUND_SIZE = 5;
export const MIN_SECONDS = 5;
export const MAX_SECONDS = 90;
/** Shown to players as the scoring table: points within each distance (km, on Ukraine's scale) */
export const STEPS = [
  [50, 100],
  [100, 75],
  [250, 50],
  [500, 25],
  [1000, 10],
] as const;
export const COUNTRY_BONUS = 10;

/** The game's language for an interface language. */
export function defaultLanguage(locale: string): VoiceLanguage {
  const language = LOCALE_LANGUAGE[locale];
  return (VOICE_LANGUAGES as readonly string[]).includes(language)
    ? (language as VoiceLanguage)
    : "ukr";
}

/** The map view a round starts from: [west, south, east, north] where the language is spoken
 * (never from the recordings' places, which would give them away). */
export const LANGUAGE_BOUNDS: Record<VoiceLanguage, number[]> = {
  ukr: [22, 44, 40.5, 52.5],
  pol: [14, 49, 24.5, 55],
  deu: [5.5, 43.5, 26.5, 55.2], // with the German-speaking islands in Hungary and Transylvania
  fra: [-95, 28, 10, 53], // France, Belgium, Switzerland, Quebec, New England, Louisiana
  spa: [-118, -56, 5, 44],
  eng: [-125, 10, 10, 61], // North America, the Caribbean, the British Isles with Shetland
};

/** A place's name in the interface language. */
export const placeName = (names: Names, locale: string) =>
  localized(locale, names.en ?? "", names.uk ?? null, names);

export const sceneImage = (scene: string) => `/scenes/${scene}.svg`;

/** Whom an archive recording (Wikitongues, Lingua Libre) is credited to */
export type VoiceCredit = {
  /** null on a card before the player's mark: a name may give the place away */
  author: string | null;
  license: string;
  license_url: string | null;
  /** Lingua Libre: words and phrases read one by one, joined into one recording */
  words?: boolean;
};

export type VoiceCard = {
  id: number;
  language: VoiceLanguage;
  /** null for an archive recording: the speaker talks about themselves */
  scene: string | null;
  audio: string;
  duration_s: number;
  credit?: VoiceCredit | null;
};

export type VoiceRound = { cards: VoiceCard[] };

export type VoiceAnswer = {
  lng: number;
  lat: number;
  place_names: Names;
  region_names: Names;
  /** An archive recording's file page: only with the answer, its title names the dialect */
  source_url?: string | null;
  /** An archive recording's author and license */
  credit?: VoiceCredit | null;
};

export type VoiceMark = { lng: number; lat: number; distance_km: number; points: number };

export type GuessResult = {
  answer: VoiceAnswer;
  mark: VoiceMark;
  repeated: boolean;
  /** Achievements the mark brought a member */
  achievements?: string[];
};

export type RecordingPage = {
  card: VoiceCard;
  guesses: number;
  answer: VoiceAnswer | null;
  mark: VoiceMark | null;
  mine: boolean;
  /** Hidden by reports or an editor: only its speaker sees it */
  hidden: boolean;
  average_km: number | null;
};

export type MyRecording = {
  id: number;
  language: VoiceLanguage;
  scene: string | null;
  audio: string;
  status: "visible" | "hidden";
  corpus: boolean;
  guesses: number;
  created_at: string;
};

/** Achievement codes (app/scores.py) */
export const ACHIEVEMENTS = [
  "first_recording",
  "first_from_region",
  "five_recordings",
  "bullseye",
  "streak",
  "region_expert",
] as const;

export type MyScore = {
  total: number;
  by_language: Record<string, number>;
  achievements: { code: string; earned_at: string }[];
  on_leaderboard: boolean;
};

export type LeaderboardEntry = { rank: number; name: string; points: number; me: boolean };

export const audioUrl = (path: string) => `${API_URL}${path}`;

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_URL}${path}`, { credentials: "include", ...init });
  if (!response.ok) throw new Error(`${response.status}`);
  return response.json() as Promise<T>;
}

export const listScenes = () =>
  call<{ scenes: string[] }>("/api/voice/scenes").then((r) => r.scenes);

export function loadRound(language: VoiceLanguage) {
  const query = new URLSearchParams({ language, voter: voterId() });
  return call<VoiceRound>(`/api/voice/round?${query}`);
}

export function sendGuess(recordingId: number, lng: number, lat: number) {
  return call<GuessResult>("/api/voice/guesses", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ recording_id: recordingId, voter: voterId(), lng, lat }),
  });
}

export function getRecording(id: number) {
  const query = new URLSearchParams({ voter: voterId() });
  return call<RecordingPage>(`/api/voice/recordings/${id}?${query}`);
}

/** Sends a recording; resolves to its id and the achievements it brought, or rejects with the
 * HTTP status. */
export function sendRecording(data: FormData) {
  return call<{ id: number; achievements: string[] }>("/api/voice/recordings", {
    method: "POST",
    body: data,
  });
}

export async function deleteRecording(id: number) {
  const response = await fetch(`${API_URL}/api/voice/recordings/${id}`, {
    method: "DELETE",
    credentials: "include",
  });
  if (!response.ok) throw new Error(`${response.status}`);
}

export const listMyRecordings = () => call<MyRecording[]>("/api/voice/mine");

/** A recording the member has marked (to listen to again outside the game) */
export type MyGuess = {
  id: number;
  language: VoiceLanguage;
  audio: string;
  place_names: Names;
  distance_km: number;
  points: number;
  created_at: string;
};

export const listMyGuesses = () => call<MyGuess[]>("/api/voice/my-guesses");

export const getMyScore = () => call<MyScore | null>("/api/scores/mine");

export function getLeaderboard(period: "week" | "all", language: VoiceLanguage | null) {
  const query = new URLSearchParams({ period });
  if (language) query.set("language", language);
  return call<{ entries: LeaderboardEntry[] }>(`/api/scores/leaderboard?${query}`).then(
    (r) => r.entries,
  );
}

export async function setLeaderboardVisibility(onLeaderboard: boolean) {
  const response = await fetch(`${API_URL}/api/scores/visibility`, {
    method: "PUT",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ on_leaderboard: onLeaderboard }),
  });
  if (!response.ok) throw new Error(`${response.status}`);
}

/** Members report as themselves (the cookie), guests with their browser's id. */
export function reportRecording(id: number, reason: string) {
  return fetch(`${API_URL}/api/voice/recordings/${id}/report`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ reason, voter: voterId() }),
  }).then((response) => {
    if (!response.ok) throw new Error(`${response.status}`);
  });
}
