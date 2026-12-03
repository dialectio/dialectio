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
  deu: [5.5, 45.5, 17.5, 55.2],
  fra: [-5.5, 41.5, 9.5, 51.5],
  spa: [-118, -56, 5, 44],
  eng: [-125, 20, 10, 60],
};

/** A place's name in the interface language. */
export const placeName = (names: Names, locale: string) =>
  localized(locale, names.en ?? "", names.uk ?? null, names);

export const sceneImage = (scene: string) => `/scenes/${scene}.svg`;

export type VoiceCard = {
  id: number;
  language: VoiceLanguage;
  scene: string;
  audio: string;
  duration_s: number;
};

export type VoiceRound = { cards: VoiceCard[] };

export type VoiceAnswer = {
  lng: number;
  lat: number;
  place_names: Names;
  region_names: Names;
};

export type VoiceMark = { lng: number; lat: number; distance_km: number; points: number };

export type GuessResult = { answer: VoiceAnswer; mark: VoiceMark; repeated: boolean };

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
  scene: string;
  audio: string;
  status: "visible" | "hidden";
  corpus: boolean;
  guesses: number;
  created_at: string;
};

export type MyScore = { total: number; by_language: Record<string, number> };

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

/** Sends a recording; resolves to its id, or rejects with the HTTP status. */
export function sendRecording(data: FormData) {
  return call<{ id: number }>("/api/voice/recordings", { method: "POST", body: data }).then(
    (r) => r.id,
  );
}

export async function deleteRecording(id: number) {
  const response = await fetch(`${API_URL}/api/voice/recordings/${id}`, {
    method: "DELETE",
    credentials: "include",
  });
  if (!response.ok) throw new Error(`${response.status}`);
}

export const listMyRecordings = () => call<MyRecording[]>("/api/voice/mine");

export const getMyScore = () => call<MyScore | null>("/api/voice/score");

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
