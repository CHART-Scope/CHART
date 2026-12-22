"use client";

import { useEffect, useState } from "react";

import type { Suggestion } from "@/lib/actionsClient";

/** Names typed one per line; sent as lists. */
type Lines = string;

/** The form as typed: lists of free names are kept as lines until sent. */
export type Draft = Omit<
  Suggestion,
  "departments" | "stakeholders" | "stakeholders_in" | "stakeholders_ke"
> & {
  departments: Lines;
  stakeholders: Lines;
  stakeholders_in: Lines;
  stakeholders_ke: Lines;
};

export const EMPTY_DRAFT: Draft = {
  scope: "generic",
  submitter: { name: "", organisation: "", email: "" },
  title: "",
  summary: "",
  description: "",
  description_in: "",
  description_ke: "",
  hazards: [],
  health_outcomes: [],
  target_populations: [],
  timing: [],
  action_types: [],
  levels: [],
  departments: "",
  stakeholders: "",
  stakeholders_in: "",
  stakeholders_ke: "",
  other_stakeholders: "",
  rationale: "",
  expected_outcomes: "",
  cost_level: null,
  cost_reasoning: "",
  references: "",
  case_studies: "",
  decision_trigger: "",
  note: "",
};

/** Limits the API checks, shown as counters and checked before sending. */
export const LIMITS = { title: 110, summary: 200, description: 4000 } as const;
export const MIN_DESCRIPTION = 20;

const KEY = "chart:suggest-action-draft";

/** The draft, kept in this browser as it is typed, so a closed tab loses nothing. */
export function useDraft() {
  const [draft, setDraft] = useState<Draft>(EMPTY_DRAFT);
  const [restored, setRestored] = useState(false);
  useEffect(() => {
    try {
      const saved = window.localStorage.getItem(KEY);
      if (saved) setDraft({ ...EMPTY_DRAFT, ...(JSON.parse(saved) as Partial<Draft>) });
    } catch {
      // A damaged or blocked store starts an empty draft.
    }
    setRestored(true);
  }, []);
  useEffect(() => {
    if (!restored) return;
    try {
      window.localStorage.setItem(KEY, JSON.stringify(draft));
    } catch {
      // Private browsing may refuse storage; the form still works.
    }
  }, [draft, restored]);
  const update = (patch: Partial<Draft>) =>
    setDraft((current) => ({ ...current, ...patch }));
  const clear = () => {
    window.localStorage.removeItem(KEY);
    setDraft(EMPTY_DRAFT);
  };
  return { draft, update, clear };
}

const lines = (text: string) =>
  text
    .split(/\n|;/)
    .map((line) => line.trim())
    .filter(Boolean);

/** The draft as POST /actions/submissions takes it. */
export function toSuggestion(draft: Draft): Suggestion {
  return {
    ...draft,
    departments: lines(draft.departments),
    stakeholders: lines(draft.stakeholders),
    stakeholders_in: lines(draft.stakeholders_in),
    stakeholders_ke: lines(draft.stakeholders_ke),
  };
}

/** What is still missing from the three required answers, by step. */
export function missing(draft: Draft): { step: "action" | "what"; message: string }[] {
  const problems: { step: "action" | "what"; message: string }[] = [];
  if (draft.title.trim().length < 3)
    problems.push({ step: "action", message: "Add a title." });
  if (draft.summary.trim().length < 3)
    problems.push({ step: "action", message: "Add a one-line summary." });
  if (draft.description.trim().length < MIN_DESCRIPTION)
    problems.push({
      step: "what",
      message: `Describe the key steps in at least ${MIN_DESCRIPTION} characters.`,
    });
  return problems;
}
