"use client";

import "maplibre-gl/dist/maplibre-gl.css";
import type { Map as MapLibreMap, Marker as MapLibreMarker } from "maplibre-gl";
import { useLocale } from "next-intl";
import { useEffect, useRef } from "react";

import { BASEMAP_STYLE, localizeBasemapLabels, WORKER_URL } from "@/components/WorldMap";

export type CoinLabel = {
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

/** The world with the languages' words for the situation, and the coined one in Ukraine. */
export default function CoinMap({ labels }: { labels: CoinLabel[] }) {
  const locale = useLocale();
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
        bounds: [Math.min(...lngs), Math.min(...lats), Math.max(...lngs), Math.max(...lats)],
        fitBoundsOptions: { padding: { top: 90, bottom: 60, left: 90, right: 90 }, maxZoom: 5 },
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
