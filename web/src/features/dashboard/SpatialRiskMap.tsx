"use client";

import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";

import { buttonClassName } from "@/components/Button";
import { Skeleton } from "@/components/Skeleton";
import {
  getCurrentAccessToken,
  getStoredAuthSession,
  onAuthSessionCleared,
} from "@/lib/authClient";
import { fetchRiskMap, type MapArea, type MapResponse } from "@/lib/dashboardClient";
import { clearMapOutlines, loadWithOutlines } from "@/lib/mapOutlines";
import { submitPrediction } from "@/lib/planningClient";

import styles from "./SpatialRiskMap.module.css";

/**
 * Where the risk sits, drawn as administrative areas.
 *
 * Hand-rolled SVG rather than a mapping library: the shapes arrive as GeoJSON
 * already simplified by the server, the projection needed is a local equirectangular
 * fit to a bounding box, and that is the whole job. A tile layer would add a
 * dependency, a basemap licence and a network call for no gain.
 *
 * Two rules the drawing must keep:
 *
 * - An area with no fitted model, or no computed month, is always drawn -
 *   never omitted. Leaving it out redraws the country as though the gap were
 *   sea, which tells the reader those places are fine. The two absences get
 *   different patterns because they need different things from the reader:
 *   "not run yet" is a selection away, "not integrated" needs a fitted model.
 * - These are area-level values on administrative shapes. They are not a
 *   modelled grid and must not be rendered as cells, which would imply a
 *   spatial resolution the model does not have.
 */

type Props = {
  embedded?: boolean;
  dataRefreshKey?: number;
  geographyId: string;
  /** The framed place's name, for the heading: "constituencies in Mombasa". */
  placeName?: string;
  accessToken?: string;
  month?: string | null;
  outcome?: string;
  /** Highlighted area, as an AppGeography id. */
  selectedGeographyId?: string | null;
  /**
   * Several highlighted areas (Configure plan's districts): each toggles with
   * `onSelect` and reports aria-pressed; the others are not dimmed.
   */
  selectedGeographyIds?: ReadonlySet<string>;
  /** Zoom in on the selected area, so a small one (Mombasa among Kenya's
   * counties) can be seen and clicked; "Zoom out" returns to the frame. */
  zoomToSelection?: boolean;
  /** Name each area on the map itself, so a reader need not hover to know
   * which is which. Areas too small for a name go unlabelled. */
  labels?: boolean;
  /** Keep the heading for assistive technology only, when the card around
   * the map already shows one. */
  headingHidden?: boolean;
  onSelect?: (geographyId: string) => void;
  /** Whether this user may queue a run for an area that has none. */
  canPrepare?: boolean;
  /**
   * Where the values come from when not the live risk map, e.g. the Kenya
   * outlook tables. `key` must change whenever the selection changes.
   */
  source?: {
    key: string;
    /** Separate views may share outlines, but must not reuse each other's values. */
    cacheScope?: string;
    /** `geometry: false` asks for values only; a source may ignore it. */
    load: (accessToken: string, geometry?: boolean) => Promise<MapResponse>;
  };
  /**
   * How values read: classes, legend, wording. Defaults to the attributable
   * share's fixed percent bands; another measure (the vulnerability index)
   * brings its own.
   */
  scale?: MapScale;
};

export type MapBand = { upper: number; label: string; fill: string };

export type MapScale = {
  /** Names the measure; keeps one measure's cached frame from seeding another's. */
  id: string;
  /** Lowest first. `upper` is inclusive and read against `value_percent`. */
  bands: readonly MapBand[];
  /** Card heading; `{areas}` becomes the plural area level ("divisions"). */
  heading: string;
  /** Visible title over the legend, when the bands need one. */
  legendTitle?: string;
  /** An area's value as one phrase, e.g. "12% attributable". */
  formatValue: (area: MapArea) => string;
  /** The band label for an area whose class is decided elsewhere. */
  classify?: (area: MapArea) => string | null;
  /** Wording for this measure's own missing reasons: [value, hint]. */
  missing?: Record<string, { value: string; hint: string }>;
  /** Hint under a value in the tooltip. */
  valueHint?: string;
};

// Dashboard query-string changes can remount this component even when the map
// scope has not changed (for example, selecting another county). Keep the
// expensive, parent-level map response outside the component so those
// navigations reuse it. The signed-in user, not the token, is part of the
// key: the token rotates every few minutes and keying on it refetched the
// map each time. Sign-out clears the caches so the next user starts empty;
// the small bound keeps a long-lived tab from accumulating entries.
const mapCache = new Map<string, MapResponse>();
const mapFrameCache = new Map<string, MapResponse>();
const mapRequests = new Map<string, Promise<MapResponse>>();
// The last map shown for each measure: a drill to a place not loaded yet
// keeps it on screen, dimmed, instead of blanking to the skeleton.
const lastPainted = new Map<string, MapResponse>();
// Enough for a country's places at a few months and outcomes; each entry is
// one frame's simplified shapes.
const MAX_CACHED_MAPS = 60;
// How long a pointer rests on an area before its own map is fetched, so the
// click that opens it finds it ready.
const PREFETCH_DELAY_MS = 150;

