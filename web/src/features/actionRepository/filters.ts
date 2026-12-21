import type { Action } from "@/lib/actionsClient";

/** The repository's filters, in frame 04's order, and the field each reads. */
export const FILTERS = [
  { key: "hazards", label: "Climate hazard" },
  { key: "health_outcomes", label: "Health outcome" },
  { key: "target_populations", label: "Target population" },
  { key: "action_types", label: "Action type" },
  { key: "levels", label: "Level" },
  { key: "departments", label: "Responsible department" },
  { key: "cost_level", label: "Cost level" },
] as const;

export type FilterKey = (typeof FILTERS)[number]["key"];
export type Filters = Partial<Record<FilterKey, string>>;

export function tagsOf(action: Action, key: FilterKey): string[] {
  if (key === "cost_level") return action.cost_level ? [action.cost_level] : [];
  return action[key];
}

/** Each filter's choices: the values the published actions carry. */
export function choicesOf(actions: Action[], key: FilterKey): string[] {
  return [...new Set(actions.flatMap((action) => tagsOf(action, key)))].sort();
}

const searched = (action: Action) =>
  [
    action.title,
    action.summary,
    action.description,
    ...action.hazards,
    ...action.health_outcomes,
    ...action.target_populations,
    ...action.action_types,
    ...action.departments,
    ...action.stakeholders,
  ]
    .join(" ")
    .toLowerCase();

/** The actions that hold every word searched for and every chosen tag. */
export function matching(actions: Action[], query: string, filters: Filters): Action[] {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  return actions.filter((action) => {
    const text = searched(action);
    return (
      words.every((word) => text.includes(word)) &&
      FILTERS.every(
        ({ key }) => !filters[key] || tagsOf(action, key).includes(filters[key]),
      )
    );
  });
}
