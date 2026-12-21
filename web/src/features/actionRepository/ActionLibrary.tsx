"use client";

import Link from "next/link";
import { useState } from "react";

import { buttonClassName } from "@/components/Button";
import { InlineSelect } from "@/components/InlineSelect";
import { PublicBreadcrumb } from "@/features/publicSite";

import { ActionTile } from "./ActionTile";
import { FILTERS, choicesOf, matching, type Filters } from "./filters";
import styles from "./ActionLibrary.module.css";
import { useLibrary } from "./useLibrary";

/**
 * Frame 04 · Action repository: the published generic actions, searched and
 * filtered in the browser (the whole feed is one small read), each card
 * opening its detail page.
 */
export function ActionLibrary() {
  const library = useLibrary();
  const [query, setQuery] = useState("");
  const [filters, setFilters] = useState<Filters>({});
  const actions = library.data ?? [];
  const shown = matching(actions, query, filters);
  const narrowed = query.trim() !== "" || Object.values(filters).some(Boolean);

  return (
    <>
      <PublicBreadcrumb items={[{ label: "Action repository" }]} />
      <h1 className={styles.title}>Action repository</h1>
      <p className={styles.intro}>
        A searchable library of evidence-based climate x health actions. Filter by
        hazard, health outcome, who is protected, and which department leads, then open
        an action for the steps, rationale, cost and evidence behind it.
      </p>

      <div className={styles.toolbar}>
        <input
          type="search"
          className={styles.search}
          aria-label="Search actions"
          placeholder="Search actions, e.g. ORS, shade, pregnant women"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
        />
        <Link href="/actions/suggest" className={buttonClassName({ size: "lg" })}>
          + Suggest an action
        </Link>
      </div>

      <div className={styles.filters} role="group" aria-label="Filter actions">
        {FILTERS.map(({ key, label }) => (
          <InlineSelect
            key={key}
            aria-label={label}
            size="sm"
            value={filters[key] ?? ""}
            onChange={(value) =>
              setFilters((current) => ({ ...current, [key]: value }))
            }
            options={[
              { value: "", label },
              ...choicesOf(actions, key).map((value) => ({ value, label: value })),
            ]}
          />
        ))}
        {narrowed && (
          <button
            type="button"
            className={styles.clear}
            onClick={() => {
              setQuery("");
              setFilters({});
            }}
          >
            Clear filters
          </button>
        )}
      </div>

      {library.isPending ? (
        <ul className={styles.grid} aria-busy="true" aria-label="Loading actions">
          {Array.from({ length: 8 }, (_, index) => (
            <li key={index} className={`${styles.card} ${styles.placeholder}`} />
          ))}
        </ul>
      ) : library.isError ? (
        <p className={styles.message} role="alert">
          The action repository could not be loaded.{" "}
          <button
            type="button"
            className={styles.clear}
            onClick={() => library.refetch()}
          >
            Try again
          </button>
        </p>
      ) : (
        <>
          <p className={styles.count} role="status">
            Showing <strong>{shown.length}</strong> of {actions.length} actions
          </p>
          {shown.length === 0 ? (
            <p className={styles.message}>
              No actions match this search and these filters.
            </p>
          ) : (
            <ul className={styles.grid} aria-label="Actions">
              {shown.map((action) => (
                <li key={action.id}>
                  <Link href={`/actions/${action.id}`} className={styles.card}>
                    <ActionTile action={action} />
                    <div className={styles.cardBody}>
                      <h2>{action.title}</h2>
                      <ul className={styles.tags} aria-label="Climate hazard">
                        {action.hazards.map((hazard) => (
                          <li key={hazard} className={styles.hazard}>
                            {hazard}
                          </li>
                        ))}
                      </ul>
                    </div>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </>
      )}

      <p className={styles.footnote}>
        Content is drawn from the CHART Action repository (generic actions).
        Country-specific descriptions for India and Kenya are available in the CHART
        platform.
      </p>
    </>
  );
}
