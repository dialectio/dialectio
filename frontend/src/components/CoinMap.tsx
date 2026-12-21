"use client";

import "maplibre-gl/dist/maplibre-gl.css";
import type { Map as MapLibreMap, Marker as MapLibreMarker } from "maplibre-gl";
import { useLocale, useTranslations } from "next-intl";
import { useEffect, useRef } from "react";

import { BASEMAP_STYLE, localizeBasemapLabels, WORKER_URL } from "@/components/WorldMap";
import type { CoinRound, ForeignWord } from "@/lib/coin";

type CoinLabel = {
  text: string;
  note: string;
  lng: number;
  lat: number;
  /** foreign: a real word; empty: "?" where the word is missing; coined: the winner */
  kind: "foreign" | "empty" | "coined";
};

const STYLE: Record<CoinLabel["kind"], string> = {
  foreign: "border-slate-300 bg-white text-slate-900",
  empty: "border-dashed border-amber-600 bg-amber-100 text-amber-900",
  coined: "border-dashed border-violet-600 bg-violet-100 text-violet-900",
};

const UKRAINE = { lng: 31.4, lat: 49 };
/** All of Ukraine is always in view: [west, south, east, north] */
const VIEW = [22.1, 44.4, 40.2, 52.4];

/** The languages' words for a situation where they are spoken, and in Ukraine the coined word
 * that won, or a "?" while there is none. */
export default function CoinMap({
  foreign,
  winner,
}: {
  foreign: ForeignWord[];
  winner: CoinRound["winner"];
}) {
  const locale = useLocale();
  const t = useTranslations("Coin");
  const languageNames = new Intl.DisplayNames([locale], { type: "language" });
  const labels: CoinLabel[] = [
    ...foreign.map((w) => ({
      text: w.word,
      note: languageNames.of(w.language) ?? w.language,
      lng: w.lng,
      lat: w.lat,
      kind: "foreign" as const,
    })),
    winner
      ? {
          text: `✨ ${winner.word}`,
          note: [t("coined"), winner.author, winner.place].filter(Boolean).join(" · "),
          lng: winner.lng,
          lat: winner.lat,
          kind: "coined" as const,
        }
      : { text: "?", note: t("missingHere"), ...UKRAINE, kind: "empty" as const },
  ];
  const containerRef = useRef<HTMLDivElement>(null);
  const key = JSON.stringify(labels);

  useEffect(() => {
    let cancelled = false;
    let map: MapLibreMap | null = null;
    const markers: MapLibreMarker[] = [];
    const items = JSON.parse(key) as CoinLabel[];
    import("maplibre-gl").then(({ Map, Marker, NavigationControl, setWorkerUrl }) => {
      if (cancelled || !containerRef.current) return;
      setWorkerUrl(WORKER_URL);
      const lngs = items.map((l) => l.lng);
      const lats = items.map((l) => l.lat);
      const m = new Map({
        container: containerRef.current,
        style: BASEMAP_STYLE,
        bounds: [
          Math.min(VIEW[0], ...lngs),
          Math.min(VIEW[1], ...lats),
          Math.max(VIEW[2], ...lngs),
          Math.max(VIEW[3], ...lats),
        ],
        fitBoundsOptions: { padding: { top: 20, bottom: 20, left: 75, right: 20 } },
        cooperativeGestures: true,
      });
      map = m;
      m.addControl(new NavigationControl({ showCompass: false }), "top-right");
      m.on("load", () => localizeBasemapLabels(m, locale));
      for (const label of items) {
        const element = document.createElement("div");
        element.className = `rounded-lg border-2 px-2 py-1 text-center shadow ${STYLE[label.kind]}`;
        const word = document.createElement("div");
        word.className = "text-sm font-semibold";
        word.textContent = label.text;
        const note = document.createElement("div");
        note.className = "text-[11px] opacity-80";
        note.textContent = label.note;
        element.append(word, note);
        markers.push(
          new Marker({ element, anchor: "bottom" }).setLngLat([label.lng, label.lat]).addTo(m),
        );
      }
    });
    return () => {
      cancelled = true;
      for (const marker of markers) marker.remove();
      map?.remove();
    };
  }, [key, locale]);

  return (
    <div className="h-72 w-full overflow-hidden rounded-lg border border-black/10 dark:border-white/15">
      <div ref={containerRef} className="h-full w-full" />
    </div>
  );
}
