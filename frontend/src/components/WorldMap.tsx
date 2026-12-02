"use client";

import "maplibre-gl/dist/maplibre-gl.css";
import type { FeatureCollection, Point } from "geojson";
import type {
  DataDrivenPropertyValueSpecification,
  FilterSpecification,
  MapGeoJSONFeature,
  MapMouseEvent,
  Map as MapLibreMap,
  ExpressionSpecification,
  GeoJSONSource,
  Marker,
} from "maplibre-gl";
import { useLocale } from "next-intl";
import { type RefObject, useEffect, useRef, useState } from "react";

import { API_URL, type LabelProps, localized } from "@/lib/api";
import { POINT_ZOOMS, type PointProps, type WordPoints } from "@/lib/points";
import { snapshotMap, type SnapshotText } from "@/lib/snapshot";

export type SnapshotFn = (text: SnapshotText) => Promise<Blob | null>;

const HIGHLIGHT_COLORS = { countries: "#2563eb", regions: "#7c3aed" };
const OTHER_FAMILY = "#9ca3af";

// Basemap: OpenFreeMap vector tiles (free, no key, commercial use allowed); its tiles bring
// the required OpenFreeMap / OpenMapTiles / OpenStreetMap attribution.
export const BASEMAP_STYLE = "https://tiles.openfreemap.org/styles/positron";

/** Show basemap place names in the interface language where OpenStreetMap has them. */
export function localizeBasemapLabels(m: MapLibreMap, locale: string) {
  const name: ExpressionSpecification = ["coalesce", ["get", `name:${locale}`], ["get", "name"]];
  for (const layer of m.getStyle().layers) {
    if (layer.type === "symbol" && m.getLayoutProperty(layer.id, "text-field") !== undefined) {
      m.setLayoutProperty(layer.id, "text-field", name);
    }
  }
}

// Served from public/, see scripts/copy-maplibre-worker.mjs
export const WORKER_URL = "/maplibre/maplibre-gl-worker.mjs";

// Vector tiles from /api/regions/tiles/{z}/{x}/{y}.mvt have two layers: countries and their
// first-level regions (oblasts).
const SOURCE = "regions";
const COUNTRIES_LAYER = "countries";
const REGIONS_LAYER = "regions";
// From this zoom on, regions (and their dialect words) replace their country.
const REGIONS_MIN_ZOOM = 5;
// Region highlights show earlier (the tiles carry regions from zoom 2), so a whole dialect
// area is visible when the map fits Ukraine, or the US and Britain together.
const REGION_HIGHLIGHT_MIN_ZOOM = 2;

// Members' words where they say them: one circle + word layer per level (see lib/points.ts)
const POINTS = "word-points";
const POINT_LEVELS = [0, 1, 2] as const;
const pointCircles = POINT_LEVELS.map((level) => `points-circle-${level}`);
const EMPTY_POINTS: WordPoints = { type: "FeatureCollection", features: [] };

export type SelectedRegion = { code: string; name: string; parentCode: string | null };

type RegionProps = {
  code: string;
  name_en: string;
  name_uk: string | null;
  // Vector tiles carry the other languages' names as separate properties
  name_pl?: string;
  name_de?: string;
  name_es?: string;
  name_fr?: string;
  parent_code?: string | null;
};

/** A region's name in the interface language, from its vector-tile properties. */
function regionName(locale: string, props: RegionProps): string {
  const names = { pl: props.name_pl, de: props.name_de, es: props.name_es, fr: props.name_fr };
  return localized(
    locale,
    props.name_en,
    props.name_uk,
    Object.fromEntries(Object.entries(names).filter(([, v]) => v)) as Record<string, string>,
  );
}

// Minimum free space between two visible word labels, in pixels: more when zoomed out to the
// world, so it shows a readable handful of words instead of a carpet.
const LABEL_GAP = 2;
const LABEL_GAP_ZOOMED_OUT = 14;
const ZOOMED_OUT = 4;

// Fill opacity that brightens the feature under the cursor.
const hoverOpacity = (base: number): DataDrivenPropertyValueSpecification<number> => [
  "case",
  ["boolean", ["feature-state", "hover"], false],
  0.3,
  base,
];

const codeFilter = (codes: string[]): FilterSpecification => [
  "in",
  ["get", "code"],
  ["literal", codes],
];

