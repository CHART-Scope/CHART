import { type Page } from "@playwright/test";

import { meAs, ROLES, type Who } from "./access";
import { catalogEntry, installFakeApi, json, type FakeApi } from "./fakeApi";
import { fixtures as kenyaFixtures } from "./kenya";

/**
 * The vulnerability assessment API as the contract describes it, held in
 * memory: a catalogue, indicator values per area, CSV upload with row-level
 * validation, coverage, and a run that scores a frame's child areas the way
 * the engine does (CEEW's method: min-max per indicator, constant scores 1,
 * components as summed scores min-max scaled again, V = (S + 0.001) ÷
 * (AC + 0.01), risk = (H + 0.001)(E + 0.001)V scaled 0–1, five quantile
 * classes, drivers).
 *
 * Two frames: Madhya Pradesh state with its ten divisions (square test
 * shapes), and Kenya with its 47 counties (real shapes from the outlook
 * fixture). Every number here is test data; nothing reaches the app's source.
 */

type Indicator = {
  code: string;
  component: "hazard" | "exposure" | "sensitivity" | "adaptive_capacity";
  category: string;
  name: string;
  unit: string;
  direction_to_risk: 1 | -1;
  route: "upload" | "manual" | "pull";
  status: "included" | "context" | "dropped";
  rationale: string;
};

/** Categories interleave in catalogue order, as in the real catalogue
 * (heat, flood, heat, heat): the table must still show one group each. */
const CATEGORIES: Record<string, string> = {
  "haz.extreme_hot_days_change": "extreme_heat",
  "haz.flood_events": "flood",
  "haz.very_hot_days_change": "extreme_heat",
  "haz.heat_index_days": "extreme_heat",
};

/** Listed, but no area holds a value yet. */
const NO_DATA = new Set(["haz.heat_index_days"]);

const indicator = (
  code: string,
  component: Indicator["component"],
  name: string,
  unit: string,
  direction: 1 | -1,
  route: Indicator["route"] = "upload",
  status: Indicator["status"] = "included",
): Indicator => ({
  code,
  component,
  category: CATEGORIES[code] ?? component,
  name,
  unit,
  direction_to_risk: direction,
  route,
  status,
  rationale: `${name} (test catalogue)`,
});

export const catalogue: Indicator[] = [
  indicator(
    "haz.extreme_hot_days_change",
    "hazard",
    "Change in extreme hot days, 2015–2024 vs 1982–2011",
    "days/yr",
    1,
  ),
  indicator(
    "haz.flood_events",
    "hazard",
    "Recorded flood events, 1970–2024",
    "number of events",
    1,
  ),
  indicator(
    "haz.very_hot_days_change",
    "hazard",
    "Change in very hot days, 2015–2024 vs 1982–2011",
    "days/yr",
    1,
  ),
  indicator(
    "haz.heat_index_days",
    "hazard",
    "Mean daily maximum heat index on heat-stress days",
    "°C",
    1,
  ),
  // Retired from the catalogue: kept for old values, never uploaded or scored.
  indicator(
    "haz.heatwave_days_12m",
    "hazard",
    "Heatwave days, last 12 months",
    "days",
    1,
    "upload",
    "dropped",
  ),
  indicator(
    "exp.population_density",
    "exposure",
    "Population density",
    "persons/km²",
    1,
  ),
  indicator(
    "exp.primary_health_facilities",
    "exposure",
    "Primary healthcare facilities",
    "count",
    1,
  ),
  indicator(
    "sens.young_and_old_share",
    "sensitivity",
    "Population aged ≤5 or ≥65 years",
    "% of population",
    1,
  ),
  indicator(
    "sens.slum_population_share",
    "sensitivity",
    "Slum population",
    "% of urban population",
    1,
  ),
  indicator(
    "sens.disability_share",
    "sensitivity",
    "Population with disability",
    "% of population",
    1,
  ),
  indicator(
    "ac.women_10yr_schooling",
    "adaptive_capacity",
    "Women with 10+ years of schooling",
    "%",
    -1,
  ),
  indicator(
    "ac.health_insurance",
    "adaptive_capacity",
    "Households with health insurance",
    "% of households",
    -1,
  ),
  indicator(
    "ac.oop_delivery_public",
    "adaptive_capacity",
    "Out-of-pocket cost of a delivery in a public facility",
    "INR",
    1,
  ),
  indicator(
    "ac.heat_action_plan",
    "adaptive_capacity",
    "Heat action plan in place",
    "1 = yes, 0 = no",
    -1,
    "manual",
  ),
];

