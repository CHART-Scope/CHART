"use client";

import Link from "next/link";
import { useState } from "react";

import { ActionAttachments, attachmentsOf } from "@/features/actions/ActionAttachments";
import { RichText } from "@/features/actions/RichText";
import { timingSeason } from "@/features/actions/planLabels";
import { PublicBreadcrumb } from "@/features/publicSite";
import type { Action, Reference } from "@/lib/actionsClient";

import { ActionTile } from "./ActionTile";
import styles from "./ActionLibrary.module.css";
import { useLibraryAction } from "./useLibrary";

/** Frame 04a · one action: what to do and why on the left, its tags beside. */
export function ActionDetail({ id }: { id: string }) {
  const { action, loading, error, next } = useLibraryAction(id);
  const [open, setOpen] = useState<number | null>(null);

  if (loading)
    return (
      <p className={styles.message} aria-busy="true">
        Loading the action…
      </p>
    );
  if (!action)
    return (
      <>
        <PublicBreadcrumb items={[{ label: "Action repository", href: "/actions" }]} />
        <p className={styles.message} role="alert">
          {error
            ? "The action could not be loaded. Try again in a moment."
            : "This action is not in the public repository."}{" "}
          <Link href="/actions">Back to the action repository</Link>
        </p>
      </>
    );

  return (
    <article>
      <PublicBreadcrumb
        items={[
          { label: "Action repository", href: "/actions" },
          { label: action.title },
        ]}
      />
      <header className={styles.hero}>
        <div>
          <h1 className={styles.detailTitle}>{action.title}</h1>
          {action.summary && <p className={styles.summary}>{action.summary}</p>}
        </div>
        <ActionTile action={action} large />
      </header>

      <div className={styles.detail}>
        <div className={styles.sections}>
          <Section title="Description and key steps" text={action.description} />
          <Section title="Rationale" text={action.rationale} />
          <Section title="Expected outcomes" text={action.expected_outcomes} />
          <References title="References" items={action.references} />
          <References title="Case studies" items={action.case_studies} />
          {attachmentsOf(action).length > 0 && (
            <section className={styles.section}>
              <ActionAttachments
                attachments={attachmentsOf(action)}
                open={open}
                onOpen={setOpen}
              />
            </section>
          )}
        </div>
        <aside className={styles.facts} aria-label="About this action">
          <Facts action={action} />
        </aside>
      </div>

      {next && (
        <Link href={`/actions/${next.id}`} className={styles.next}>
          <span>Next action →</span>
          <strong>{next.title}</strong>
        </Link>
      )}
    </article>
  );
}

function Section({ title, text }: { title: string; text: string }) {
  if (!text.trim()) return null;
  return (
    <section className={styles.section}>
      <h2>{title}</h2>
      <RichText text={text} listClassName={styles.list} />
    </section>
  );
}

function References({ title, items }: { title: string; items: Reference[] }) {
  if (items.length === 0) return null;
  return (
    <section className={styles.section}>
      <h2>{title}</h2>
      <ul className={styles.list}>
        {items.map((item) => (
          <li key={item.citation}>
            {item.url ? (
              <a href={item.url} target="_blank" rel="noreferrer">
                {item.citation}
              </a>
            ) : (
              item.citation
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}

function Facts({ action }: { action: Action }) {
  const timing = action.seasons.map((season) => timingSeason[season]);
  const rows: [string, string[]][] = [
    ["Climate hazard", action.hazards],
    ["Health outcome", action.health_outcomes],
    ["Target population", action.target_populations],
    ["Responsible department", action.departments],
    ["Responsible stakeholders", action.stakeholders],
    ["Action type", action.action_types],
    ["Level", action.levels],
    ["Timing", timing],
    ["Cost level", action.cost_level ? [action.cost_level] : []],
  ];
  return (
    <dl>
      {rows
        .filter(([, values]) => values.length > 0)
        .map(([label, values]) => (
          <div key={label} className={styles.fact}>
            <dt>{label}</dt>
            <dd>
              <ul className={styles.tags}>
                {values.map((value) => (
                  <li
                    key={value}
                    className={label === "Climate hazard" ? styles.hazard : styles.tag}
                  >
                    {value}
                  </li>
                ))}
              </ul>
            </dd>
          </div>
        ))}
      {action.cost_reasoning && (
        <div className={styles.fact}>
          <dt>Cost reasoning</dt>
          <dd>{action.cost_reasoning}</dd>
        </div>
      )}
    </dl>
  );
}