/** Drop every kept map: on sign-out, and when saved model settings change
 * which values a map may show. */
export function clearMapCaches() {
  clearMapOutlines();
  mapCache.clear();
  mapFrameCache.clear();
  mapRequests.clear();
  lastPainted.clear();
}

onAuthSessionCleared(clearMapCaches);

/**
 * Fetch a map into the cache before it is shown, e.g. the risk card's other
 * tabs, so switching to one recolours the map at once. Same keys as the
 * component, so the mounted map finds it.
 */
export function prefetchMapSource(
  geographyId: string,
  accessToken: string,
  source: NonNullable<Props["source"]>,
  scale: MapScale = ATTRIBUTABLE_SCALE,
) {
  const userKey = getStoredAuthSession()?.user.userId ?? "";
  void loadMap(
    `${userKey}:${geographyId}:${source.key}`,
    `${userKey}:${geographyId}:${scale.id}:${source.cacheScope ?? "monthly"}`,
    geographyId,
    accessToken,
    undefined,
    undefined,
    false,
    source,
  ).catch(() => undefined);
}

function rememberMap(key: string, frameKey: string, data: MapResponse) {
  mapCache.delete(key);
  mapCache.set(key, data);
  mapFrameCache.delete(frameKey);
  mapFrameCache.set(frameKey, data);
  while (mapCache.size > MAX_CACHED_MAPS) {
    const oldest = mapCache.keys().next().value;
    if (oldest === undefined) break;
    mapCache.delete(oldest);
  }
  while (mapFrameCache.size > MAX_CACHED_MAPS) {
    const oldest = mapFrameCache.keys().next().value;
    if (oldest === undefined) break;
    mapFrameCache.delete(oldest);
  }
}

function loadMap(
  key: string,
  frameKey: string,
  geographyId: string,
  accessToken: string,
  month: string | null | undefined,
  outcome: string | undefined,
  force: boolean,
  source?: Props["source"],
): Promise<MapResponse> {
  if (!force) {
    const cached = mapCache.get(key);
    if (cached) return Promise.resolve(cached);
    const pending = mapRequests.get(key);
    if (pending) return pending;
  }

  const request = loadWithOutlines(geographyId, (geometry) =>
    source
      ? source.load(getCurrentAccessToken() ?? accessToken, geometry)
      : fetchRiskMap(geographyId, accessToken, { month, outcome, geometry }),
  )
    .then((response) => {
      rememberMap(key, frameKey, response);
      return response;
    })
    .finally(() => {
      if (mapRequests.get(key) === request) mapRequests.delete(key);
    });
  mapRequests.set(key, request);
  return request;
}