const MP_DIVISIONS = [
  "bhopal",
  "chambal",
  "gwalior",
  "indore",
  "jabalpur",
  "narmadapuram",
  "rewa",
  "sagar",
  "shahdol",
  "ujjain",
];

const title = (code: string) => `${code[0].toUpperCase()}${code.slice(1)}`;

type Area = {
  geography_id: string;
  admin_unit_id: number;
  code: string;
  name: string;
  level: string;
  geometry: { type: string; coordinates: unknown };
};

type Frame = {
  id: string;
  name: string;
  path: string;
  levelLabel: string;
  areaLevel: string;
  bounds: number[];
  areas: Area[];
};

const madhyaPradesh: Frame = {
  id: "geo-in-madhya-pradesh",
  name: "Madhya Pradesh",
  path: "/india/madhya-pradesh",
  levelLabel: "State",
  areaLevel: "Division",
  bounds: [74, 21, 84, 26],
  areas: MP_DIVISIONS.map((code, index) => {
    const west = 74 + (index % 5) * 2;
    const south = 21 + Math.floor(index / 5) * 2.5;
    return {
      geography_id: `geo-in-madhya-pradesh-division-${code}`,
      admin_unit_id: 100 + index,
      code,
      name: `${title(code)} Division`,
      level: "division",
      geometry: {
        type: "Polygon",
        coordinates: [
          [
            [west, south],
            [west + 1.9, south],
            [west + 1.9, south + 2.4],
            [west, south + 2.4],
            [west, south],
          ],
        ],
      },
    };
  }),
};

const kenya: Frame = {
  id: "geo-ke",
  name: "Kenya",
  path: "/kenya",
  levelLabel: "Country",
  areaLevel: "County",
  bounds: (kenyaFixtures.mapFrame as unknown as { bounds: number[] }).bounds,
  areas: (kenyaFixtures.mapFrame.areas as unknown as (Area & { name: string })[]).map(
    (area) => ({
      geography_id: area.geography_id,
      admin_unit_id: area.admin_unit_id,
      code: area.code,
      name: area.name,
      level: "county",
      geometry: area.geometry,
    }),
  ),
};

/** Mombasa's six constituencies, tiled over the county's own extent. */
const MOMBASA_CONSTITUENCIES = [
  "changamwe",
  "jomvu",
  "kisauni",
  "likoni",
  "mvita",
  "nyali",
];
const mombasaShape = kenya.areas.find((area) => area.geography_id === "geo-ke-mombasa");
const mombasaPoints = JSON.stringify(mombasaShape?.geometry.coordinates ?? [])
  .match(/-?\d+(\.\d+)?/g)
  ?.map(Number) ?? [39.6, -4.1, 39.8, -3.9];
const lons = mombasaPoints.filter((_, index) => index % 2 === 0);
const lats = mombasaPoints.filter((_, index) => index % 2 === 1);
const mombasaBounds = [
  Math.min(...lons),
  Math.min(...lats),
  Math.max(...lons),
  Math.max(...lats),
];
const mombasa: Frame = {
  id: "geo-ke-mombasa",
  name: "Mombasa",
  path: "/kenya/mombasa",
  levelLabel: "County",
  areaLevel: "Constituency",
  bounds: mombasaBounds,
  areas: MOMBASA_CONSTITUENCIES.map((code, index) => {
    const [west, south, east, north] = mombasaBounds;
    const width = (east - west) / 3;
    const height = (north - south) / 2;
    const x = west + (index % 3) * width;
    const y = south + Math.floor(index / 3) * height;
    return {
      geography_id: `geo-ke-constituency-${code}`,
      admin_unit_id: 900 + index,
      code,
      name: title(code),
      level: "constituency",
      geometry: {
        type: "Polygon",
        coordinates: [
          [
            [x, y],
            [x + width * 0.96, y],
            [x + width * 0.96, y + height * 0.96],
            [x, y + height * 0.96],
            [x, y],
          ],
        ],
      },
    };
  }),
};

