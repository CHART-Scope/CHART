"use client";

import { useEffect, useMemo, useRef, useState } from "react";

import styles from "./ClimateLab.module.css";

/* The lab reproduces canvas boards 36e to 36g: one day in one place at
 * ERA5-Land's 10 km and at Expert Analytics' 100 m, the difference between
 * them, and a north to south profile. Local design work; see lab.py. */

type Packed = {
  ny: number;
  nx: number;
  scale: number;
  nodata: number;
  stride: number;
  values: string;
  north: number;
  south: number;
  west: number;
  east: number;
};

type Coarse = {
  ny: number;
  nx: number;
  north: number;
  south: number;
  west: number;
  east: number;
  cell: number;
  values: (number | null)[][];
  inside: boolean[][] | null;
};

type LabResponse = {
  place: string;
  name: string;
  date: string;
  variable: string;
  status: string;
  regions: { region_id: string; name: string }[];
  outline: { features: { properties: { name: string }; geometry: Geometry }[] };
  frame: { north: number; south: number; west: number; east: number };
  fine: Packed;
  coarse: Coarse | null;
  coarse_unavailable: string | null;
  diff: Packed | null;
  stats: Record<string, number | null>;
  profile: {
    lon: number;
    samples: { lat: number; fine: number | null; coarse: number | null }[];
  };
  places: Record<string, string>;
  window: [string, string] | null;
};

type Geometry =
  | { type: "Polygon"; coordinates: number[][][] }
  | { type: "MultiPolygon"; coordinates: number[][][][] };

type View = "resolutions" | "difference";

const MAP_HEIGHT = 760;
const MAP_WIDTH = 560;
const VARIABLES = [
  { value: "temperature_2m", label: "Daily mean" },
  { value: "temperature_2m_min", label: "Daily minimum" },
];