export function SpatialRiskMap({
  embedded = false,
  dataRefreshKey = 0,
  geographyId,
  placeName,
  accessToken,
  month,
  outcome,
  selectedGeographyId,
  selectedGeographyIds,
  zoomToSelection = false,
  labels = false,
  headingHidden = false,
  onSelect,
  canPrepare = false,
  source,
  scale = ATTRIBUTABLE_SCALE,
}: Props) {
  const id = useId();
  const hasToken = Boolean(accessToken);
  const tokenRef = useRef(accessToken);
  tokenRef.current = accessToken;
  const userKey = getStoredAuthSession()?.user.userId ?? "";
  const requestKey = source
    ? `${userKey}:${geographyId}:${source.key}`
    : `${userKey}:${geographyId}:${outcome}:${month}`;
  // Values change with month and outcome, but the administrative frame does
  // not. Seed a remount from the last response for this country/session so a
  // URL change updates the colours in place rather than blanking the map and
  // flashing its skeleton. A genuinely different country has no frame entry
  // and still gets the honest first-load placeholder.
  const frameKey = `${userKey}:${geographyId}:${scale.id}:${source?.cacheScope ?? "monthly"}`;
  const paintKey = `${userKey}:${scale.id}:${source?.cacheScope ?? "monthly"}`;
  const [result, setResult] = useState<{
    key: string;
    data: MapResponse;
  } | null>(() => {
    const exact = mapCache.get(requestKey);
    if (exact) return { key: requestKey, data: exact };
    // The frame seed is another month's or outcome's values, so it keeps a
    // key that never matches and renders as updating until the fetch lands.
    const frame = mapFrameCache.get(frameKey) ?? lastPainted.get(paintKey);
    return frame ? { key: "", data: frame } : null;
  });
  // Keep the previous frame painted while a different geography arrives.
  // The subdued treatment below makes the transition clear without replacing
  // useful spatial context with a blank skeleton.
  const data = result?.data ?? null;
  // Any response for another month, outcome or place is stale: dim it and
  // never offer to calculate areas picked from its values.
  const isUpdating = result !== null && result.key !== requestKey;
  const [activeBand, setActiveBand] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  // Position travels with the hovered area so the tooltip can sit beside the
  // cursor. The browser's own <title> tooltip is unstyled, slow to appear and
  // cannot show a second line, which is most of what there is to say here.
  const [hovered, setHovered] = useState<{
    area: MapArea;
    x: number;
    y: number;
  } | null>(null);
  const [preparing, setPreparing] = useState(0);
  const [prepareError, setPrepareError] = useState<string | null>(null);
  // Areas this browser session has already queued. Without it a failed run
  // would return to "not calculated", be picked up again on the next render,
  // and loop - queueing the same area forever.
  const queued = useRef<Set<string>>(new Set());
  const [refreshKey, setRefreshKey] = useState(0);

  useEffect(() => {
    const token = tokenRef.current;
    if (!geographyId || !token) {
      setResult(null);
      return;
    }
    let cancelled = false;
    setError(null);
    setHovered(null);
    loadMap(
      requestKey,
      frameKey,
      geographyId,
      token,
      month,
      outcome,
      refreshKey > 0 || dataRefreshKey > 0,
      source,
    )
      .then((response) => {
        lastPainted.set(paintKey, response);
        if (!cancelled) setResult({ key: requestKey, data: response });
      })
      .catch((cause: unknown) => {
        if (cancelled) return;
        setError(
          cause instanceof Error ? cause.message : "The map could not be loaded.",
        );
      });
    return () => {
      cancelled = true;
    };
  }, [
    geographyId,
    hasToken,
    month,
    outcome,
    refreshKey,
    requestKey,
    frameKey,
    paintKey,
    dataRefreshKey,
    source,
  ]);

  // Resting on an area fetches the map it opens, as Explore does, so the
  // click finds it ready. Only the dashboard's own monthly maps: a custom
  // source loads one fixed frame and cannot fetch another place's.
  const prefetchTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const prefetch = useCallback(
    (areaId: string | null | undefined) => {
      if (prefetchTimer.current) clearTimeout(prefetchTimer.current);
      const token = tokenRef.current;
      if (!areaId || !token || source || areaId === geographyId) return;
      prefetchTimer.current = setTimeout(() => {
        void loadMap(
          `${userKey}:${areaId}:${outcome}:${month}`,
          `${userKey}:${areaId}:${scale.id}:monthly`,
          areaId,
          token,
          month,
          outcome,
          false,
        ).catch(() => undefined);
      }, PREFETCH_DELAY_MS);
    },
    [geographyId, month, outcome, scale.id, source, userKey],
  );
  useEffect(
    () => () => {
      if (prefetchTimer.current) clearTimeout(prefetchTimer.current);
    },
    [],
  );

  useEffect(() => {
    if (!data?.areas.some((area) => area.missing_reason === "running")) return;
    const timer = setTimeout(() => setRefreshKey((value) => value + 1), 5000);
    return () => clearTimeout(timer);
  }, [data]);

  useEffect(() => {
    queued.current = new Set();
  }, [geographyId, month, outcome]);

  /** Areas that could be run now: modelled, not already running, no value.
   *
   * The selected area comes first. The map frames a leaf selection on its
   * siblings, so the list holds places the reader did not ask about, and the
   * visit's small allowance would otherwise be spent in map order - on other
   * divisions - while the one actually on screen stayed blank.
   */
  const runnable = useMemo(
    () =>
      (data?.areas ?? [])
        .filter(
          (area) =>
            area.value_percent === null &&
            area.missing_reason === "no_prediction" &&
            area.geography_id != null &&
            !queued.current.has(area.geography_id),
        )
        .sort((left, right) => {
          const leftSelected = left.geography_id === selectedGeographyId;
          const rightSelected = right.geography_id === selectedGeographyId;
          return Number(rightSelected) - Number(leftSelected);
        }),
    [data, selectedGeographyId],
  );

  const prepare = useCallback(
    async (areas: MapArea[]) => {
      if (!hasToken || !month || areas.length === 0) return;
      setPreparing(areas.length);
      setPrepareError(null);
      for (const area of areas) {
        if (!area.geography_id) continue;
        queued.current.add(area.geography_id);
        try {
          await submitPrediction(tokenRef.current ?? null, {
            geographyId: area.geography_id,
            planningMonth: month,
            target: "month",
            outcome,
          });
        } catch {
          queued.current.delete(area.geography_id);
          setPrepareError("Some areas could not be queued. You can try again.");
        }
      }
      setPreparing(0);
      // Pick up the queued rows so they switch to "loading data". Safe to
      // re-run the effect: the counter above has already spent this visit's
      // automatic allowance, so the refetch cannot start another batch.
      setRefreshKey((value) => value + 1);
    },
    [hasToken, month, outcome],
  );

  const shapes = useMemo(() => {
    if (!data) return [];
    // Older map responses include the frame's outline alongside its children.
    // A country/state fill must not obscure its county/division values.
    const areas = data.areas.filter(
      (area) =>
        area.geography_id !== geographyId ||
        !data.areas.some((other) => other.level !== area.level),
    );
    return projectAreas({ ...data, areas });
  }, [data, geographyId]);
  const [zoomDismissed, setZoomDismissed] = useState<string | null>(null);
  const zoom = useMemo(() => {
    if (!zoomToSelection || !selectedGeographyId || selectedGeographyId === geographyId)
      return null;
    if (zoomDismissed === selectedGeographyId) return null;
    const shape = shapes.find((item) => item.area.geography_id === selectedGeographyId);
    return shape ? zoomFor(shape.path) : null;
  }, [zoomToSelection, selectedGeographyId, geographyId, zoomDismissed, shapes]);
  const shaded = shapes.filter((shape) => shape.area.value_percent !== null);
  const highest = shaded.reduce(
    (peak, shape) =>
      (shape.area.value_percent ?? 0) > (peak?.area.value_percent ?? -1) ? shape : peak,
    null as ProjectedArea | null,
  );
  const areaLevel = pluralizeLevel(shapes[0]?.area.level);
  const heading = scale.heading.replace(
    "{areas}",
    placeName ? `${areaLevel} in ${placeName}` : areaLevel,
  );

  if (error) {
    return (
      <section
        className={embedded ? styles.embedded : styles.panel}
        aria-labelledby={`${id}-heading`}
      >
        {!embedded && <p className={styles.eyebrow}>Where the risk sits</p>}
        <h2
          id={`${id}-heading`}
          className={headingHidden ? styles.headingHidden : undefined}
        >
          {heading}
        </h2>
        <p className={styles.notice} role="alert">
          {error}
        </p>
        <button
          type="button"
          className={styles.prepareAll}
          onClick={() => {
            setError(null);
            setRefreshKey((value) => value + 1);
          }}
        >
          Try again
        </button>
      </section>
    );
  }

  return (
    <section
      className={embedded ? styles.embedded : styles.panel}
      aria-labelledby={`${id}-heading`}
    >
      {!embedded && <p className={styles.eyebrow}>Where the risk sits</p>}
      <h2
        id={`${id}-heading`}
        className={headingHidden ? styles.headingHidden : undefined}
      >
        {heading}
      </h2>

      {shapes.length === 0 ? (
        data ? (
          <p className={styles.notice} role="status">
            No areas have boundaries to draw yet.
          </p>
        ) : (
          /* A placeholder shaped like the map, not a line of text. The card
             already has its heading by this point, so a "Loading the map…"
             sentence underneath read as a second, competing loader beside the
             page-level skeleton. */
          <div
            className={styles.loading}
            role="status"
            aria-label="Loading the risk map"
          >
            <Skeleton width="100%" height="16rem" radius="md" />
            <div className={styles.loadingLegend} aria-hidden="true">
              <Skeleton width="2rem" height="0.75rem" />
              <Skeleton width="6rem" height="0.5rem" radius="full" />
              <Skeleton width="2.5rem" height="0.75rem" />
            </div>
          </div>
        )
      ) : (
        <>
          <div className={styles.mapWrap}>
            <svg
              className={styles.map}
              data-transitioning={isUpdating || undefined}
              viewBox={`0 0 ${VIEW_WIDTH} ${VIEW_HEIGHT}`}
              role="group"
              aria-label={describe(shapes, highest, scale)}
              aria-busy={isUpdating}
              data-zoomed={zoom ? true : undefined}
            >
              <defs>
                {/* Two different absences, drawn differently. "Not run yet" is
                  a button press away; "no fitted model" needs a modeller. A
                  single grey for both hides a distinction a planner acts on. */}
                <pattern
                  id={`${id}-pending`}
                  width="5"
                  height="5"
                  patternUnits="userSpaceOnUse"
                >
                  <rect width="5" height="5" fill="var(--surface-muted, #f4f3ee)" />
                  <circle cx="1" cy="1" r="0.7" fill="var(--border-muted, #cfcabb)" />
                </pattern>
                {/* Work already in flight: a soft pulse, so a planner can see
                  the difference between "on its way" and "nobody asked". */}
                <pattern
                  id={`${id}-running`}
                  width="7"
                  height="7"
                  patternUnits="userSpaceOnUse"
                  patternTransform="rotate(45)"
                >
                  <rect width="7" height="7" fill="var(--surface-muted, #f4f3ee)" />
                  <line
                    x1="0"
                    y1="0"
                    x2="0"
                    y2="7"
                    stroke="var(--color-forest, #2f6f4e)"
                    strokeWidth="1.4"
                    opacity="0.45"
                  >
                    <animate
                      attributeName="opacity"
                      values="0.2;0.6;0.2"
                      dur="1.8s"
                      repeatCount="indefinite"
                    />
                  </line>
                </pattern>
                <pattern
                  id={`${id}-unmodelled`}
                  width="6"
                  height="6"
                  patternUnits="userSpaceOnUse"
                  patternTransform="rotate(45)"
                >
                  <rect width="6" height="6" fill="var(--surface-muted, #efeee8)" />
                  <line
                    x1="0"
                    y1="0"
                    x2="0"
                    y2="6"
                    stroke="var(--color-slate, #9a958a)"
                    strokeWidth="1.8"
                  />
                </pattern>
              </defs>
              <g
                className={styles.zoom}
                data-testid="map-zoom"
                style={{
                  transform: zoom
                    ? `translate(${zoom.x}px, ${zoom.y}px) scale(${zoom.k})`
                    : "none",
                }}
              >
                {shapes.map((shape) => {
                  const selected = selectedGeographyIds
                    ? shape.area.geography_id != null &&
                      selectedGeographyIds.has(shape.area.geography_id)
                    : selectedGeographyId != null &&
                      shape.area.geography_id === selectedGeographyId;
                  return (
                    <path
                      key={shape.area.admin_unit_id}
                      d={shape.path}
                      fillRule="evenodd"
                      className={styles.area}
                      data-selected={selected || undefined}
                      data-context-dim={
                        !selectedGeographyIds &&
                        selectedGeographyId !== geographyId &&
                        !selected
                          ? true
                          : undefined
                      }
                      aria-pressed={
                        selectedGeographyIds && onSelect && shape.area.geography_id
                          ? selected
                          : undefined
                      }
                      data-muted={
                        (activeBand !== null &&
                          activeBand !== legendLabelFor(shape.area, scale)) ||
                        undefined
                      }
                      role={onSelect && shape.area.geography_id ? "button" : undefined}
                      onKeyDown={(event) => {
                        if (
                          (event.key === "Enter" || event.key === " ") &&
                          onSelect &&
                          shape.area.geography_id
                        ) {
                          event.preventDefault();
                          onSelect(shape.area.geography_id);
                        }
                      }}
                      data-interactive={
                        onSelect && shape.area.geography_id ? true : undefined
                      }
                      fill={
                        shape.area.value_percent !== null
                          ? shadeFor(shape.area, scale)
                          : shape.area.missing_reason === "no_excess"
                            ? NO_EXCESS_FILL
                            : shape.area.missing_reason === "no_model" ||
                                shape.area.missing_reason === "not_reported"
                              ? `url(#${id}-unmodelled)`
                              : shape.area.missing_reason === "running"
                                ? `url(#${id}-running)`
                                : `url(#${id}-pending)`
                      }
                      onMouseMove={(event) => {
                        const box =
                          event.currentTarget.ownerSVGElement?.getBoundingClientRect();
                        setHovered({
                          area: shape.area,
                          x: event.clientX - (box?.left ?? 0),
                          y: event.clientY - (box?.top ?? 0),
                        });
                      }}
                      onMouseEnter={() => prefetch(shape.area.geography_id)}
                      onMouseLeave={() => {
                        setHovered(null);
                        prefetch(null);
                      }}
                      onFocus={() => {
                        setHovered({ area: shape.area, x: 0, y: 0 });
                        prefetch(shape.area.geography_id);
                      }}
                      onBlur={() => setHovered(null)}
                      tabIndex={onSelect && shape.area.geography_id ? 0 : undefined}
                      onClick={() => {
                        if (onSelect && shape.area.geography_id) {
                          onSelect(shape.area.geography_id);
                        }
                      }}
                      aria-label={label(shape.area, scale)}
                    />
                  );
                })}
                {labels
                  ? shapes.map((shape) => {
                      const at = labelPoint(shape.path);
                      return at ? (
                        <text
                          key={`label-${shape.area.admin_unit_id}`}
                          x={at.x}
                          y={at.y}
                          className={styles.label}
                          textAnchor="middle"
                          dominantBaseline="middle"
                          pointerEvents="none"
                          aria-hidden="true"
                        >
                          {shortName(shape.area.name)}
                        </text>
                      ) : null;
                    })
                  : null}
              </g>
            </svg>

            {zoom && selectedGeographyId ? (
              <button
                type="button"
                className={buttonClassName({ variant: "secondary", size: "sm" })}
                data-placement="map-corner"
                onClick={() => setZoomDismissed(selectedGeographyId)}
              >
                Zoom out
              </button>
            ) : null}

            {isUpdating ? (
              <span className={styles.transitionStatus} role="status">
                Updating map…
              </span>
            ) : null}

            {hovered ? (
              <div
                className={styles.tooltip}
                style={{ left: hovered.x, top: hovered.y }}
                role="presentation"
              >
                <span className={styles.tooltipName}>{hovered.area.name}</span>
                <span
                  className={styles.tooltipValue}
                  data-state={stateOf(hovered.area)}
                >
                  {valueLine(hovered.area, scale)}
                </span>
                <span className={styles.tooltipHint}>
                  {hintFor(hovered.area, scale)}
                </span>
              </div>
            ) : null}
          </div>

          {prepareError && (
            <p className={styles.notice} role="alert">
              {prepareError}
            </p>
          )}
          <div className={styles.actions}>
            <p className={styles.readout} aria-live="polite">
              {preparing > 0
                ? `Starting ${preparing} area${preparing === 1 ? "" : "s"}…`
                : hovered
                  ? label(hovered.area, scale)
                  : describe(shapes, highest, scale)}
            </p>
            {/* The explicit route stays open however small the automatic
                allowance is: a planner who wants the whole map now should not
                have to reload the page repeatedly to get it. */}
            {canPrepare && month && !isUpdating && runnable.length > 0 ? (
              <button
                type="button"
                className={styles.prepareAll}
                onClick={() => void prepare(runnable)}
                disabled={preparing > 0}
              >
                {/* "Calculate" rather than "prepare", matching what an
                    un-run area is labelled on the map itself, so the button
                    plainly finishes the sentence the map starts. */}
                Calculate {runnable.length} more
                {runnable.length === 1 ? " area" : " areas"}
              </button>
            ) : null}
          </div>

          <div
            className={styles.legend}
            role="group"
            aria-label={
              scale.legendTitle
                ? `${scale.legendTitle}: highlight a class`
                : "Highlight risk range"
            }
          >
            {scale.legendTitle ? (
              <span className={styles.legendTitle}>{scale.legendTitle}</span>
            ) : null}
            {[
              ...scale.bands,
              // Only drawn when the map has such areas (the outlook's ratio
              // below 1), so the near-white fill is never mistaken for low risk.
              ...(data?.areas.some((area) => area.missing_reason === "no_excess")
                ? [{ label: NO_EXCESS_LABEL, fill: NO_EXCESS_FILL }]
                : []),
              { label: "Unavailable", fill: "#dedbd4" },
            ].map((band) => (
              <button
                key={band.label}
                type="button"
                className={styles.legendItem}
                aria-pressed={activeBand === band.label}
                title={
                  activeBand === band.label
                    ? "Show all ranges"
                    : `Highlight ${band.label.toLowerCase()} areas`
                }
                onClick={() =>
                  setActiveBand(activeBand === band.label ? null : band.label)
                }
              >
                <span
                  className={styles.legendSwatch}
                  style={{ background: band.fill }}
                  aria-hidden="true"
                />
                {band.label}
              </button>
            ))}
          </div>
        </>
      )}
    </section>
  );
}