export const frames = { madhyaPradesh, kenya, mombasa };

/** The places the app sees: India with MP and its divisions, Kenya and its counties. */
export const vraGeographies = [
  {
    id: "geo-in",
    name: "India",
    path: "/india",
    levelLabel: "Country",
    parentId: null,
    models: [],
  },
  {
    id: madhyaPradesh.id,
    name: madhyaPradesh.name,
    path: madhyaPradesh.path,
    levelLabel: "State",
    parentId: "geo-in",
    models: [{ outcome: "lbw", modelAreaName: "Madhya Pradesh", releaseId: "lbw-1" }],
  },
  ...madhyaPradesh.areas.map((area) => ({
    id: area.geography_id,
    name: area.name,
    path: `${madhyaPradesh.path}/${area.code}`,
    levelLabel: "Division",
    parentId: madhyaPradesh.id,
    models: [{ outcome: "lbw", modelAreaName: title(area.code), releaseId: "lbw-1" }],
  })),
  {
    id: kenya.id,
    name: "Kenya",
    path: "/kenya",
    levelLabel: "Country",
    parentId: null,
    models: [],
  },
  ...kenya.areas.map((area) => ({
    id: area.geography_id,
    name: area.name,
    path: `/kenya/${area.code}`,
    levelLabel: "County",
    parentId: kenya.id,
    models: [{ outcome: "lbw", modelAreaName: area.name, releaseId: "ke-lbw" }],
  })),
  ...mombasa.areas.map((area) => ({
    id: area.geography_id,
    name: area.name,
    path: `${mombasa.path}/${area.code}`,
    levelLabel: "Constituency",
    parentId: mombasa.id,
    models: [],
  })),
];

type Value = {
  indicator: string;
  area: string;
  value: number;
  vintage: string;
  source_name: string;
  source_url: string | null;
  method: "upload" | "manual";
  updated_at: string;
  flags?: Record<string, unknown>;
};

/** A deterministic spread of test values, different per area and indicator. */
function testValue(code: string, index: number, count: number): number {
  const seed = [...code].reduce((sum, char) => sum + char.charCodeAt(0), 0);
  const position = ((index * 7 + seed) % count) / Math.max(count - 1, 1);
  const ranges: Record<string, [number, number]> = {
    "haz.extreme_hot_days_change": [-2, 18],
    "haz.very_hot_days_change": [-4, 30],
    "haz.flood_events": [0, 12],
    "exp.population_density": [120, 860],
    "exp.primary_health_facilities": [140, 620],
    "sens.young_and_old_share": [14, 22],
    "sens.slum_population_share": [8, 34],
    "sens.disability_share": [1.6, 2.9],
    "ac.women_10yr_schooling": [18, 46],
    "ac.health_insurance": [22, 61],
    "ac.oop_delivery_public": [800, 2800],
  };
  const [low, high] = ranges[code] ?? [0, 1];
  return Math.round((low + position * (high - low)) * 10) / 10;
}

