/**
 * The tags a suggested action may carry: the action base's own options.
 * The API accepts only these (core/chart/actions/vocabulary.py), and
 * core/tests/test_actions_api.py keeps the two lists in step.
 */

/** Climate hazards. */
export const HAZARDS = [
  "Extreme heat",
  "Floods",
  "Drought",
  "Storms and cyclones",
  "Ambient air pollution",
  "Household air pollution",
  "Sea level rise",
  "Wildfire",
  "Cold wave",
] as const;

/** Health outcomes. */
export const HEALTH_OUTCOMES = [
  "Heatstroke and heat-related illness",
  "Dehydration",
  "Low birth weight",
  "Preterm birth",
  "Stillbirth",
  "Maternal heat illness and pregnancy complications",
  "Under-5 mortality",
  "Respiratory illness",
  "Communicable disease outbreaks",
  "Vector-borne disease",
  "Malnutrition",
  "Mental health",
  "Injury and displacement",
] as const;

/** Who the action protects. */
export const TARGET_POPULATIONS = [
  "General population",
  "Pregnant women",
  "Postpartum mothers",
  "Newborns and infants",
  "Children under 5",
  "Children",
  "Adolescents",
  "Women",
  "Elderly (60+)",
  "Outdoor workers",
  "Commuters and people in public spaces",
  "Patients at health facilities",
] as const;

/** When in the hazard season. */
export const TIMING = [
  "Before season",
  "During season",
  "After season",
  "Year-round",
] as const;

/** Kinds of action. */
export const ACTION_TYPES = [
  "Infrastructure: retrofit",
  "Infrastructure: new construction",
  "Supplies and commodities",
  "Clinical services and protocols",
  "Capacity building and training",
  "Behaviour change and communication",
  "Early warning and surveillance",
  "Policy and regulation",
  "Technology and data",
  "Financing and social protection",
  "Environment and nature-based",
  "Planning and coordination",
] as const;

/** Where the action is carried out. */
export const LEVELS = [
  "Individual",
  "Household",
  "Community",
  "Health facility",
  "Workplace",
  "Sub-national (district / county)",
  "National",
] as const;

export const COST_LEVELS = [
  "No additional cost",
  "Low",
  "Medium",
  "High",
  "Variable",
] as const;

export type Scope = "generic" | "IN" | "KE";