export default function WorldMap({
  highlightCodes,
  labels,
  selectedCode,
  onSelectRegion,
  bounds = null,
  colors = null,
  points = null,
  onSelectPoint,
  snapshotRef,
}: {
  highlightCodes: string[];
  labels: FeatureCollection<Point, LabelProps> | null;
  selectedCode: string | null;
  onSelectRegion: (region: SelectedRegion) => void;
  /** [west, south, east, north]: zoom to it whenever it changes */
  bounds?: number[] | null;
  /** Fill colours by country/region code (the "by origin" map); others get a neutral grey */
  colors?: Record<string, string> | null;
  /** Members' words as points, each visible from its level's zoom */
  points?: WordPoints | null;
  onSelectPoint?: (point: PointProps) => void;
  /** Filled with a function that saves the map as an image */
  snapshotRef?: RefObject<SnapshotFn | null>;
}) {
  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<MapLibreMap | null>(null);
  const markersRef = useRef<Marker[]>([]);
  const markerClassRef = useRef<typeof Marker | null>(null);
  const onSelectRef = useRef(onSelectRegion);
  const onPointRef = useRef(onSelectPoint);
  const locale = useLocale();
  const localeRef = useRef(locale);
  const [loaded, setLoaded] = useState(false);
  const [hovered, setHovered] = useState<RegionProps | null>(null);

  useEffect(() => {
    onSelectRef.current = onSelectRegion;
    onPointRef.current = onSelectPoint;
    localeRef.current = locale;
  });

  useEffect(() => {
    let cancelled = false;

    // maplibre-gl touches `window` on import, so load it only in the browser.
    import("maplibre-gl").then(({ Map, Marker, NavigationControl, setWorkerUrl }) => {
      if (cancelled || !containerRef.current) return;
      setWorkerUrl(WORKER_URL);
      markerClassRef.current = Marker;
      const m = new Map({
        container: containerRef.current,
        style: BASEMAP_STYLE,
        center: [20, 48],
        zoom: 3,
      });
      mapRef.current = m;
      m.addControl(new NavigationControl(), "top-right");

      m.on("load", () => {
        localizeBasemapLabels(m, localeRef.current);
        m.addSource(SOURCE, {
          type: "vector",
          tiles: [`${API_URL}/api/regions/tiles/{z}/{x}/{y}.mvt`],
          maxzoom: 10,
        });
        m.addLayer({
          id: "countries-fill",
          type: "fill",
          source: SOURCE,
          "source-layer": COUNTRIES_LAYER,
          paint: { "fill-color": "#94a3b8", "fill-opacity": hoverOpacity(0.05) },
        });
        m.addLayer({
          id: "countries-highlight",
          type: "fill",
          source: SOURCE,
          "source-layer": COUNTRIES_LAYER,
          filter: codeFilter([]),
          paint: { "fill-color": "#2563eb", "fill-opacity": 0.35 },
        });
        m.addLayer({
          id: "regions-fill",
          type: "fill",
          source: SOURCE,
          "source-layer": REGIONS_LAYER,
          minzoom: REGIONS_MIN_ZOOM,
          paint: { "fill-color": "#94a3b8", "fill-opacity": hoverOpacity(0) },
        });
        m.addLayer({
          id: "regions-highlight",
          type: "fill",
          source: SOURCE,
          "source-layer": REGIONS_LAYER,
          minzoom: REGION_HIGHLIGHT_MIN_ZOOM,
          filter: codeFilter([]),
          paint: { "fill-color": "#7c3aed", "fill-opacity": 0.3 },
        });
        m.addLayer({
          id: "countries-line",
          type: "line",
          source: SOURCE,
          "source-layer": COUNTRIES_LAYER,
          paint: { "line-color": "#1e3a8a", "line-width": 0.6, "line-opacity": 0.5 },
        });
        m.addLayer({
          id: "regions-line",
          type: "line",
          source: SOURCE,
          "source-layer": REGIONS_LAYER,
          minzoom: REGIONS_MIN_ZOOM,
          paint: { "line-color": "#1e3a8a", "line-width": 0.4, "line-opacity": 0.4 },
        });
        for (const [id, layer] of [
          ["countries-selected", COUNTRIES_LAYER],
          ["regions-selected", REGIONS_LAYER],
        ] as const) {
          m.addLayer({
            id,
            type: "line",
            source: SOURCE,
            "source-layer": layer,
            filter: codeFilter([]),
            paint: { "line-color": "#f59e0b", "line-width": 3 },
          });
        }

        m.addSource(POINTS, { type: "geojson", data: EMPTY_POINTS });
        for (const level of POINT_LEVELS) {
          const filter: FilterSpecification = ["==", ["get", "level"], level];
          m.addLayer({
            id: pointCircles[level],
            type: "circle",
            source: POINTS,
            minzoom: POINT_ZOOMS[level],
            filter,
            paint: {
              // Heavier points are bigger; checked words are violet, unchecked ones amber
              "circle-radius": ["interpolate", ["linear"], ["get", "weight"], 0, 4, 3, 7, 10, 10],
              // Disputed ones ("no" votes brought them to 0 or below) are grey and faint
              "circle-color": [
                "case",
                ["get", "disputed"],
                "#9ca3af",
                ["get", "unverified"],
                "#f59e0b",
                "#7c3aed",
              ],
              "circle-opacity": ["case", ["get", "disputed"], 0.6, 1],
              "circle-stroke-color": "#ffffff",
              "circle-stroke-width": 1.5,
            },
          });
          m.addLayer({
            id: `points-word-${level}`,
            type: "symbol",
            source: POINTS,
            minzoom: POINT_ZOOMS[level],
            filter,
            layout: {
              "text-field": ["get", "spelling"],
              "text-font": ["Noto Sans Regular"],
              "text-size": 12,
              "text-offset": [0, 1.1],
              "text-anchor": "top",
            },
            paint: {
              "text-color": ["case", ["get", "disputed"], "#6b7280", "#1f2937"],
              "text-halo-color": "#ffffff",
              "text-halo-width": 1.5,
            },
          });
        }

        const pointAt = (e: MapMouseEvent): PointProps | undefined => {
          const feature = m.queryRenderedFeatures(e.point, { layers: pointCircles })[0];
          if (!feature) return undefined;
          // GeoJSON sources hand objects back as JSON strings
          const props = { ...feature.properties } as Record<string, unknown>;
          for (const key of ["variety_names", "place_names"]) {
            if (typeof props[key] === "string") props[key] = JSON.parse(props[key] as string);
          }
          return props as PointProps;
        };

        // Regions are drawn above their country, so prefer them under the cursor.
        const featureAt = (e: MapMouseEvent): MapGeoJSONFeature | undefined => {
          const layers = ["regions-fill", "countries-fill"].filter((id) => m.getLayer(id));
          return m.queryRenderedFeatures(e.point, { layers })[0];
        };

        let hovered: MapGeoJSONFeature | undefined;
        const setHover = (feature: MapGeoJSONFeature | undefined) => {
          if (hovered?.id !== undefined) {
            m.setFeatureState(
              { source: SOURCE, sourceLayer: hovered.sourceLayer, id: hovered.id },
              { hover: false },
            );
          }
          hovered = feature;
          if (feature?.id !== undefined) {
            m.setFeatureState(
              { source: SOURCE, sourceLayer: feature.sourceLayer, id: feature.id },
              { hover: true },
            );
          }
          setHovered(feature ? (feature.properties as RegionProps) : null);
          m.getCanvas().style.cursor = feature ? "pointer" : "";
        };

        m.on("mousemove", (e) => {
          if (pointAt(e)) {
            setHover(undefined);
            m.getCanvas().style.cursor = "pointer";
            return;
          }
          const feature = featureAt(e);
          if (feature?.id !== hovered?.id || feature?.sourceLayer !== hovered?.sourceLayer) {
            setHover(feature);
          }
        });
        m.on("mouseout", () => setHover(undefined));
        m.on("click", (e) => {
          const point = pointAt(e);
          if (point) {
            onPointRef.current?.(point);
            return;
          }
          const props = featureAt(e)?.properties as RegionProps | undefined;
          if (props) {
            onSelectRef.current({
              code: props.code,
              name: regionName(localeRef.current, props),
              parentCode: props.parent_code || null,
            });
          }
        });
        setLoaded(true);
      });
    });

    return () => {
      cancelled = true;
      mapRef.current?.remove();
      mapRef.current = null;
    };
  }, []);

  useEffect(() => {
    const m = mapRef.current;
    if (!loaded || !m) return;
    const selected = codeFilter(selectedCode ? [selectedCode] : []);
    m.setFilter("countries-highlight", codeFilter(highlightCodes));
    m.setFilter("regions-highlight", codeFilter(highlightCodes));
    m.setFilter("countries-selected", selected);
    m.setFilter("regions-selected", selected);
  }, [loaded, highlightCodes, selectedCode]);

  useEffect(() => {
    const m = mapRef.current;
    if (!loaded || !m) return;
    const entries = Object.entries(colors ?? {});
    for (const [layer, plain] of [
      ["countries-highlight", HIGHLIGHT_COLORS.countries],
      ["regions-highlight", HIGHLIGHT_COLORS.regions],
    ] as const) {
      if (entries.length === 0) {
        m.setPaintProperty(layer, "fill-color", plain);
        m.setPaintProperty(layer, "fill-opacity", layer === "countries-highlight" ? 0.35 : 0.3);
      } else {
        m.setPaintProperty(layer, "fill-color", [
          "match",
          ["get", "code"],
          ...entries.flat(),
          OTHER_FAMILY,
        ] as unknown as string);
        m.setPaintProperty(layer, "fill-opacity", 0.55);
      }
    }
  }, [loaded, colors]);

  useEffect(() => {
    const m = mapRef.current;
    if (!loaded || !m) return;
    (m.getSource(POINTS) as GeoJSONSource | undefined)?.setData(points ?? EMPTY_POINTS);
  }, [loaded, points]);

  useEffect(() => {
    if (!snapshotRef) return;
    snapshotRef.current = (text) => {
      const m = mapRef.current;
      const container = containerRef.current;
      return m && container ? snapshotMap(m, container, text) : Promise.resolve(null);
    };
  }, [snapshotRef]);

  useEffect(() => {
    const m = mapRef.current;
    if (!loaded || !m || !bounds || bounds.length !== 4) return;
    const [west, south, east, north] = bounds;
    m.fitBounds(
      [
        [west, south],
        [east, north],
      ],
      { padding: 40, maxZoom: 7 },
    );
  }, [loaded, bounds]);

  useEffect(() => {
    const m = mapRef.current;
    const MarkerClass = markerClassRef.current;
    if (!loaded || !m || !MarkerClass) return;

    const features = labels?.features ?? [];
    // Countries whose regions have their own labels: zooming in swaps the country label for them.
    const countriesWithRegions = new Set(
      features.filter((f) => f.properties.level === "adm1").map((f) => f.properties.parent_code),
    );

    markersRef.current.forEach((marker) => marker.remove());
    markersRef.current = features.map((feature) => {
      const { code, text, level, dialect } = feature.properties;
      // HTML labels render every script (Hebrew, Georgian, CJK, ...) with the browser's fonts.
      const el = document.createElement("div");
      el.textContent = text;
      el.className = `max-w-40 truncate rounded px-1.5 py-0.5 text-xs font-semibold shadow cursor-pointer ${
        dialect ? "bg-violet-100 text-violet-950" : "bg-white/90 text-black"
      }`;
      el.title = text;
      el.dataset.code = code;
      el.dataset.level = level;
      el.addEventListener("click", (e) => {
        e.stopPropagation();
        const { name_en, name_uk, names, parent_code } = feature.properties;
        onSelectRef.current({
          code,
          name: localized(localeRef.current, name_en, name_uk, names),
          parentCode: parent_code,
        });
      });
      const [lng, lat] = feature.geometry.coordinates;
      return new MarkerClass({ element: el }).setLngLat([lng, lat]).addTo(m);
    });

    // Labels arrive ordered by importance; hide any label that would overlap a more
    // important one. Overlaps only change with zoom, so re-check on zoom, not on pan.
    const declutter = () => {
      const zoomedIn = m.getZoom() >= REGIONS_MIN_ZOOM;
      const gap = m.getZoom() < ZOOMED_OUT ? LABEL_GAP_ZOOMED_OUT : LABEL_GAP;
      const shown: DOMRect[] = [];
      for (const marker of markersRef.current) {
        const el = marker.getElement();
        const isRegion = el.dataset.level === "adm1";
        const replacedByRegions = !isRegion && countriesWithRegions.has(el.dataset.code ?? "");
        if (isRegion ? !zoomedIn : zoomedIn && replacedByRegions) {
          el.style.visibility = "hidden";
          continue;
        }
        el.style.visibility = "visible";
        const rect = el.getBoundingClientRect();
        const overlaps = shown.some(
          (r) =>
            rect.left < r.right + gap &&
            rect.right + gap > r.left &&
            rect.top < r.bottom + gap &&
            rect.bottom + gap > r.top,
        );
        if (overlaps) el.style.visibility = "hidden";
        else shown.push(rect);
      }
    };
    declutter();
    m.on("zoomend", declutter);
    return () => {
      m.off("zoomend", declutter);
    };
  }, [loaded, labels]);

  // With colours by origin, each word label gets its family's colour mark.
  useEffect(() => {
    for (const marker of markersRef.current) {
      const el = marker.getElement();
      const color = colors?.[el.dataset.code ?? ""];
      el.style.borderLeft = color ? `4px solid ${color}` : "";
    }
  }, [colors, labels, loaded]);

  const hoveredName = hovered && regionName(locale, hovered);

  return (
    <div className="relative h-full w-full">
      {/* Inline style: maplibre adds .maplibregl-map { position: relative } to this element,
          which would override an `absolute` class and collapse the map to zero height. */}
      <div ref={containerRef} style={{ position: "absolute", inset: 0 }} />
      {hoveredName && (
        <div className="pointer-events-none absolute left-3 top-3 rounded-md bg-white/90 px-3 py-1.5 text-sm text-black shadow">
          {hoveredName}
        </div>
      )}
    </div>
  );
}