const VIEW_WIDTH = 640;
const VIEW_HEIGHT = 420;
const PADDING = 8;
/** The zoomed area fills at most this share of the view, and the zoom never
 * passes MAX_ZOOM, so its neighbours stay in sight for context. */
const ZOOM_FILL = 0.45;
const MAX_ZOOM = 8;

/** The translate and scale that centre a projected path in the view. */
function zoomFor(path: string): { x: number; y: number; k: number } | null {
  const numbers = path.match(/-?\d+(\.\d+)?/g)?.map(Number) ?? [];
  if (numbers.length < 4) return null;
  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;
  for (let index = 0; index + 1 < numbers.length; index += 2) {
    minX = Math.min(minX, numbers[index]);
    maxX = Math.max(maxX, numbers[index]);
    minY = Math.min(minY, numbers[index + 1]);
    maxY = Math.max(maxY, numbers[index + 1]);
  }
  const k = Math.min(
    MAX_ZOOM,
    (VIEW_WIDTH * ZOOM_FILL) / Math.max(maxX - minX, 1),
    (VIEW_HEIGHT * ZOOM_FILL) / Math.max(maxY - minY, 1),
  );
  // Only small areas zoom: a large one is already easy to see and click.
  if (k < 2) return null;
  const centreX = (minX + maxX) / 2;
  const centreY = (minY + maxY) / 2;
  return { x: VIEW_WIDTH / 2 - centreX * k, y: VIEW_HEIGHT / 2 - centreY * k, k };
}

