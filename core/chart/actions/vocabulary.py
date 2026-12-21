"""The tags a suggested action may carry: the action base's own options.

A suggestion can only name these, so the public cannot add options to the
base. ``web/src/features/actionRepository/suggest/vocabulary.ts`` offers the same
lists as chips; ``tests/test_actions_api.py`` keeps the two in step.
"""

from __future__ import annotations

from typing import Literal

Scope = Literal["generic", "IN", "KE"]

#: Airtable table a suggestion lands in, by scope (publish.TABLES' names).
SCOPE_TABLES: dict[str, str] = {
    "generic": "Generic actions",
    "IN": "India-only actions",
    "KE": "Kenya-only actions",
}

Hazard = Literal[
    "Extreme heat",
    "Floods",
    "Drought",
    "Storms and cyclones",
    "Ambient air pollution",
    "Household air pollution",
    "Sea level rise",
    "Wildfire",
    "Cold wave",
]

HealthOutcome = Literal[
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
]

TargetPopulation = Literal[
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
]

Timing = Literal["Before season", "During season", "After season", "Year-round"]

ActionType = Literal[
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
]

Level = Literal[
    "Individual",
    "Household",
    "Community",
    "Health facility",
    "Workplace",
    "Sub-national (district / county)",
    "National",
]