/** Census- and survey-style values for every uploadable indicator. */
export function seedValues(frame: Frame, options: { skip?: string[] } = {}): Value[] {
  const values: Value[] = [];
  for (const item of catalogue) {
    if (item.route !== "upload" || item.status !== "included" || NO_DATA.has(item.code))
      continue;
    frame.areas.forEach((area, index) => {
      // One area lacks exposure data, so it cannot be scored.
      if (options.skip?.includes(area.code) && item.component === "exposure") return;
      values.push({
        indicator: item.code,
        area: area.code,
        value: testValue(item.code, index, frame.areas.length),
        vintage: item.code.startsWith("haz.")
          ? item.code === "haz.flood_events"
            ? "1970-2024"
            : "2015-2024"
          : item.code.startsWith("ac.")
            ? "2023-24"
            : "2011",
        source_name: item.code.startsWith("haz.")
          ? "CEEW VRA workbook (IMDAA)"
          : item.code.startsWith("exp.")
            ? "Census of India 2011"
            : "NFHS district fact sheets",
        source_url: "https://example.org/test-source.csv",
        method: "upload",
        updated_at: "2026-10-20T09:00:00Z",
      });
    });
  }
  // A plan every area has: the same value everywhere, so it cannot spread.
  for (const area of frame.areas)
    values.push({
      indicator: "ac.heat_action_plan",
      area: area.code,
      value: 1,
      vintage: "2025",
      source_name: "State heat action plan register",
      source_url: null,
      method: "manual",
      updated_at: "2026-10-20T09:00:00Z",
      flags: { state_level: true },
    });
  return values;
}

const CLASSES = ["very_high", "high", "moderate", "low", "very_low"] as const;

/** Min-max across the areas given; a constant series scores 1. */
function minMax(values: Map<string, number>): Map<string, number> {
  const list = [...values.values()];
  const lo = Math.min(...list);
  const hi = Math.max(...list);
  return new Map(
    [...values].map(([key, value]) => [key, hi === lo ? 1 : (value - lo) / (hi - lo)]),
  );
}

type Scored = ReturnType<typeof score>;

