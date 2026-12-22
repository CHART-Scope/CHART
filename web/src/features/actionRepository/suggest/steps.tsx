"use client";

import type { CostLevel } from "@/lib/actionsClient";

import type { Draft } from "./draft";
import { LIMITS } from "./draft";
import { Chips, Field, Layer } from "./fields";
import styles from "./Suggest.module.css";
import {
  ACTION_TYPES,
  COST_LEVELS,
  HAZARDS,
  HEALTH_OUTCOMES,
  LEVELS,
  TARGET_POPULATIONS,
  TIMING,
  type Scope,
} from "./vocabulary";

export type StepProps = {
  draft: Draft;
  update: (patch: Partial<Draft>) => void;
  /** Problems to show beside their fields once Next was tried. */
  errors: Partial<Record<"title" | "summary" | "description", string>>;
};

const SCOPES: { value: Scope; label: string; text: string }[] = [
  {
    value: "generic",
    label: "All countries",
    text: "Works anywhere. You can add India or Kenya detail on top.",
  },
  {
    value: "IN",
    label: "India only",
    text: "Depends on Indian systems, laws or agencies.",
  },
  {
    value: "KE",
    label: "Kenya only",
    text: "Depends on Kenyan systems, laws or agencies.",
  },
];

/** 05a · Where does this action apply? */
export function WhereStep({ draft, update }: StepProps) {
  const who = draft.submitter;
  const setWho = (patch: Partial<Draft["submitter"]>) =>
    update({ submitter: { ...who, ...patch } });
  return (
    <>
      <fieldset className={styles.field}>
        <legend>
          Scope<span className={styles.required}> *</span>
        </legend>
        <div className={styles.scopes} role="radiogroup" aria-label="Scope">
          {SCOPES.map((scope) => (
            <label key={scope.value} className={styles.scope}>
              <input
                type="radio"
                name="scope"
                value={scope.value}
                checked={draft.scope === scope.value}
                onChange={() => update({ scope: scope.value })}
              />
              <strong>{scope.label}</strong>
              <span>{scope.text}</span>
            </label>
          ))}
        </div>
      </fieldset>
      <h3 className={styles.subhead}>
        About you <span className={styles.optional}>(optional)</span>
      </h3>
      <div className={styles.row}>
        <Field
          label="Name"
          value={who.name}
          onChange={(name) => setWho({ name })}
          max={200}
        />
        <Field
          label="Organisation"
          value={who.organisation}
          onChange={(organisation) => setWho({ organisation })}
          max={200}
        />
      </div>
      <Field
        label="Email"
        type="email"
        hint="Only the CHART collaborators see this, to ask about your suggestion."
        value={who.email}
        onChange={(email) => setWho({ email })}
        max={200}
      />
    </>
  );
}

/** 05b · The action: what it is and who it protects. */
export function ActionStep({ draft, update, errors }: StepProps) {
  return (
    <>
      <Field
        label="Title"
        required
        hint="Start with a verb: Provide…, Set up…, Implement…, Ensure…"
        value={draft.title}
        onChange={(title) => update({ title })}
        max={LIMITS.title}
        error={errors.title}
      />
      <Field
        label="One-line summary"
        required
        value={draft.summary}
        onChange={(summary) => update({ summary })}
        max={LIMITS.summary}
        rows={2}
        error={errors.summary}
      />
      <Chips
        label="Climate hazard"
        options={HAZARDS}
        value={draft.hazards as (typeof HAZARDS)[number][]}
        onChange={(hazards) => update({ hazards })}
      />
      <Chips
        label="Health outcome"
        options={HEALTH_OUTCOMES}
        value={draft.health_outcomes as (typeof HEALTH_OUTCOMES)[number][]}
        onChange={(health_outcomes) => update({ health_outcomes })}
      />
      <Chips
        label="Target population"
        options={TARGET_POPULATIONS}
        value={draft.target_populations as (typeof TARGET_POPULATIONS)[number][]}
        onChange={(target_populations) => update({ target_populations })}
      />
    </>
  );
}

