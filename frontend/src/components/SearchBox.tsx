"use client";

import { useLocale, useTranslations } from "next-intl";
import { useEffect, useId, useRef, useState } from "react";

import { useRouter } from "@/i18n/navigation";
import { localized, searchWords, type SearchHit } from "@/lib/api";
import { COIN_LOCALE, type CoinHit, searchCoined } from "@/lib/coin";
import { recordMissing } from "@/lib/feedback";

const DEBOUNCE_MS = 250;
// A search with no results is recorded (for the dictionary's to-do list) once the visitor
// stops typing for this long, so half-typed words are not recorded.
const MISSING_AFTER_MS = 2000;

export default function SearchBox({ onSelect }: { onSelect: (hit: SearchHit) => void }) {
  const t = useTranslations("Search");
  const locale = useLocale();
  const router = useRouter();
  const listId = useId();
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<SearchHit[]>([]);
  // Winners of the game "A word is missing": listed apart, they are not real words
  const [coined, setCoined] = useState<CoinHit[]>([]);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const [error, setError] = useState(false);
  // The query the current hits belong to (hits of an older query may still be shown)
  const [resultFor, setResultFor] = useState("");
  const recorded = useRef(new Set<string>());

  const noResults = !error && hits.length === 0 && coined.length === 0 && resultFor !== "" && resultFor === query.trim();

  const record = (q: string) => {
    if (recorded.current.has(q)) return;
    recorded.current.add(q);
    recordMissing(q).catch(() => {});
  };

  useEffect(() => {
    if (!noResults) return;
    const timer = setTimeout(() => record(resultFor), MISSING_AFTER_MS);
    return () => clearTimeout(timer);
  }, [noResults, resultFor]);

  useEffect(() => {
    const q = query.trim();
    if (!q) return;
    const controller = new AbortController();
    const timer = setTimeout(() => {
      Promise.all([
        searchWords(q, locale, controller.signal),
        // Without the game's words the search still works
        locale === COIN_LOCALE ? searchCoined(q).catch(() => []) : [],
      ])
        .then(([result, winners]) => {
          if (controller.signal.aborted) return;
          setHits(result);
          setCoined(winners);
          setResultFor(q);
          setActive(0);
          setError(false);
        })
        .catch((e: unknown) => {
          if (!controller.signal.aborted) {
            console.error(e);
            setError(true);
          }
        });
    }, DEBOUNCE_MS);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [query, locale]);

  const choose = (hit: SearchHit) => {
    onSelect(hit);
    setQuery(hit.matched_spelling);
    setOpen(false);
  };

  const chooseCoined = (hit: CoinHit) => {
    router.push(`/games/word/${hit.id}`);
    setQuery(hit.word);
    setOpen(false);
  };

  // The coined word typed in full comes first, else after the real words
  const coinedFirst = coined[0]?.exact ?? false;
  const coinedAt = coinedFirst ? 0 : hits.length;
  const hitsAt = coinedFirst ? coined.length : 0;
  const total = hits.length + coined.length;
  const coinedList = coined.map((hit, i) => (
    <li
      key={`coined-${hit.id}`}
      role="option"
      aria-selected={coinedAt + i === active}
      onMouseDown={(e) => {
        e.preventDefault();
        chooseCoined(hit);
      }}
      onMouseEnter={() => setActive(coinedAt + i)}
      className={`cursor-pointer border-y border-dashed border-violet-300 px-3 py-2 ${
        coinedAt + i === active ? "bg-violet-100" : "bg-violet-50"
      }`}
    >
      <div className="font-medium">✨ {hit.word}</div>
      <div className="text-xs text-black/60">{hit.situation}</div>
      <div className="text-xs text-violet-800">{t("coined")}</div>
    </li>
  ));

  const showList = open && query.trim().length > 0;

  return (
    <div className="relative order-last w-full basis-full sm:order-none sm:max-w-md sm:min-w-40 sm:flex-1 sm:basis-0">
      <input
        type="search"
        role="combobox"
        aria-expanded={showList}
        aria-controls={listId}
        aria-label={t("label")}
        placeholder={t("placeholder")}
        value={query}
        onChange={(e) => {
          setQuery(e.target.value);
          if (!e.target.value.trim()) {
            setHits([]);
            setCoined([]);
          }
          setOpen(true);
        }}
        onFocus={() => setOpen(true)}
        onBlur={() => setOpen(false)}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown") setActive((i) => Math.min(i + 1, total - 1));
          else if (e.key === "ArrowUp") setActive((i) => Math.max(i - 1, 0));
          else if (e.key === "Enter" && coined[active - coinedAt])
            chooseCoined(coined[active - coinedAt]);
          else if (e.key === "Enter" && hits[active - hitsAt]) choose(hits[active - hitsAt]);
          else if (e.key === "Enter" && noResults) record(resultFor);
          else if (e.key === "Escape") setOpen(false);
        }}
        className="w-full rounded-md border border-black/15 bg-transparent px-3 py-1.5 dark:border-white/20"
      />
      {showList && (
        <ul
          id={listId}
          role="listbox"
          className="absolute z-20 mt-1 max-h-96 w-full overflow-auto rounded-md border border-black/10 bg-white text-black shadow-lg"
        >
          {error && <li className="px-3 py-2 text-sm text-red-700">{t("error")}</li>}
          {noResults && <li className="px-3 py-2 text-sm text-black/60">{t("noResults")}</li>}
          {coinedFirst && coinedList}
          {hits.map((hit, i) => {
            const { concept } = hit;
            const description = localized(locale, concept.description_en, concept.description_uk, concept.descriptions);
            const language = localized(locale, hit.matched_language_en, hit.matched_language_uk, hit.matched_language_names);
            const gloss = localized(locale, concept.gloss_en, concept.gloss_uk, concept.glosses);
            // Look-alikes ("panca" for "pancake"): under their own heading, the matched word first
            const firstLookalike = hit.lookalike && !hits[i - 1]?.lookalike;
            return [
              firstLookalike && (
                <li
                  key="lookalikes"
                  role="presentation"
                  className="border-t border-black/10 px-3 pt-2 pb-1 text-xs font-medium tracking-wide text-black/50 uppercase"
                >
                  {t("lookalikes")}
                </li>
              ),
              <li
                key={concept.id}
                role="option"
                aria-selected={hitsAt + i === active}
                // mousedown fires before the input's blur, which would close the list first
                onMouseDown={(e) => {
                  e.preventDefault();
                  choose(hit);
                }}
                onMouseEnter={() => setActive(hitsAt + i)}
                className={`cursor-pointer px-3 py-2 ${hitsAt + i === active ? "bg-blue-50" : ""}`}
              >
                {hit.lookalike ? (
                  <div className="text-sm">
                    <span className="font-medium">{t("matched", { word: hit.matched_spelling, language })}</span>
                    <span className="text-black/60"> — {gloss}</span>
                  </div>
                ) : (
                  <>
                    <div className="font-medium">{gloss}</div>
                    {description && <div className="text-xs text-black/60">{description}</div>}
                    <div className="text-xs text-black/50">
                      {t("matched", { word: hit.matched_spelling, language })}
                    </div>
                  </>
                )}
              </li>,
            ];
          })}
          {!coinedFirst && coinedList}
        </ul>
      )}
    </div>
  );
}