/** The smallest box (in view units) that still fits a name. */
const LABEL_MIN_WIDTH = 30;
const LABEL_MIN_HEIGHT = 14;

/** Where an area's name sits: the centre of its box, or nowhere when too small. */
function labelPoint(path: string): { x: number; y: number } | null {
  const numbers = path.match(/-?\d+(\.\d+)?/g)?.map(Number) ?? [];
  if (numbers.length < 4) return null;
  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;
  for (let index = 0; index + 1 < numbers.length; index += 2) {
    minX = Math.min(minX, numbers[index]);
    maxX = Math.max(maxX, numbers[index]);
    minY = Math.min(minY, numbers[index + 1]);
    maxY = Math.max(maxY, numbers[index + 1]);
  }
  if (maxX - minX < LABEL_MIN_WIDTH || maxY - minY < LABEL_MIN_HEIGHT) return null;
  return { x: (minX + maxX) / 2, y: (minY + maxY) / 2 };
}

/** "Bhopal Division" → "Bhopal": the level is in the heading already. */
function shortName(name: string): string {
  return name.replace(/\s+(Division|District|County|Constituency)$/i, "");
}

type ProjectedArea = { area: MapArea; path: string };

/** Local equirectangular view, true scale at the bounds' middle latitude.
 * https://proj.org/en/stable/operations/projections/eqc.html
 * A display approximation for regional maps, not a measurement projection. */