/** 05c · What to do: the steps, when, what kind and at what level. */
export function WhatStep({ draft, update, errors }: StepProps) {
  return (
    <>
      <Field
        label="Description and key steps"
        required
        hint="Generic version: use role names and functions, not national cadres or agencies."
        value={draft.description}
        onChange={(description) => update({ description })}
        max={LIMITS.description}
        rows={8}
        error={errors.description}
      />
      <CountryLayers
        what="description"
        draft={draft}
        update={update}
        keys={["description_in", "description_ke"]}
        rows={4}
      />
      <Chips
        label="When should this happen?"
        options={TIMING}
        value={draft.timing as (typeof TIMING)[number][]}
        onChange={(timing) => update({ timing })}
      />
      <Chips
        label="Action type"
        options={ACTION_TYPES}
        value={draft.action_types as (typeof ACTION_TYPES)[number][]}
        onChange={(action_types) => update({ action_types })}
      />
      <Chips
        label="Level"
        options={LEVELS}
        value={draft.levels as (typeof LEVELS)[number][]}
        onChange={(levels) => update({ levels })}
      />
    </>
  );
}

/** Step 4 · Who's responsible. */
export function WhoStep({ draft, update }: StepProps) {
  return (
    <>
      <Field
        label="Responsible department"
        hint="One per line, by function: health, disaster management, labour…"
        value={draft.departments}
        onChange={(departments) => update({ departments })}
        rows={3}
      />
      <Field
        label="Responsible stakeholders"
        hint="One per line, by role: community health worker, facility in-charge…"
        value={draft.stakeholders}
        onChange={(stakeholders) => update({ stakeholders })}
        rows={3}
      />
      <CountryLayers
        what="stakeholders"
        draft={draft}
        update={update}
        keys={["stakeholders_in", "stakeholders_ke"]}
        rows={3}
      />
      <Field
        label="Other stakeholders"
        hint="Partners who support the action without leading it."
        value={draft.other_stakeholders}
        onChange={(other_stakeholders) => update({ other_stakeholders })}
        rows={2}
      />
    </>
  );
}

/** Step 5 · Why and cost. */
export function WhyStep({ draft, update }: StepProps) {
  return (
    <>
      <Field
        label="Rationale"
        hint="Why this protects health: the pathway from the hazard to the outcome."
        value={draft.rationale}
        onChange={(rationale) => update({ rationale })}
        rows={4}
      />
      <Field
        label="Expected outcomes"
        value={draft.expected_outcomes}
        onChange={(expected_outcomes) => update({ expected_outcomes })}
        rows={3}
      />
      <Chips
        label="Cost level"
        single
        options={COST_LEVELS}
        value={draft.cost_level ? [draft.cost_level] : []}
        onChange={([cost]) => update({ cost_level: (cost as CostLevel) ?? null })}
      />
      <Field
        label="Cost reasoning"
        hint="What the cost covers, and what already exists that it builds on."
        value={draft.cost_reasoning}
        onChange={(cost_reasoning) => update({ cost_reasoning })}
        rows={3}
      />
    </>
  );
}

/** Step 6 · Evidence. */
export function EvidenceStep({ draft, update }: StepProps) {
  return (
    <>
      <Field
        label="References"
        hint="One per line: “Citation: https://…”. Global or regional evidence first."
        value={draft.references}
        onChange={(references) => update({ references })}
        rows={4}
      />
      <Field
        label="Case studies"
        hint="One per line, as above: where it has been done, ideally locally."
        value={draft.case_studies}
        onChange={(case_studies) => update({ case_studies })}
        rows={3}
      />
      <Field
        label="CHART trigger (internal)"
        hint="What in CHART should prompt this action, e.g. a heat alert or a high forecast share."
        value={draft.decision_trigger}
        onChange={(decision_trigger) => update({ decision_trigger })}
        rows={2}
      />
      <Field
        label="Note to reviewers"
        value={draft.note}
        onChange={(note) => update({ note })}
        rows={3}
      />
    </>
  );
}

function CountryLayers({
  what,
  draft,
  update,
  keys,
  rows,
}: {
  what: string;
  draft: Draft;
  update: (patch: Partial<Draft>) => void;
  keys: [keyof Draft & string, keyof Draft & string];
  rows: number;
}) {
  const countries = [
    { key: keys[0], name: "India", code: "IN" },
    { key: keys[1], name: "Kenya", code: "KE" },
  ].filter((country) => draft.scope === "generic" || draft.scope === country.code);
  return countries.map((country) => (
    <Layer
      key={country.key}
      label={`Add ${country.name} detail to ${what}`}
      filled={Boolean(draft[country.key])}
    >
      <Field
        label={`${country.name} detail (optional)`}
        hint={`Shown after the generic text for places in ${country.name}. Start with “In ${country.name}, …”.`}
        value={draft[country.key] as string}
        onChange={(value) => update({ [country.key]: value })}
        rows={rows}
      />
    </Layer>
  ));
}