function score(frame: Frame, values: Value[], runId: number) {
  const latest = new Map<string, Value>();
  for (const value of values) {
    const key = `${value.indicator}|${value.area}`;
    const held = latest.get(key);
    if (!held || held.vintage < value.vintage) latest.set(key, value);
  }
  const included = catalogue.filter((item) => item.status === "included");
  // Capacity indicators score towards capacity; the rest towards risk.
  const flipped = (item: Indicator) =>
    item.component === "adaptive_capacity"
      ? item.direction_to_risk === 1
      : item.direction_to_risk === -1;
  const scores = new Map<string, Map<string, number>>();
  for (const item of included) {
    const present = new Map<string, number>();
    for (const area of frame.areas) {
      const held = latest.get(`${item.code}|${area.code}`);
      if (held) present.set(area.code, held.value);
    }
    if (!present.size) continue;
    const spread = new Set(present.values()).size > 1;
    const scaled = minMax(present);
    scores.set(
      item.code,
      flipped(item) && spread
        ? new Map([...scaled].map(([key, value]) => [key, 1 - value]))
        : scaled,
    );
  }
  const components = [
    "hazard",
    "exposure",
    "sensitivity",
    "adaptive_capacity",
  ] as const;
  const sums = Object.fromEntries(
    components.map((component) => [component, new Map<string, number>()]),
  ) as Record<(typeof components)[number], Map<string, number>>;
  for (const component of components)
    for (const area of frame.areas) {
      const parts = included.flatMap((item) => {
        const value = scores.get(item.code)?.get(area.code);
        return item.component === component && value !== undefined ? [value] : [];
      });
      if (parts.length)
        sums[component].set(
          area.code,
          parts.reduce((a, b) => a + b, 0),
        );
    }
  const scaled = Object.fromEntries(
    components.map((component) => [component, minMax(sums[component])]),
  ) as Record<(typeof components)[number], Map<string, number>>;
  const ratio = new Map<string, number>();
  const index = new Map<string, number>();
  for (const area of frame.areas) {
    const [h, e, s, ac] = components.map((c) => scaled[c].get(area.code));
    if (s === undefined || ac === undefined) continue;
    const v = (s + 0.001) / (ac + 0.01);
    ratio.set(area.code, v);
    if (h !== undefined && e !== undefined)
      index.set(area.code, (h + 0.001) * (e + 0.001) * v);
  }
  const vulnerability = ratio.size ? minMax(ratio) : new Map<string, number>();
  const riskOf = index.size ? minMax(index) : new Map<string, number>();

  const areas = frame.areas.map((area) => {
    const componentScores = Object.fromEntries(
      components.map((c) => [c, scaled[c].get(area.code) ?? null]),
    ) as Record<(typeof components)[number], number | null>;
    const coverage = Object.fromEntries(
      components.map((c) => {
        const members = included.filter(
          (item) => item.component === c && scores.has(item.code),
        );
        const present = members.filter((item) => scores.get(item.code)?.has(area.code));
        return [c, members.length ? present.length / members.length : null];
      }),
    ) as Record<(typeof components)[number], number | null>;
    const risk = riskOf.get(area.code) ?? null;
    const rows = included.map((item) => {
      const held = latest.get(`${item.code}|${area.code}`);
      const normalised = scores.get(item.code)?.get(area.code) ?? null;
      const weight = normalised === null ? null : 1;
      return {
        code: item.code,
        name: item.name,
        component: item.component,
        unit: item.unit,
        direction_to_risk: item.direction_to_risk,
        raw: held?.value ?? null,
        vintage: held?.vintage ?? null,
        normalised,
        weight,
        contribution: normalised,
        method: held?.method ?? null,
        source_name: held?.source_name ?? null,
        source_url: held?.source_url ?? null,
        quality_flags: held?.flags ?? {},
        excluded_reason: scores.has(item.code) ? null : "no_data",
      };
    });
    const towardsRisk = (row: (typeof rows)[number]) =>
      row.component === "adaptive_capacity"
        ? 1 - (row.normalised ?? 1)
        : (row.normalised ?? 0);
    const drivers = rows
      .filter((row) => row.normalised !== null && towardsRisk(row) >= 0.8)
      .sort((a, b) => towardsRisk(b) - towardsRisk(a) || a.code.localeCompare(b.code))
      .slice(0, 3)
      .map((row) => ({
        code: row.code,
        name: row.name,
        component: row.component,
        normalised: row.normalised as number,
      }));
    return {
      summary: {
        geography_id: area.geography_id,
        admin_unit_id: area.admin_unit_id,
        code: area.code,
        name: area.name,
        risk,
        risk_class: null as string | null,
        rank: null as number | null,
        components: {
          ...componentScores,
          vulnerability: vulnerability.get(area.code) ?? null,
        },
        coverage,
        drivers,
        missing_reason: risk === null ? "insufficient_data" : null,
      },
      indicators: rows,
    };
  });

  const ranked = areas
    .filter((area) => area.summary.risk !== null)
    .sort(
      (a, b) =>
        (b.summary.risk ?? 0) - (a.summary.risk ?? 0) ||
        a.summary.code.localeCompare(b.summary.code),
    );
  ranked.forEach((area, position) => {
    area.summary.rank = position + 1;
    area.summary.risk_class =
      CLASSES[Math.floor((position * CLASSES.length) / ranked.length)];
  });
  // The lowest risk in each class above the bottom one, ascending.
  const breaks = [...CLASSES]
    .reverse()
    .slice(1)
    .flatMap((cls) => {
      const list = ranked
        .filter((a) => a.summary.risk_class === cls)
        .map((a) => a.summary.risk as number);
      return list.length ? [Math.min(...list)] : [];
    });
  areas.sort(
    (a, b) =>
      (a.summary.rank ?? Number.MAX_SAFE_INTEGER) -
      (b.summary.rank ?? Number.MAX_SAFE_INTEGER),
  );
  return {
    run: {
      id: runId,
      created_at: "2026-10-22T10:30:00Z",
      method_version: "ceew-v1",
      weights: "equal",
      area_count: frame.areas.length,
      indicator_count: scores.size,
      class_breaks: breaks,
    },
    areas,
  };
}

type Ingestion = {
  id: number;
  status: "completed" | "failed";
  file_name: string | null;
  rows_accepted: number;
  rows_rejected: number;
  rejections: { row: number; reason: string }[];
  created_at: string;
  requested_by: string | null;
};

export type VraApi = FakeApi & {
  /** CSV bodies posted to values, in order. */
  uploads: {
    frame: string;
    fileName: string | null;
    body: string;
    contentType: string;
  }[];
  runs: string[];
};

