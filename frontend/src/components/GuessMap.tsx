"use client";

import "maplibre-gl/dist/maplibre-gl.css";
import type { GeoJSONSource, Map as MapLibreMap, Marker as MapLibreMarker } from "maplibre-gl";
import { useLocale } from "next-intl";
import { useEffect, useRef, useState } from "react";

import { BASEMAP_STYLE, localizeBasemapLabels, WORKER_URL } from "@/components/WorldMap";

export type LngLat = [number, number];

/** A player's mark and, once revealed, where the speaker is from. */
export type MarkPair = { mark: LngLat | null; answer: LngLat | null };

const LINES = "guess-lines";
const MARK_COLOR = "#7c3aed";
const ANSWER_COLOR = "#16a34a";

/**
 * The map of the voice game: a click puts the player's mark (while `onMark` is given), and
 * revealed answers are shown with a line from each mark. Fits the view to the pairs once
 * an answer is in, else to `bounds`.
 */
export default function GuessMap({
  bounds,
  pairs,
  onMark,
  className = "",
}: {
  bounds: number[];
  pairs: MarkPair[];
  onMark?: (point: LngLat) => void;
  className?: string;
}) {
  const locale = useLocale();
  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<MapLibreMap | null>(null);
  const markerClassRef = useRef<typeof MapLibreMarker | null>(null);
  const markersRef = useRef<MapLibreMarker[]>([]);
  const onMarkRef = useRef(onMark);
  const boundsRef = useRef(bounds);
  // Whether the view was fitted to a revealed answer (a new round then goes back to `bounds`)
  const showedAnswerRef = useRef(false);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    onMarkRef.current = onMark;
    boundsRef.current = bounds;
  });

  useEffect(() => {
    let cancelled = false;
    import("maplibre-gl").then(({ Map, Marker, NavigationControl, setWorkerUrl }) => {
      if (cancelled || !containerRef.current) return;
      setWorkerUrl(WORKER_URL);
      markerClassRef.current = Marker;
      const m = new Map({
        container: containerRef.current,
        style: BASEMAP_STYLE,
        bounds: bounds as [number, number, number, number],
        fitBoundsOptions: { padding: 20 },
      });
      mapRef.current = m;
      m.addControl(new NavigationControl({ showCompass: false }), "top-right");
      m.on("load", () => {
        localizeBasemapLabels(m, locale);
        m.addSource(LINES, { type: "geojson", data: { type: "FeatureCollection", features: [] } });
        m.addLayer({
          id: LINES,
          type: "line",
          source: LINES,
          paint: { "line-color": "#2d2a3e", "line-width": 2, "line-dasharray": [2, 2] },
        });
        setReady(true);
      });
      m.on("click", (e) => onMarkRef.current?.([e.lngLat.lng, e.lngLat.lat]));
    });
    return () => {
      cancelled = true;
      mapRef.current?.remove();
      mapRef.current = null;
    };
    // The map is made once; the view and marks follow in the effects below
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // A new round starts from the language's view
  const boundsKey = bounds.join(",");
  useEffect(() => {
    mapRef.current?.fitBounds(bounds as [number, number, number, number], { padding: 20 });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [boundsKey]);

  useEffect(() => {
    const m = mapRef.current;
    const Marker = markerClassRef.current;
    if (!ready || !m || !Marker) return;
    for (const marker of markersRef.current) marker.remove();
    markersRef.current = [];
    const lines: GeoJSON.Feature[] = [];
    const revealed: LngLat[] = [];
    for (const { mark, answer } of pairs) {
      if (mark) {
        markersRef.current.push(new Marker({ color: MARK_COLOR }).setLngLat(mark).addTo(m));
      }
      if (answer) {
        markersRef.current.push(new Marker({ color: ANSWER_COLOR }).setLngLat(answer).addTo(m));
        revealed.push(answer);
        if (mark) {
          revealed.push(mark);
          lines.push({
            type: "Feature",
            properties: {},
            geometry: { type: "LineString", coordinates: [mark, answer] },
          });
        }
      }
    }
    (m.getSource(LINES) as GeoJSONSource | undefined)?.setData({
      type: "FeatureCollection",
      features: lines,
    });
    if (revealed.length > 0) {
      const lngs = revealed.map((p) => p[0]);
      const lats = revealed.map((p) => p[1]);
      m.fitBounds(
        [Math.min(...lngs), Math.min(...lats), Math.max(...lngs), Math.max(...lats)],
        { padding: 60, maxZoom: 8, duration: 800 },
      );
      showedAnswerRef.current = true;
    } else if (showedAnswerRef.current) {
      // The next recording: the zoom on the last answer would be a hint
      m.fitBounds(boundsRef.current as [number, number, number, number], { padding: 20 });
      showedAnswerRef.current = false;
    }
  }, [pairs, ready]);

  // MapLibre adds its own classes to the container, so its className never changes; the
  // crosshair goes on the wrapper
  return (
    <div
      className={`h-80 w-full overflow-hidden rounded-lg border border-black/10 sm:h-96 dark:border-white/15 ${onMark ? "[&_canvas]:!cursor-crosshair" : ""} ${className}`}
    >
      <div ref={containerRef} className="h-full w-full" />
    </div>
  );
}
