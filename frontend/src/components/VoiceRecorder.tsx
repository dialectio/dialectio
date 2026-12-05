"use client";

import { useLocale, useTranslations } from "next-intl";
import { type FormEvent, useEffect, useMemo, useState } from "react";

import { useAccount } from "@/components/Account";
import { NewAchievements } from "@/components/Achievements";
import Captcha, { CAPTCHA_SITE_KEY } from "@/components/Captcha";
import PlacePicker, { type Where } from "@/components/PlacePicker";
import { LanguagePicker } from "@/components/VoiceGame";
import { Link } from "@/i18n/navigation";
import { recordingName, useRecorder } from "@/lib/recorder";
import {
  defaultLanguage,
  listScenes,
  MAX_SECONDS,
  MIN_SECONDS,
  sceneImage,
  sendRecording,
  type VoiceLanguage,
} from "@/lib/voice";

type Status = "idle" | "sending" | "error" | "tooMany" | "signedOut";

const clock = (seconds: number) =>
  `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;

/** "Record your voice": describe a scene in your own words, say where you are from. */
export default function VoiceRecorder() {
  const t = useTranslations("Voice");
  const locale = useLocale();
  const { member } = useAccount();
  const [language, setLanguage] = useState<VoiceLanguage>(() => defaultLanguage(locale));
  const [scenes, setScenes] = useState<string[]>([]);
  const [sceneIndex, setSceneIndex] = useState(0);
  const [where, setWhere] = useState<Where | null>(null);
  const [consent, setConsent] = useState(false);
  const [adult, setAdult] = useState(false);
  const [corpus, setCorpus] = useState(false);
  const [captcha, setCaptcha] = useState("");
  const [captchaRound, setCaptchaRound] = useState(0);
  const [status, setStatus] = useState<Status>("idle");
  const [savedId, setSavedId] = useState<number | null>(null);
  const [earned, setEarned] = useState<string[]>([]);
  const recorder = useRecorder(MAX_SECONDS * 1000);
  const audioSrc = useMemo(
    () => (recorder.blob ? URL.createObjectURL(recorder.blob) : null),
    [recorder.blob],
  );

  useEffect(() => {
    listScenes()
      .then((all) => {
        setScenes(all);
        setSceneIndex(Math.floor(Math.random() * all.length));
      })
      .catch(() => setStatus("error"));
  }, []);

  const scene = scenes[sceneIndex];
  const longEnough = recorder.seconds >= MIN_SECONDS;
  const ready =
    !!recorder.blob &&
    longEnough &&
    !recorder.recording &&
    where !== null &&
    consent &&
    adult &&
    (!CAPTCHA_SITE_KEY || !!captcha) &&
    status !== "sending";

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!ready || !recorder.blob || !where || !scene) return;
    const data = new FormData();
    data.append("language", language);
    data.append("scene", scene);
    data.append("duration_s", String(Math.min(MAX_SECONDS, recorder.seconds)));
    data.append("consent", "true");
    data.append("adult", "true");
    data.append("corpus", String(corpus));
    if (where.kind === "settlement") data.append("settlement_id", String(where.settlement.id));
    else data.append("region", where.region.code);
    data.append("captcha", captcha);
    data.append("audio", recorder.blob, recordingName(recorder.blob, "voice"));
    setStatus("sending");
    try {
      const saved = await sendRecording(data);
      setEarned(saved.achievements);
      setSavedId(saved.id);
      setStatus("idle");
    } catch (error) {
      const code = (error as Error).message;
      setStatus(code === "401" ? "signedOut" : code === "429" ? "tooMany" : "error");
      setCaptchaRound((n) => n + 1);
    }
  };

  if (!member) {
    return (
      <div className="rounded-lg border border-violet-500/30 bg-violet-500/5 p-4">
        <p>{t("membersOnly")}</p>
        <Link href="/login" className="mt-2 inline-block font-medium underline">
          {t("signIn")}
        </Link>
      </div>
    );
  }

  if (savedId !== null) {
    return (
      <div className="space-y-3 rounded-lg border border-emerald-500/30 bg-emerald-500/5 p-4">
        <p className="font-medium">{t("saved")}</p>
        <NewAchievements codes={earned} />
        <div className="flex flex-wrap gap-4">
          <Link href={`/games/voice/${savedId}`} className="underline">
            {t("yourRecording")}
          </Link>
          <Link href="/games/voice" className="underline">
            {t("play")}
          </Link>
        </div>
      </div>
    );
  }

  return (
    <form onSubmit={submit} className="space-y-6">
      <p>{t("recordIntro")}</p>

      <section className="space-y-2">
        <h2 className="font-medium">{t("stepLanguage")}</h2>
        <LanguagePicker value={language} onChange={setLanguage} />
      </section>

      <section className="space-y-2">
        <h2 className="font-medium">{t("stepPicture")}</h2>
        {scene && (
          <>
            {/* eslint-disable-next-line @next/next/no-img-element -- a small static SVG */}
            <img
              src={sceneImage(scene)}
              alt={t(`scene.${scene}`)}
              className="aspect-[8/5] w-full rounded-lg border border-black/10 dark:border-white/15"
            />
            <button
              type="button"
              disabled={recorder.recording}
              onClick={() => {
                recorder.clear();
                setSceneIndex((i) => (i + 1) % scenes.length);
              }}
              className="text-sm underline disabled:opacity-50"
            >
              {t("otherPicture")}
            </button>
          </>
        )}
        <p className="rounded-lg bg-black/5 p-3 text-sm dark:bg-white/10">{t("recordTask")}</p>
      </section>

      <section className="space-y-2">
        <h2 className="font-medium">{t("stepRecord")}</h2>
        <div className="flex flex-wrap items-center gap-3">
          {recorder.recording ? (
            <button
              type="button"
              onClick={recorder.stop}
              className="rounded-md bg-red-600 px-4 py-2 font-medium text-white"
            >
              ■ {t("stop")} {clock(recorder.seconds)} / {clock(MAX_SECONDS)}
            </button>
          ) : (
            <button
              type="button"
              onClick={recorder.start}
              className="rounded-md bg-violet-600 px-4 py-2 font-medium text-white hover:bg-violet-700"
            >
              ● {recorder.blob ? t("recordAgain") : t("record")}
            </button>
          )}
          {audioSrc && !recorder.recording && (
            <audio controls src={audioSrc} className="max-w-full" />
          )}
        </div>
        {recorder.error && <p className="text-sm text-red-700 dark:text-red-300">{t("micError")}</p>}
        {recorder.blob && !recorder.recording && !longEnough && (
          <p className="text-sm text-amber-700 dark:text-amber-300">
            {t("tooShort", { seconds: MIN_SECONDS })}
          </p>
        )}
      </section>

      <section className="space-y-2">
        <h2 className="font-medium">{t("stepPlace")}</h2>
        <p className="text-sm opacity-70">{t("placeHint")}</p>
        <PlacePicker regionCode={null} value={where} onChange={setWhere} />
      </section>

      <section className="space-y-2 text-sm">
        <label className="flex gap-2">
          <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
          <span>
            {t.rich("consent", {
              privacy: (chunks) => (
                <Link href="/privacy" className="underline">
                  {chunks}
                </Link>
              ),
            })}
          </span>
        </label>
        <label className="flex gap-2">
          <input type="checkbox" checked={adult} onChange={(e) => setAdult(e.target.checked)} />
          <span>{t("adult")}</span>
        </label>
        <label className="flex gap-2">
          <input type="checkbox" checked={corpus} onChange={(e) => setCorpus(e.target.checked)} />
          <span>{t("corpus")}</span>
        </label>
      </section>

      <Captcha onToken={setCaptcha} resetKey={captchaRound} />

      <div className="space-y-2">
        <button
          type="submit"
          disabled={!ready}
          className="rounded-md bg-violet-600 px-4 py-2 font-medium text-white hover:bg-violet-700 disabled:opacity-50"
        >
          {status === "sending" ? t("sending") : t("send")}
        </button>
        {status === "error" && <p className="text-sm text-red-700 dark:text-red-300">{t("sendError")}</p>}
        {status === "tooMany" && <p className="text-sm text-red-700 dark:text-red-300">{t("tooMany")}</p>}
        {status === "signedOut" && <p className="text-sm text-red-700 dark:text-red-300">{t("membersOnly")}</p>}
      </div>
    </form>
  );
}