function projectAreas(data: MapResponse): ProjectedArea[] {
  const [west, south, east, north] = data.bounds;
  if (
    [west, south, east, north].some((value) => !Number.isFinite(value)) ||
    east <= west ||
    north <= south ||
    south < -90 ||
    north > 90
  ) {
    return [];
  }
  const longitudeScale = Math.cos((((south + north) / 2) * Math.PI) / 180);
  const spanX = (east - west) * longitudeScale;
  const spanY = north - south;
  // Longitude degrees shorten away from the equator. Correct that before
  // fitting both axes with one scale, then centre the result.
  const scale = Math.min(
    (VIEW_WIDTH - PADDING * 2) / spanX,
    (VIEW_HEIGHT - PADDING * 2) / spanY,
  );
  const offsetX = (VIEW_WIDTH - spanX * scale) / 2;
  const offsetY = (VIEW_HEIGHT - spanY * scale) / 2;
  const toX = (lon: number) => (lon - west) * longitudeScale * scale + offsetX;
  const toY = (lat: number) => (north - lat) * scale + offsetY;

  return data.areas.flatMap((area) => {
    const path = geometryToPath(area.geometry, toX, toY);
    return path ? [{ area, path }] : [];
  });
}

function geometryToPath(
  geometry: MapArea["geometry"],
  toX: (lon: number) => number,
  toY: (lat: number) => number,
): string {
  if (!geometry) return "";
  const polygons =
    geometry.type === "MultiPolygon"
      ? (geometry.coordinates as number[][][][])
      : geometry.type === "Polygon"
        ? [geometry.coordinates as number[][][]]
        : [];
  const parts: string[] = [];
  for (const polygon of polygons) {
    for (const ring of polygon) {
      if (
        ring.length < 4 ||
        ring.some(([lon, lat]) => !Number.isFinite(lon) || !Number.isFinite(lat))
      )
        continue;
      const points = ring.map(
        ([lon, lat]) => `${toX(lon).toFixed(1)},${toY(lat).toFixed(1)}`,
      );
      parts.push(`M${points.join("L")}Z`);
    }
  }
  return parts.join(" ");
}