export function ClimateLab() {
  const [place, setPlace] = useState("bhopal");
  const [day, setDay] = useState("2026-12-07");
  const [variable, setVariable] = useState("temperature_2m");
  const [view, setView] = useState<View>("resolutions");
  const [data, setData] = useState<LabResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    fetch(`/api/chart/climate/lab/${place}?date=${day}&variable=${variable}`, {
      signal: controller.signal,
    })
      .then(async (response) => {
        if (!response.ok) {
          const body = (await response.json().catch(() => ({}))) as { detail?: string };
          throw new Error(body.detail ?? `HTTP ${response.status}`);
        }
        return (await response.json()) as LabResponse;
      })
      .then(setData)
      .catch((reason: unknown) => {
        if ((reason as Error).name !== "AbortError")
          setError((reason as Error).message);
      })
      .finally(() => setLoading(false));
    return () => controller.abort();
  }, [place, day, variable]);

  const fine = useMemo(() => (data ? unpack(data.fine) : null), [data]);
  const diff = useMemo(() => (data?.diff ? unpack(data.diff) : null), [data]);
  const range = useMemo(() => {
    if (!fine || !data) return null;
    const values = [...finite(fine.values)];
    if (data.coarse)
      for (const row of data.coarse.values)
        for (const v of row) if (v !== null) values.push(v);
    const lo = Math.floor(Math.min(...values) * 2) / 2;
    const hi = Math.ceil(Math.max(...values) * 2) / 2;
    return { lo, hi: hi === lo ? lo + 1 : hi };
  }, [fine, data]);
  const diffRange = useMemo(() => {
    if (!diff) return 1;
    const magnitudes = [...finite(diff.values)].map(Math.abs).sort((a, b) => a - b);
    if (!magnitudes.length) return 1;
    const p99 = magnitudes[Math.floor(magnitudes.length * 0.99)];
    return Math.max(0.5, Math.ceil(p99 * 2) / 2);
  }, [diff]);

  const names = data?.places ?? {
    bhopal: "Bhopal",
    "elgeyo-marakwet": "Elgeyo-Marakwet",
  };
  const title = data
    ? `${data.name}, ${longDate(data.date)}`
    : `${names[place] ?? place}, ${longDate(day)}`;

  return (
    <main className={styles.page} aria-busy={loading}>
      <header className={styles.header}>
        <div>
          <p className={styles.eyebrow}>Climate lab · local</p>
          <h1 className={styles.title}>
            {view === "resolutions"
              ? "Same day, two resolutions"
              : "Where downscaling differs"}{" "}
            · {title}
          </h1>
          <p className={styles.lead}>
            {VARIABLES.find((v) => v.value === variable)?.label} temperature. Left, what
            the daily job stores: ERA5-Land cells of about 10 km. Right, what the Expert
            Analytics service computes on request at 100 m. Both maps share one frame
            and one colour scale; the outlines are the place&apos;s sub-regions.
          </p>
        </div>
        <div className={styles.controls}>
          <label className={styles.control}>
            <span>Place</span>
            <select value={place} onChange={(event) => setPlace(event.target.value)}>
              {Object.entries(names).map(([slug, label]) => (
                <option key={slug} value={slug}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          <label className={styles.control}>
            <span>Day</span>
            <input
              type="date"
              value={day}
              min={data?.window?.[0]}
              max={data?.window?.[1]}
              onChange={(event) => setDay(event.target.value)}
            />
          </label>
          <label className={styles.control}>
            <span>Variable</span>
            <select
              value={variable}
              onChange={(event) => setVariable(event.target.value)}
            >
              {VARIABLES.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          </label>
          <div className={styles.segmented} role="group" aria-label="View">
            <button
              type="button"
              aria-pressed={view === "resolutions"}
              onClick={() => setView("resolutions")}
            >
              Two resolutions
            </button>
            <button
              type="button"
              aria-pressed={view === "difference"}
              onClick={() => setView("difference")}
            >
              Difference
            </button>
          </div>
        </div>
      </header>

      {error && (
        <p role="alert" className={styles.alert}>
          {error}
        </p>
      )}
      {!data && !error && (
        <p role="status" className={styles.status}>
          Loading the grids…
        </p>
      )}

      {data && fine && range && view === "resolutions" && (
        <>
          <section className={styles.maps}>
            <MapPanel
              kicker="Not downscaled · stored by the daily job"
              heading="ERA5-Land · about 10 km"
              detail={
                data.coarse
                  ? `${data.coarse.ny * data.coarse.nx} cells cover the frame; ${data.stats.coarse_cells_inside} have their centre inside. Each number is one cell's ${VARIABLES.find((v) => v.value === variable)?.label.toLowerCase()} in °C.`
                  : (data.coarse_unavailable ?? "")
              }
              shape={
                data.coarse
                  ? `(time, lat, lon) = (1, ${data.coarse.ny}, ${data.coarse.nx})`
                  : ""
              }
            >
              <MapCanvas
                frame={data.frame}
                outline={data.outline}
                coarse={data.coarse}
                range={range}
                labels
              />
            </MapPanel>
            <MapPanel
              kicker="Downscaled · computed on request"
              heading="Expert Analytics · 100 m"
              detail={`${data.stats.fine_pixels?.toLocaleString()} pixels inside the place, from a ${data.fine.nx * data.fine.stride} × ${data.fine.ny * data.fine.stride} grid. ${data.status[0].toUpperCase()}${data.status.slice(1)}.`}
              shape={`(time, y, x) = (1, ${data.fine.ny * data.fine.stride}, ${data.fine.nx * data.fine.stride})`}
            >
              <MapCanvas
                frame={data.frame}
                outline={data.outline}
                raster={fine}
                range={range}
              />
            </MapPanel>
          </section>
          <Legend
            label={`${VARIABLES.find((v) => v.value === variable)?.label} temperature, °C`}
            lo={range.lo}
            hi={range.hi}
            ramp={tempRamp}
          />
          <section className={styles.tiles}>
            <Tile
              kicker="Place mean, 10 km"
              big={fmt(data.stats.coarse_mean, " °C")}
              note={
                data.coarse
                  ? `The ${data.stats.coarse_cells_inside} cells whose centre is inside. Range ${fmt(data.stats.coarse_min)}–${fmt(data.stats.coarse_max)}.`
                  : "Not available for this day."
              }
            />
            <Tile
              kicker="Place mean, 100 m"
              big={fmt(data.stats.fine_mean, " °C")}
              note={`Every pixel inside. Range ${fmt(data.stats.fine_min)}–${fmt(data.stats.fine_max)}.`}
            />
            <Tile
              kicker="What downscaling adds"
              big={
                data.stats.diff_mean === undefined || data.stats.diff_mean === null
                  ? "—"
                  : `${data.stats.diff_mean > 0 ? "+" : ""}${fmt(data.stats.diff_mean, " °C")}`
              }
              note="The level: 100 m minus the 10 km cell, averaged. The pattern inside each cell is in the Difference view."
            />
            <Tile
              kicker="More than 0.5 °C off"
              big={pct(data.stats.diff_share_over_half)}
              note={`Of the pixels differ from their cell by over half a degree; ${pct(data.stats.diff_share_over_one)} by over a degree.`}
            />
          </section>
        </>
      )}

      {data && fine && view === "difference" && (
        <>
          <section className={styles.maps}>
            <MapPanel
              kicker="Difference map"
              heading="100 m − 10 km, °C"
              detail="Each pixel: how far the 100 m value sits from the ERA5-Land cell it falls in. The faint grid is the 10 km cells; the dashed line A–B is the profile on the right."
              shape=""
            >
              {diff ? (
                <MapCanvas
                  frame={data.frame}
                  outline={data.outline}
                  raster={diff}
                  range={{ lo: -diffRange, hi: diffRange }}
                  ramp={diffRamp}
                  gridOf={data.coarse}
                  profileLon={data.profile.lon}
                />
              ) : (
                <p className={styles.status}>{data.coarse_unavailable}</p>
              )}
            </MapPanel>
            <div className={styles.panel}>
              <p className={styles.kicker}>
                Profile A → B, along {data.profile.lon.toFixed(2)}° E
              </p>
              <h2 className={styles.panelTitle}>
                The 10 km cells step; the 100 m line moves inside them
              </h2>
              <Profile samples={data.profile.samples} />
            </div>
          </section>
          <Legend
            label="100 m − 10 km, °C"
            lo={-diffRange}
            hi={diffRange}
            ramp={diffRamp}
          />
          <section className={styles.tiles}>
            <Tile
              kicker="Average shift"
              big={
                data.stats.diff_mean === undefined || data.stats.diff_mean === null
                  ? "—"
                  : `${data.stats.diff_mean > 0 ? "+" : ""}${fmt(data.stats.diff_mean, " °C")}`
              }
              note="100 m against its own cell, over every pixel inside the place."
            />
            <Tile
              kicker="Spread inside cells"
              big={`${fmt(data.stats.diff_p5)} to ${fmt(data.stats.diff_p95)}`}
              note={`Middle 90% of pixels. Full range ${fmt(data.stats.diff_min)} to ${fmt(data.stats.diff_max)} °C.`}
            />
            <Tile
              kicker="More than 1 °C off"
              big={pct(data.stats.diff_share_over_one)}
              note="Of the pixels differ from their cell by over a degree."
            />
          </section>
        </>
      )}
    </main>
  );
}

function MapPanel({
  kicker,
  heading,
  detail,
  shape,
  children,
}: {
  kicker: string;
  heading: string;
  detail: string;
  shape: string;
  children: React.ReactNode;
}) {
  return (
    <div className={styles.panel}>
      <p className={styles.kicker}>{kicker}</p>
      <h2 className={styles.panelTitle}>{heading}</h2>
      <p className={styles.detail}>{detail}</p>
      {shape && <code className={styles.shape}>{shape}</code>}
      {children}
    </div>
  );
}

function Tile({ kicker, big, note }: { kicker: string; big: string; note: string }) {
  return (
    <div className={styles.tile}>
      <p className={styles.kicker}>{kicker}</p>
      <p className={styles.big}>{big}</p>
      <p className={styles.detail}>{note}</p>
    </div>
  );
}

function Legend({
  label,
  lo,
  hi,
  ramp,
}: {
  label: string;
  lo: number;
  hi: number;
  ramp: (t: number) => string;
}) {
  const stops = Array.from({ length: 11 }, (_, i) => ramp(i / 10)).join(", ");
  return (
    <div className={styles.legend}>
      <span>{label}</span>
      <div
        className={styles.legendBar}
        style={{ background: `linear-gradient(90deg, ${stops})` }}
      />
      <div className={styles.legendTicks}>
        <span>{lo}</span>
        <span>{((lo + hi) / 2).toFixed(1)}</span>
        <span>{hi}</span>
      </div>
    </div>
  );
}

/* Drawing. One linear lon/lat frame for both maps so they line up. */

type Frame = { north: number; south: number; west: number; east: number };
type Unpacked = { ny: number; nx: number; values: Float32Array } & Frame;

function MapCanvas({
  frame,
  outline,
  raster,
  coarse,
  range,
  ramp = tempRamp,
  labels = false,
  gridOf = null,
  profileLon,
}: {
  frame: Frame;
  outline: LabResponse["outline"];
  raster?: Unpacked;
  coarse?: Coarse | null;
  range: { lo: number; hi: number };
  ramp?: (t: number) => string;
  labels?: boolean;
  gridOf?: Coarse | null;
  profileLon?: number;
}) {
  const ref = useRef<HTMLCanvasElement>(null);
  const aspect =
    ((frame.east - frame.west) *
      Math.cos((((frame.north + frame.south) / 2) * Math.PI) / 180)) /
    (frame.north - frame.south);
  const width = Math.round(Math.min(MAP_WIDTH, MAP_HEIGHT * aspect));
  const height = Math.round(width / aspect);
  const x = (lon: number) => ((lon - frame.west) / (frame.east - frame.west)) * width;
  const y = (lat: number) =>
    ((frame.north - lat) / (frame.north - frame.south)) * height;

  useEffect(() => {
    const canvas = ref.current;
    if (!canvas) return;
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    canvas.width = width * dpr;
    canvas.height = height * dpr;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.scale(dpr, dpr);
    ctx.clearRect(0, 0, width, height);
    const colour = (v: number) => ramp((v - range.lo) / (range.hi - range.lo));

    if (coarse) {
      const cw = (coarse.cell / (frame.east - frame.west)) * width;
      const ch = (coarse.cell / (frame.north - frame.south)) * height;
      for (let i = 0; i < coarse.ny; i += 1) {
        for (let j = 0; j < coarse.nx; j += 1) {
          const v = coarse.values[i][j];
          if (v === null) continue;
          const left = x(coarse.west + j * coarse.cell);
          const top = y(coarse.north - i * coarse.cell);
          const inside = coarse.inside?.[i][j] ?? true;
          ctx.globalAlpha = inside ? 1 : 0.35;
          ctx.fillStyle = colour(v);
          ctx.fillRect(left, top, cw + 0.5, ch + 0.5);
          ctx.globalAlpha = 1;
          if (labels && cw > 34) {
            ctx.fillStyle = inside ? "#2b2d31" : "#8a8d93";
            ctx.font = "600 11px 'Fira Sans', sans-serif";
            ctx.textAlign = "center";
            ctx.fillText(v.toFixed(1), left + cw / 2, top + ch / 2 + 4);
          }
        }
      }
    }

    if (raster) {
      const image = ctx.createImageData(raster.nx, raster.ny);
      for (let k = 0; k < raster.values.length; k += 1) {
        const v = raster.values[k];
        if (Number.isNaN(v)) continue;
        const [r, g, b] = rgb(colour(v));
        image.data[k * 4] = r;
        image.data[k * 4 + 1] = g;
        image.data[k * 4 + 2] = b;
        image.data[k * 4 + 3] = 255;
      }
      const buffer = document.createElement("canvas");
      buffer.width = raster.nx;
      buffer.height = raster.ny;
      buffer.getContext("2d")?.putImageData(image, 0, 0);
      ctx.imageSmoothingEnabled = false;
      ctx.drawImage(
        buffer,
        x(raster.west),
        y(raster.north),
        x(raster.east) - x(raster.west),
        y(raster.south) - y(raster.north),
      );
    }

    if (gridOf) {
      ctx.strokeStyle = "rgba(43,45,49,0.25)";
      ctx.lineWidth = 1;
      for (let j = 0; j <= gridOf.nx; j += 1) {
        const px = x(gridOf.west + j * gridOf.cell);
        ctx.beginPath();
        ctx.moveTo(px, 0);
        ctx.lineTo(px, height);
        ctx.stroke();
      }
      for (let i = 0; i <= gridOf.ny; i += 1) {
        const py = y(gridOf.north - i * gridOf.cell);
        ctx.beginPath();
        ctx.moveTo(0, py);
        ctx.lineTo(width, py);
        ctx.stroke();
      }
    }

    ctx.strokeStyle = "#2b2d31";
    ctx.lineWidth = 1.5;
    ctx.lineJoin = "round";
    for (const feature of outline.features) {
      const polygons =
        feature.geometry.type === "Polygon"
          ? [feature.geometry.coordinates]
          : feature.geometry.coordinates;
      for (const polygon of polygons) {
        for (const ring of polygon) {
          ctx.beginPath();
          ring.forEach(([lon, lat], index) => {
            if (index === 0) ctx.moveTo(x(lon), y(lat));
            else ctx.lineTo(x(lon), y(lat));
          });
          ctx.closePath();
          ctx.stroke();
        }
      }
    }

    if (profileLon !== undefined) {
      const px = x(profileLon);
      ctx.setLineDash([8, 6]);
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.moveTo(px, 0);
      ctx.lineTo(px, height);
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.font = "600 14px 'Fira Sans', sans-serif";
      ctx.fillStyle = "#2b2d31";
      ctx.fillText("A", px + 6, 18);
      ctx.fillText("B", px + 6, height - 8);
    }
  }, [
    frame,
    outline,
    raster,
    coarse,
    range,
    ramp,
    labels,
    gridOf,
    profileLon,
    width,
    height,
  ]);

  return (
    <canvas
      ref={ref}
      className={styles.canvas}
      style={{ width, height }}
      role="img"
      aria-label="Map"
    />
  );
}

function Profile({ samples }: { samples: LabResponse["profile"]["samples"] }) {
  const W = 760;
  const H = 360;
  const pad = { top: 16, right: 16, bottom: 36, left: 48 };
  const values = samples
    .flatMap((s) => [s.fine, s.coarse])
    .filter((v): v is number => v !== null);
  if (!values.length) return <p className={styles.status}>No profile.</p>;
  const lo = Math.floor(Math.min(...values));
  const hi = Math.ceil(Math.max(...values));
  const lats = samples.map((s) => s.lat);
  const north = Math.max(...lats);
  const south = Math.min(...lats);
  const km = (north - south) * 111;
  const px = (lat: number) =>
    pad.left + ((north - lat) / (north - south)) * (W - pad.left - pad.right);
  const py = (v: number) =>
    pad.top + ((hi - v) / (hi - lo)) * (H - pad.top - pad.bottom);
  const line = (key: "fine" | "coarse") =>
    samples
      .filter((s) => s[key] !== null)
      .map(
        (s, i) =>
          `${i ? "L" : "M"}${px(s.lat).toFixed(1)},${py(s[key] as number).toFixed(1)}`,
      )
      .join(" ");
  const ticks = Array.from({ length: 5 }, (_, i) => lo + ((hi - lo) * i) / 4);
  return (
    <figure className={styles.profile}>
      <div className={styles.keys}>
        <span className={styles.key}>
          <i className={styles.keyCoarse} /> 10 km cell (stored)
        </span>
        <span className={styles.key}>
          <i className={styles.keyFine} /> 100 m pixel (computed)
        </span>
      </div>
      <svg
        viewBox={`0 0 ${W} ${H}`}
        role="img"
        aria-label="Profile from north to south"
      >
        {ticks.map((t) => (
          <g key={t}>
            <line
              x1={pad.left}
              x2={W - pad.right}
              y1={py(t)}
              y2={py(t)}
              className={styles.grid}
            />
            <text
              x={pad.left - 8}
              y={py(t) + 4}
              textAnchor="end"
              className={styles.axis}
            >
              {t.toFixed(1)}
            </text>
          </g>
        ))}
        {[0, 0.25, 0.5, 0.75, 1].map((f) => (
          <text
            key={f}
            x={pad.left + f * (W - pad.left - pad.right)}
            y={H - 14}
            textAnchor="middle"
            className={styles.axis}
          >
            {Math.round(km * f)}
          </text>
        ))}
        <text x={W / 2} y={H - 2} textAnchor="middle" className={styles.axis}>
          km from A (north) to B (south)
        </text>
        <path d={line("coarse")} className={styles.lineCoarse} />
        <path d={line("fine")} className={styles.lineFine} />
      </svg>
    </figure>
  );
}

/* Helpers */

function unpack(packed: Packed): Unpacked {
  const bytes = Uint8Array.from(atob(packed.values), (c) => c.charCodeAt(0));
  const ints = new Int16Array(bytes.buffer, bytes.byteOffset, bytes.byteLength / 2);
  const values = new Float32Array(ints.length);
  for (let i = 0; i < ints.length; i += 1) {
    values[i] = ints[i] === packed.nodata ? Number.NaN : ints[i] * packed.scale;
  }
  return {
    ny: packed.ny,
    nx: packed.nx,
    values,
    north: packed.north,
    south: packed.south,
    west: packed.west,
    east: packed.east,
  };
}

function* finite(values: Float32Array) {
  for (const v of values) if (!Number.isNaN(v)) yield v;
}

const TEMP = ["#fff4ea", "#f8d3b5", "#ea7332", "#b23b22", "#55111f"];
const DIFF = [
  "#184f95",
  "#3987e5",
  "#9ec5f4",
  "#f0efec",
  "#f3b0aa",
  "#e34948",
  "#9e2526",
];

function tempRamp(t: number) {
  return sample(TEMP, t);
}
function diffRamp(t: number) {
  return sample(DIFF, t);
}
function sample(stops: string[], t: number) {
  const clamped = Math.min(1, Math.max(0, t));
  const pos = clamped * (stops.length - 1);
  const i = Math.min(stops.length - 2, Math.floor(pos));
  const f = pos - i;
  const a = rgb(stops[i]);
  const b = rgb(stops[i + 1]);
  return `rgb(${Math.round(a[0] + (b[0] - a[0]) * f)},${Math.round(a[1] + (b[1] - a[1]) * f)},${Math.round(a[2] + (b[2] - a[2]) * f)})`;
}
function rgb(colour: string): [number, number, number] {
  if (colour.startsWith("#")) {
    return [
      parseInt(colour.slice(1, 3), 16),
      parseInt(colour.slice(3, 5), 16),
      parseInt(colour.slice(5, 7), 16),
    ];
  }
  const m = colour.match(/\d+/g) ?? ["0", "0", "0"];
  return [Number(m[0]), Number(m[1]), Number(m[2])];
}
function fmt(v: number | null | undefined, suffix = "") {
  return v === null || v === undefined ? "—" : `${v.toFixed(2)}${suffix}`;
}
function pct(v: number | null | undefined) {
  return v === null || v === undefined ? "—" : `${Math.round(v * 100)}%`;
}
function longDate(iso: string) {
  const [yy, mm, dd] = iso.split("-").map(Number);
  return new Date(Date.UTC(yy, mm - 1, dd)).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  });
}
