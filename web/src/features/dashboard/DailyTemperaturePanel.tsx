"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { Panel } from "@/components/Panel";
import {
  fetchDailyTemperature,
  type DailyTemperatureResponse,
} from "@/lib/dashboardClient";

import styles from "./DailyTemperaturePanel.module.css";

type Source = "era5" | "downscaled";

const WIDTH = 320;
const HEIGHT = 120;
const PAD = { top: 10, right: 8, bottom: 18, left: 30 };

type Point = { date: string; value: number };

/**
 * Daily temperature for the place over the last weeks, with a switch between
 * CHART's ERA5 series and the Expert Analytics downscaled series. The series
 * not chosen stays behind as a dashed line so the two can be compared.
 */
export function DailyTemperaturePanel({
  geographyId,
  accessToken,
}: {
  geographyId: string;
  accessToken: string | null | undefined;
}) {
  const [source, setSource] = useState<Source>("era5");
  const query = useQuery({
    queryKey: ["daily-temperature", geographyId],
    queryFn: ({ signal }) => fetchDailyTemperature(geographyId, accessToken, signal),
    enabled: Boolean(accessToken),
    staleTime: 60 * 60 * 1000,
  });
  const data = query.data;
  const downscaledOn = Boolean(data?.downscaled?.days.length);
  const shown: Source = source === "downscaled" && !downscaledOn ? "era5" : source;

  return (
    <Panel
      title="Daily temperature"
      data-testid="daily-temperature"
      data-source={shown}
      aria-busy={query.isPending}
    >
      <div className={styles.choices} role="group" aria-label="Temperature source">
        <button
          type="button"
          className={styles.choice}
          aria-pressed={shown === "era5"}
          onClick={() => setSource("era5")}
        >
          ERA5 (CHART)
        </button>
        <button
          type="button"
          className={styles.choice}
          aria-pressed={shown === "downscaled"}
          disabled={!downscaledOn}
          title={data?.downscaled_unavailable ?? undefined}
          onClick={() => setSource("downscaled")}
        >
          Downscaled (Expert Analytics)
        </button>
      </div>
      {query.isError ? (
        <p role="alert" className={styles.note}>
          {(query.error as Error).message}
        </p>
      ) : data ? (
        <TemperatureFigure data={data} source={shown} />
      ) : (
        <p className={styles.note} role="status">
          Loading daily temperature…
        </p>
      )}
    </Panel>
  );
}

function TemperatureFigure({
  data,
  source,
}: {
  data: DailyTemperatureResponse;
  source: Source;
}) {
  const era5: Point[] = data.era5.days.map((day) => ({
    date: day.date,
    value: day.tmax_c,
  }));
  const downscaled: Point[] = (data.downscaled?.days ?? []).map((day) => ({
    date: day.date,
    value: day.mean_c,
  }));
  const front = source === "era5" ? era5 : downscaled;
  const back = source === "era5" ? downscaled : era5;
  const label = source === "era5" ? data.era5.label : (data.downscaled?.label ?? "");
  const sourceName =
    source === "era5" ? data.era5.source : (data.downscaled?.source ?? "");
  const dates = eachDay(data.start, data.end);
  const values = [...era5, ...downscaled].map((point) => point.value);
  const low = values.length ? Math.floor(Math.min(...values) / 5) * 5 : 0;
  const high = values.length ? Math.ceil(Math.max(...values) / 5) * 5 : 5;
  const top = high === low ? low + 5 : high;
  const plotWidth = WIDTH - PAD.left - PAD.right;
  const plotHeight = HEIGHT - PAD.top - PAD.bottom;
  const x = (date: string) =>
    PAD.left + (dates.indexOf(date) / Math.max(1, dates.length - 1)) * plotWidth;
  const y = (value: number) =>
    PAD.top + plotHeight - ((value - low) / (top - low)) * plotHeight;
  const path = (points: Point[]) =>
    points
      .filter((point) => dates.includes(point.date))
      .map(
        (point, index) =>
          `${index ? "L" : "M"}${x(point.date).toFixed(1)},${y(point.value).toFixed(1)}`,
      )
      .join(" ");
  const last = front.at(-1);

  return (
    <figure className={styles.figure}>
      <svg
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        role="img"
        aria-label={`${label} for ${data.name}, ${data.start} to ${data.end}`}
      >
        {[low, (low + top) / 2, top].map((tick) => (
          <g key={tick}>
            <line
              x1={PAD.left}
              x2={WIDTH - PAD.right}
              y1={y(tick)}
              y2={y(tick)}
              className={styles.grid}
            />
            <text
              x={PAD.left - 4}
              y={y(tick) + 3}
              textAnchor="end"
              className={styles.axis}
            >
              {tick}°
            </text>
          </g>
        ))}
        {[dates[0], dates[Math.floor(dates.length / 2)], dates.at(-1)].map(
          (date) =>
            date && (
              <text
                key={date}
                x={x(date)}
                y={HEIGHT - 4}
                textAnchor="middle"
                className={styles.axis}
              >
                {shortDate(date)}
              </text>
            ),
        )}
        {back.length > 0 && <path d={path(back)} className={styles.back} />}
        {front.length > 0 && <path d={path(front)} className={styles.front} />}
        {last && (
          <circle cx={x(last.date)} cy={y(last.value)} r={3} className={styles.dot} />
        )}
      </svg>
      <figcaption className={styles.caption}>
        <strong>{label}</strong>
        {last
          ? ` · ${last.value.toFixed(1)} °C on ${shortDate(last.date)}`
          : " · no days in this window"}
        <span className={styles.source}>
          {sourceName}
          {source === "downscaled" && data.downscaled
            ? `, ${data.downscaled.status}, mean of ${data.downscaled.sub_regions} sub-regions`
            : ""}
        </span>
        {source === "era5" && data.downscaled_unavailable && (
          <span className={styles.source}>
            Downscaled: {data.downscaled_unavailable}
          </span>
        )}
      </figcaption>
    </figure>
  );
}

function eachDay(start: string, end: string): string[] {
  const days: string[] = [];
  const cursor = new Date(`${start}T00:00:00Z`);
  const stop = new Date(`${end}T00:00:00Z`);
  while (cursor <= stop) {
    days.push(cursor.toISOString().slice(0, 10));
    cursor.setUTCDate(cursor.getUTCDate() + 1);
  }
  return days;
}

function shortDate(date: string): string {
  const [, month, day] = date.split("-");
  const names = [
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
  ];
  return `${Number(day)} ${names[Number(month) - 1]}`;
}