/**
 * Four fixed bands rather than a continuous ramp.
 *
 * Two reasons. A reader cannot resolve a shade into a number from a gradient,
 * so the legend has to be readable as text — "10–15%" says what a colour
 * means, a gradient bar only says "more". And the breaks are fixed rather
 * than fitted to what is on screen: a scale that rescales itself per
 * selection makes a quiet month look exactly as alarming as a severe one,
 * because the darkest area is always the darkest colour.
 */
export const RISK_BANDS = [
  { upper: 5, label: "0–5%", fill: "#f2edcf" },
  { upper: 10, label: "5–10%", fill: "#d9a441" },
  { upper: 15, label: "10–15%", fill: "#c4632a" },
  { upper: Infinity, label: ">15%", fill: "#a3154f" },
] as const;

function bandFor(area: MapArea, scale: MapScale): MapBand {
  const percent = area.value_percent ?? 0;
  const named = scale.classify?.(area);
  return (
    scale.bands.find((band) => band.label === named) ??
    scale.bands.find((band) => percent <= band.upper) ??
    scale.bands[0]
  );
}

const ATTRIBUTABLE_SCALE: MapScale = {
  id: "attributable",
  bands: RISK_BANDS,
  heading: "Risk across {areas} · area-level estimates",
  formatValue: (area) =>
    `${(area.value_percent ?? 0).toLocaleString("en", { maximumFractionDigits: 2 })}% attributable`,
};

