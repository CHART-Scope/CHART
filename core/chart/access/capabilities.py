"""The capabilities code enforces, and the defaults a workspace starts with.

Modules and levels are fixed here because code checks them. Roles and
departments are rows: these defaults are only what a new workspace is
seeded with (``chart.access.workspaces``).
"""

from __future__ import annotations

MODULES = (
    "risk",
    "data",
    "vra",
    "actions",
    "plans",
    "seasons",
    "people",
    "departments",
    "workspace",
)
LEVELS = ("read", "write", "manage")
RANK = {level: index for index, level in enumerate(LEVELS)}

# Writes in these modules reach only resources owned by one of the member's
# departments, unless they manage the module; reads are never narrowed.
DEPARTMENT_SCOPED = frozenset({"actions", "data", "vra"})

_READ_ALL = {module: "read" for module in MODULES if module != "workspace"}

# key: (name, {module: level}), highest first.
DEFAULT_ROLES: dict[str, tuple[str, dict[str, str]]] = {
    "workspace_admin": (
        "Workspace admin",
        {module: "manage" for module in MODULES},
    ),
    "planning_lead": (
        "Planning lead",
        {
            **_READ_ALL,
            "risk": "write",
            "actions": "manage",
            "plans": "write",
            "people": "write",
            "departments": "write",
        },
    ),
    "implementation_officer": (
        "Implementation officer",
        {**_READ_ALL, "actions": "write", "plans": "write"},
    ),
    "data_officer": (
        "Data officer",
        {**_READ_ALL, "data": "write", "vra": "write"},
    ),
    "viewer": ("Viewer", dict(_READ_ALL)),
}

# A new workspace's departments: the "Responsible department" options of the
# action repository (Airtable, December 2026), so the departments members pick
# match the ones actions name. Members rename, archive and add their own.
GENERIC_DEPARTMENTS = (
    "Health",
    "Disaster management",
    "Meteorology",
    "Labour and occupational safety",
    "Local government",
    "Transport and public works",
    "Rural development",
    "Education",
    "Social protection",
    "Environment and urban planning",
)
COUNTRY_DEPARTMENTS = {
    "IN": (
        "Dept of Health & Family Welfare; NHM",
        "SDMA; NDMA India",
        "IMD",
        "Ministry of Labour & Employment; State Labour Depts",
        "Urban local bodies; municipal corporations",
        "PWD & Transport",
        "Rural Development",
        "Dept of School Education & Literacy; State School Education Depts",
        "MoEFCC; State Forest Depts",
        "Ministry of Housing & Urban Affairs; State Urban Development Depts",
        "Ministry of Social Justice & Empowerment; State Social Welfare Depts",
        "Ministry of Women & Child Development; State WCD Depts",
    ),
    "KE": (
        "Ministry of Health; county health departments",
        "NDMA Kenya; county disaster units",
        "KMD",
        "MoLSP; DOSHS",
        "County governments",
        "Ministry of Education; county ECDE departments",
        "State Dept for Public Works; county public works",
        "Ministry of Environment, Climate Change and Forestry; Kenya Forest Service",
        "State Dept for Housing and Urban Development; county physical planning",
        "State Dept for Social Protection and Senior Citizen Affairs",
        "Directorate of Children Services",
    ),
}


def default_departments(country_code: str) -> tuple[str, ...]:
    """The departments a new workspace for this country starts with."""

    return COUNTRY_DEPARTMENTS.get(country_code.upper(), GENERIC_DEPARTMENTS)


def higher(a: str | None, b: str | None) -> str | None:
    if a is None:
        return b
    if b is None:
        return a
    return a if RANK[a] >= RANK[b] else b
