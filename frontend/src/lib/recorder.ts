"use client";

import { useEffect, useRef, useState } from "react";

// Browsers record in different containers: Chrome/Firefox WebM/Ogg, Safari MP4.
const RECORDING_TYPES = ["audio/webm;codecs=opus", "audio/ogg;codecs=opus", "audio/mp4"];

/** The microphone: start, stop (by itself after `maxMs`), the recording and its length. */
export function useRecorder(maxMs: number) {
  const [recording, setRecording] = useState(false);
  const [blob, setBlob] = useState<Blob | null>(null);
  const [error, setError] = useState(false);
  // Whole seconds recorded so far (while recording) or in the recording
  const [seconds, setSeconds] = useState(0);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const tickRef = useRef<ReturnType<typeof setInterval> | null>(null);

  const stop = () => {
    if (timerRef.current) clearTimeout(timerRef.current);
    if (tickRef.current) clearInterval(tickRef.current);
    if (recorderRef.current?.state === "recording") recorderRef.current.stop();
  };

  const start = async () => {
    setError(false);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const mimeType = RECORDING_TYPES.find((t) => MediaRecorder.isTypeSupported(t));
      const recorder = new MediaRecorder(stream, mimeType ? { mimeType } : undefined);
      const chunks: Blob[] = [];
      const startedAt = Date.now();
      recorder.ondataavailable = (e) => chunks.push(e.data);
      recorder.onstop = () => {
        stream.getTracks().forEach((track) => track.stop());
        setSeconds(Math.round((Date.now() - startedAt) / 1000));
        setBlob(new Blob(chunks, { type: recorder.mimeType.split(";")[0] }));
        setRecording(false);
      };
      recorderRef.current = recorder;
      recorder.start();
      setSeconds(0);
      setRecording(true);
      timerRef.current = setTimeout(stop, maxMs);
      tickRef.current = setInterval(
        () => setSeconds(Math.floor((Date.now() - startedAt) / 1000)),
        500,
      );
    } catch {
      setError(true); // no microphone or permission denied
    }
  };

  useEffect(() => stop, []);

  return {
    recording,
    blob,
    error,
    seconds,
    start,
    stop,
    clear: () => {
      setBlob(null);
      setSeconds(0);
    },
  };
}

/** The file name a recording is sent under: its extension tells the container. */
export function recordingName(blob: Blob, base = "recording") {
  const extension = blob.type.includes("mp4") ? "m4a" : blob.type.split("/")[1];
  return `${base}.${extension}`;
}