function pluralizeLevel(level?: string): string {
  if (!level) return "areas";
  const label = level.replaceAll("_", " ").toLowerCase();
  if (label.startsWith("geo level")) return "areas";
  if (label.endsWith("y")) return `${label.slice(0, -1)}ies`;
  if (label.endsWith("s")) return label;
  return `${label}s`;
}

function shadeFor(area: MapArea, scale: MapScale): string {
  return bandFor(area, scale).fill;
}

type AbsentState = "running" | "pending" | "unmodelled" | "noExcess" | "notReported";

function stateOf(area: MapArea): "value" | AbsentState {
  if (area.value_percent !== null) return "value";
  if (area.missing_reason === "running") return "running";
  if (area.missing_reason === "no_model") return "unmodelled";
  if (area.missing_reason === "no_excess") return "noExcess";
  if (area.missing_reason === "not_reported") return "notReported";
  return "pending";
}

/** A ratio below 1: no attributable share is shown, and none is implied. */
const NO_EXCESS_FILL = "#fbfaf6";
const NO_EXCESS_LABEL = "No heat excess";

/** The legend entry an area belongs to, for highlighting by legend. */
function legendLabelFor(area: MapArea, scale: MapScale): string {
  if (area.value_percent !== null) return bandFor(area, scale).label;
  return area.missing_reason === "no_excess" ? NO_EXCESS_LABEL : "Unavailable";
}

function valueLine(area: MapArea, scale: MapScale): string {
  if (area.value_percent !== null) return scale.formatValue(area);
  const own = area.missing_reason ? scale.missing?.[area.missing_reason] : undefined;
  if (own) return own.value;
  return {
    running: "Loading data…",
    unmodelled: "Not integrated",
    pending: "Not calculated yet",
    noExcess: NO_EXCESS_LABEL,
    notReported: "Not reported",
  }[stateOf(area) as AbsentState];
}

function hintFor(area: MapArea, scale: MapScale): string {
  if (area.value_percent !== null) {
    return area.on_training_support === false
      ? "Outside the model's training range"
      : (scale.valueHint ?? "Select to open this area");
  }
  const own = area.missing_reason ? scale.missing?.[area.missing_reason] : undefined;
  if (own) return own.hint;
  return {
    running: "Fetching observations and scoring them",
    unmodelled: "No model has been fitted for this area",
    pending: "Select this area to run it",
    noExcess: "Estimate below 1, so no attributable share",
    notReported: "No summary is reported for this choice",
  }[stateOf(area) as AbsentState];
}

function label(area: MapArea, scale: MapScale): string {
  if (area.value_percent !== null) {
    return `${area.name}: ${scale.formatValue(area)}`;
  }
  // Say which kind of absence it is, because each needs something different
  // from the reader: one is already on its way, one is a selection away, one
  // needs a fitted model.
  return `${area.name}: ${valueLine(area, scale).replace("…", "")} — ${hintFor(area, scale)}`;
}

function describe(
  shapes: ProjectedArea[],
  highest: ProjectedArea | null,
  scale: MapScale,
): string {
  const shaded = shapes.filter(
    (shape) =>
      shape.area.value_percent !== null || shape.area.missing_reason === "no_excess",
  ).length;
  if (shaded === 0) {
    return `No area has a result yet — ${shapes.length} areas shown, no estimates available.`;
  }
  const peak = highest
    ? `, highest in ${highest.area.name}${
        scale === ATTRIBUTABLE_SCALE
          ? ` at ${(highest.area.value_percent ?? 0).toLocaleString("en", { maximumFractionDigits: 2 })}%`
          : ` (${scale.formatValue(highest.area)})`
      }`
    : "";
  return `${shaded} of ${shapes.length} areas have a result${peak}.`;
}