export type VraOptions = {
  /** Who is signed in: a Workspace admin of India and Kenya by default. */
  who?: Who;
  /** Frames that already hold values and a stored run. */
  assessed?: ("mp" | "ke" | "mombasa")[];
  /** Frames that hold uploaded values but have never been run. */
  seeded?: ("mp" | "ke" | "mombasa")[];
};

export async function installVra(
  page: Page,
  options: VraOptions = {},
): Promise<VraApi> {
  const api = (await installFakeApi(page)) as VraApi;
  api.uploads = [];
  api.runs = [];
  const who: Who = options.who ?? {
    role: "workspace_admin",
    places: ["/india", "/kenya"],
  };
  // Uploads, runs and coverage need vra write (the fake does not split by place).
  const scopes = who.platformAdmin ? ["/india", "/kenya"] : (who.places ?? ["/india"]);
  const isAdmin =
    who.platformAdmin ||
    (who.role ? ROLES[who.role].capabilities.vra !== "read" : false);
  const byId = new Map([
    [madhyaPradesh.id, madhyaPradesh],
    [kenya.id, kenya],
    [mombasa.id, mombasa],
  ]);
  const key = (frame: Frame) =>
    frame === madhyaPradesh ? "mp" : frame === mombasa ? "mombasa" : "ke";
  const values = new Map<string, Value[]>();
  const results = new Map<string, Scored>();
  const ingestions = new Map<string, Ingestion[]>();
  let runIds = 0;
  for (const frame of [madhyaPradesh, kenya, mombasa]) {
    const state = key(frame);
    const seeded = options.assessed?.includes(state) || options.seeded?.includes(state);
    values.set(
      frame.id,
      seeded ? seedValues(frame, { skip: ["shahdol", "lamu"] }) : [],
    );
    ingestions.set(frame.id, []);
    if (options.assessed?.includes(state)) {
      results.set(frame.id, score(frame, values.get(frame.id) ?? [], ++runIds));
    }
  }

  api.on(/^\/api\/chart\/auth\/me$/, (route) =>
    json(route, meAs({ username: isAdmin ? "admin" : "planner", ...who })),
  );
  api.on(/^\/api\/chart\/geographies$/, (route) => json(route, vraGeographies));
  api.on(/^\/api\/chart\/model-catalog$/, (route) =>
    json(route, { items: [catalogEntry("lbw", "Low birth weight", "lbw-1")] }),
  );
  api.on(/^\/api\/chart\/vra\/indicators$/, (route) =>
    json(route, { items: catalogue }),
  );
  // The Jobs badge and climate reads elsewhere in Settings; nothing pulled here.
  api.on(/^\/api\/chart\/climate\/(coverage|ingestion-jobs)$/, (route) =>
    json(route, []),
  );

  api.on(/^\/api\/chart\/vra\/[^/]+\//, async (route, url) => {
    const [, , , , frameId, action, areaId] = url.pathname.split("/");
    const frame = byId.get(decodeURIComponent(frameId));
    if (!frame) return json(route, { error: "GEOGRAPHY_NOT_FOUND" }, 404);
    const inScope = scopes.some(
      (scope) => frame.path === scope || frame.path.startsWith(`${scope}/`),
    );
    if (!inScope) return json(route, { error: "GEOGRAPHY_OUT_OF_SCOPE" }, 403);
    const method = route.request().method();
    const adminOnly = ["coverage", "template.csv", "values", "runs"].includes(action);
    if (adminOnly && !isAdmin) return json(route, { error: "FORBIDDEN" }, 403);

    const result = results.get(frame.id);
    const assessment = () => ({
      geography_id: frame.id,
      name: frame.name,
      area_level_label: frame.areaLevel,
      run: result?.run ?? null,
      areas: result
        ? result.areas.map((area) => area.summary)
        : frame.areas.map((area) => ({
            geography_id: area.geography_id,
            admin_unit_id: area.admin_unit_id,
            code: area.code,
            name: area.name,
            risk: null,
            risk_class: null,
            rank: null,
            components: {
              hazard: null,
              exposure: null,
              sensitivity: null,
              adaptive_capacity: null,
              vulnerability: null,
            },
            coverage: {
              hazard: null,
              exposure: null,
              sensitivity: null,
              adaptive_capacity: null,
            },
            drivers: [],
            missing_reason: "not_assessed",
          })),
    });

    if (action === "assessment" && method === "GET") return json(route, assessment());
    if (action === "matrix" && method === "GET") {
      const rows = new Map(
        result?.areas.map((area) => [area.summary.geography_id, area.indicators]),
      );
      const columnReason = (code: string) =>
        result?.areas.some((area) =>
          area.indicators.some((item) => item.code === code && item.raw !== null),
        )
          ? (result.areas[0]?.indicators.find((item) => item.code === code)
              ?.excluded_reason ?? null)
          : result
            ? "no_data"
            : null;
      return json(route, {
        ...assessment(),
        indicators: catalogue
          .filter((item) => item.status === "included")
          .map((item) => ({
            code: item.code,
            name: item.name,
            component: item.component,
            category: item.category,
            unit: item.unit,
            direction_to_risk: item.direction_to_risk,
            excluded_reason: columnReason(item.code),
          })),
        areas: assessment().areas.map((area) => ({
          ...area,
          values: Object.fromEntries(
            (rows.get(area.geography_id) ?? [])
              .filter((item) => item.raw !== null || item.normalised !== null)
              .map((item) => [
                item.code,
                { raw: item.raw, normalised: item.normalised, vintage: item.vintage },
              ]),
          ),
        })),
      });
    }
    if (action === "map" && method === "GET") {
      const summaries = new Map(
        result?.areas.map((area) => [area.summary.geography_id, area.summary]),
      );
      return json(route, {
        geography_id: frame.id,
        outcome: "vra",
        month: null,
        metric: "vra_risk",
        unit: "score",
        bounds: frame.bounds,
        simplify_tolerance_degrees: 0.01,
        areas: frame.areas.map((area) => {
          const summary = summaries.get(area.geography_id);
          return {
            ...area,
            value_percent: summary?.risk == null ? null : summary.risk * 100,
            missing_reason: !summary
              ? "not_assessed"
              : summary.risk === null
                ? "insufficient_data"
                : null,
            odds_ratio: null,
            on_training_support: null,
          };
        }),
      });
    }
    if (action === "areas" && method === "GET") {
      const area = result?.areas.find(
        (item) => item.summary.geography_id === decodeURIComponent(areaId ?? ""),
      );
      if (!area) return json(route, { error: "VRA_AREA_NOT_FOUND" }, 404);
      return json(route, { area: area.summary, indicators: area.indicators });
    }
    if (action === "coverage" && method === "GET") {
      const held = values.get(frame.id) ?? [];
      return json(route, {
        area_count: frame.areas.length,
        indicators: catalogue.map((item) => {
          const rows = held.filter((value) => value.indicator === item.code);
          return {
            code: item.code,
            name: item.name,
            component: item.component,
            route: item.route,
            status: item.status,
            present: new Set(rows.map((row) => row.area)).size,
            vintages: [...new Set(rows.map((row) => row.vintage))].sort(),
            updated_at: rows.length
              ? rows
                  .map((row) => row.updated_at)
                  .sort()
                  .at(-1)
              : null,
          };
        }),
        ingestions: [...(ingestions.get(frame.id) ?? [])].reverse(),
      });
    }
    if (action === "template.csv" && method === "GET") {
      const lines = [
        "area_code,area_name,indicator_code,value,vintage,source_name,source_url,notes",
      ];
      for (const area of frame.areas)
        for (const item of catalogue)
          if (
            (item.route === "upload" || item.route === "manual") &&
            item.status !== "dropped"
          )
            lines.push(`${area.code},${area.name},${item.code},,,,,`);
      return route.fulfill({
        status: 200,
        contentType: "text/csv",
        body: `${lines.join("\n")}\n`,
      });
    }
    if (action === "values" && method === "POST") {
      const body = route.request().postData() ?? "";
      api.uploads.push({
        frame: frame.id,
        fileName: url.searchParams.get("file_name"),
        body,
        contentType: route.request().headers()["content-type"] ?? "",
      });
      return json(route, ingest(frame, body, url.searchParams.get("file_name")));
    }
    if (action === "runs" && method === "POST") {
      api.runs.push(frame.id);
      results.set(frame.id, score(frame, values.get(frame.id) ?? [], ++runIds));
      const assessed = results.get(frame.id);
      return json(route, {
        geography_id: frame.id,
        name: frame.name,
        area_level_label: frame.areaLevel,
        run: assessed?.run ?? null,
        areas: assessed?.areas.map((area) => area.summary) ?? [],
      });
    }
    return json(route, { error: "E2E_UNHANDLED" }, 404);
  });

  /** Validate a filled template the way the contract says the API does. */
  function ingest(frame: Frame, csv: string, fileName: string | null) {
    const [header, ...lines] = csv.trim().split(/\r?\n/);
    const columns = header.split(",");
    const codes = new Set(frame.areas.map((area) => area.code));
    const accepted: Value[] = [];
    const rejections: { row: number; reason: string }[] = [];
    lines.forEach((line, index) => {
      const row = index + 2;
      const cells = Object.fromEntries(
        line.split(",").map((cell, column) => [columns[column], cell.trim()]),
      );
      const item = catalogue.find((entry) => entry.code === cells.indicator_code);
      if (!codes.has(cells.area_code))
        return rejections.push({
          row,
          reason: `area_code "${cells.area_code}" is not a ${frame.areaLevel.toLowerCase()} of ${frame.name}`,
        });
      if (!item)
        return rejections.push({
          row,
          reason: `indicator_code "${cells.indicator_code}" is not in the catalogue`,
        });
      if (item.status === "dropped")
        return rejections.push({
          row,
          reason: `indicator_code "${item.code}" cannot be uploaded (dropped)`,
        });
      if (cells.value === "" || cells.value === undefined) return;
      if (!Number.isFinite(Number(cells.value)))
        return rejections.push({
          row,
          reason: `value "${cells.value}" is not a number`,
        });
      if (!cells.vintage)
        return rejections.push({ row, reason: "vintage is required" });
      accepted.push({
        indicator: item.code,
        area: cells.area_code,
        value: Number(cells.value),
        vintage: cells.vintage,
        source_name: cells.source_name || "Uploaded file",
        source_url: cells.source_url || null,
        method: item.route === "manual" ? "manual" : "upload",
        updated_at: "2026-10-22T10:00:00Z",
      });
    });
    const failed = accepted.length === 0;
    if (!failed) {
      const held = (values.get(frame.id) ?? []).filter(
        (value) =>
          !accepted.some(
            (next) =>
              next.indicator === value.indicator &&
              next.area === value.area &&
              next.vintage === value.vintage,
          ),
      );
      values.set(frame.id, [...held, ...accepted]);
    }
    const list = ingestions.get(frame.id) ?? [];
    const ingestion: Ingestion = {
      id: list.length + 1,
      status: failed ? "failed" : "completed",
      file_name: fileName,
      rows_accepted: failed ? 0 : accepted.length,
      rows_rejected: rejections.length,
      rejections,
      created_at: "2026-10-22T10:00:00Z",
      requested_by: "admin",
    };
    list.push(ingestion);
    return {
      ingestion_id: ingestion.id,
      status: ingestion.status,
      rows_accepted: ingestion.rows_accepted,
      rows_rejected: ingestion.rows_rejected,
      rejections,
    };
  }

  return api;
}

/** A filled template for MP: every uploadable indicator for every division. */
export function filledTemplate(extraRows: string[] = []): string {
  const rows = seedValues(madhyaPradesh, { skip: ["shahdol"] }).map((value) => {
    const area = madhyaPradesh.areas.find((item) => item.code === value.area);
    return [
      value.area,
      area?.name ?? "",
      value.indicator,
      String(value.value),
      value.vintage,
      value.source_name,
      value.source_url ?? "",
      "",
    ].join(",");
  });
  return [
    "area_code,area_name,indicator_code,value,vintage,source_name,source_url,notes",
    ...rows,
    ...extraRows,
  ].join("\n");
}
