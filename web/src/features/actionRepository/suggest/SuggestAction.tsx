"use client";

import Link from "next/link";
import { useRef, useState, type ReactNode } from "react";

import { Button, buttonClassName } from "@/components/Button";
import { PublicBreadcrumb } from "@/features/publicSite";
import { submitSuggestion } from "@/lib/actionsClient";

import { missing, toSuggestion, useDraft, type Draft } from "./draft";
import {
  ActionStep,
  EvidenceStep,
  WhatStep,
  WhereStep,
  WhoStep,
  WhyStep,
  type StepProps,
} from "./steps";
import styles from "./Suggest.module.css";

type StepId = "where" | "action" | "what" | "who" | "why" | "evidence" | "review";

/** Frames 05a–05d: the steps in order, each with its tab label and guidance. */
const STEPS: {
  id: StepId;
  tab: string;
  name: string;
  heading: string;
  intro: string;
  Form?: (props: StepProps) => ReactNode;
  aside: { title: string; text: string };
}[] = [
  {
    id: "where",
    tab: "Start",
    name: "Where it applies",
    heading: "Where does this action apply?",
    intro: "This decides which users see it in CHART.",
    Form: WhereStep,
    aside: {
      title: "Before you start",
      text: "Most actions work anywhere: “Provide oral rehydration salts at health facilities before the heat season” is a generic action, with India or Kenya detail added on top.",
    },
  },
  {
    id: "action",
    tab: "Step 2",
    name: "The action",
    heading: "The action",
    intro: "What it is and who it protects.",
    Form: ActionStep,
    aside: {
      title: "Naming the action",
      text: "✗ Heat and pregnancy. ✓ Provide pregnancy-specific heat health counselling to pregnant women.",
    },
  },
  {
    id: "what",
    tab: "Step 3",
    name: "What to do",
    heading: "What to do",
    intro: "The steps someone needs to carry out the action.",
    Form: WhatStep,
    aside: {
      title: "Key steps",
      text: "Write the steps as a short list someone could follow, in the order they happen.",
    },
  },
  {
    id: "who",
    tab: "Step 4",
    name: "Who's responsible",
    heading: "Who's responsible",
    intro: "The department that leads and the people who carry it out.",
    Form: WhoStep,
    aside: {
      title: "Roles, not names",
      text: "Name the function (disaster management authority) rather than the agency, and the role (community health worker) rather than the cadre.",
    },
  },
  {
    id: "why",
    tab: "Step 5",
    name: "Why and cost",
    heading: "Why and cost",
    intro: "Why it works, what it should change and what it costs.",
    Form: WhyStep,
    aside: {
      title: "Cost levels",
      text: "Low uses existing staff and budgets; medium needs new supplies or training; high needs new construction or staff.",
    },
  },
  {
    id: "evidence",
    tab: "Step 6",
    name: "Evidence",
    heading: "Evidence",
    intro: "What shows the action works, and anything reviewers should know.",
    Form: EvidenceStep,
    aside: {
      title: "Evidence",
      text: "Peer-reviewed studies, guidelines and programme evaluations all count. Add a link where there is one.",
    },
  },
  {
    id: "review",
    tab: "Review",
    name: "Review and submit",
    heading: "Review and submit",
    intro: "This is what the CHART collaborators will receive.",
    aside: {
      title: "Last check",
      text: "Edit any section before sending. Once sent, the CHART collaborators review the suggestion and publish it when it's ready.",
    },
  },
];

const RULES = [
  "Use role names, then cadres: community health worker, not ASHA or CHP.",
  "Use the function, then the agency: national meteorological service, not IMD or KMD.",
  "Use global or regional evidence where available, then local case studies.",
  "Leave the generic field blank only if the action makes sense without it.",
];

/**
 * Frames 05a–05e · Suggest an action. Seven steps, the draft saved in the
 * browser as it is typed; only the title, summary and description are
 * required. Sending creates a "Pending review" row for the CHART collaborators.
 */
export function SuggestAction() {
  const { draft, update, clear } = useDraft();
  const [index, setIndex] = useState(0);
  const [sending, setSending] = useState(false);
  const [failed, setFailed] = useState(false);
  const [sent, setSent] = useState<{ title: string; scope: Draft["scope"] } | null>(
    null,
  );
  const top = useRef<HTMLHeadingElement>(null);
  const step = STEPS[index];

  const go = (next: number) => {
    setIndex(next);
    setFailed(false);
    top.current?.focus();
    window.scrollTo({ top: 0 });
  };
  const problems = missing(draft);
  const blocking = problems.filter((problem) => problem.step === step.id);
  // A required field shows its error once something is typed in it; until
  // the step's required fields are filled, Next stays off and says why.
  const errors = fieldErrors(draft);
  const next = () => {
    if (!blocking.length) go(index + 1);
  };
  const waiting = step.id === "review" ? problems : blocking;
  const send = async () => {
    if (problems.length)
      return go(STEPS.findIndex((item) => item.id === problems[0].step));
    setSending(true);
    setFailed(false);
    try {
      await submitSuggestion(toSuggestion(draft));
      setSent({ title: draft.title, scope: draft.scope });
      clear();
      setIndex(0);
    } catch {
      setFailed(true);
    } finally {
      setSending(false);
    }
  };

  if (sent !== null) return <Sent {...sent} onAnother={() => setSent(null)} />;

  return (
    <>
      <PublicBreadcrumb
        items={[
          { label: "Action repository", href: "/actions" },
          { label: "Suggest an action" },
        ]}
      />
      <h1 className={styles.title}>Suggest a new action</h1>
      <p className={styles.intro}>
        Share an action that helps protect health from climate hazards. It takes about
        10 minutes. Only the title, summary and description are required, and your draft
        is saved as you type. The CHART collaborators review every suggestion before it
        appears in the tool.
      </p>

      <ol className={styles.progress} aria-label="Steps">
        {STEPS.map((item, position) => (
          <li
            key={item.id}
            data-state={
              position < index ? "done" : position === index ? "current" : undefined
            }
            aria-current={position === index ? "step" : undefined}
          >
            <button type="button" onClick={() => go(position)}>
              <span>{item.tab}</span>
              {item.name}
            </button>
          </li>
        ))}
      </ol>

      <div className={styles.layout}>
        <section className={styles.form} aria-labelledby="suggest-step">
          <h2 id="suggest-step" ref={top} tabIndex={-1}>
            {step.heading}
          </h2>
          <p className={styles.stepIntro}>{step.intro}</p>
          {step.Form ? (
            <step.Form draft={draft} update={update} errors={errors} />
          ) : (
            <Review
              draft={draft}
              onEdit={(id) => go(STEPS.findIndex((s) => s.id === id))}
            />
          )}
          {failed && (
            <p className={styles.failed} role="alert">
              Your suggestion could not be sent just now. Your draft is saved in this
              browser; try again in a few minutes.
            </p>
          )}
          <div className={styles.actions}>
            {index > 0 ? (
              <Button variant="secondary" onClick={() => go(index - 1)}>
                Back
              </Button>
            ) : (
              <span />
            )}
            {step.id === "review" ? (
              <Button
                onClick={send}
                disabled={sending || problems.length > 0}
                aria-describedby={waiting.length ? "suggest-needs" : undefined}
              >
                {sending ? "Sending…" : "Send suggestion"}
              </Button>
            ) : (
              <Button
                onClick={next}
                disabled={blocking.length > 0}
                aria-describedby={waiting.length ? "suggest-needs" : undefined}
              >
                Next: {STEPS[index + 1].name}
              </Button>
            )}
          </div>
          {waiting.length > 0 && (
            <p id="suggest-needs" className={styles.needs}>
              <span className={styles.required}>*</span> To continue:{" "}
              {waiting.map((problem) => problem.message).join(" ")}
            </p>
          )}
        </section>

        <aside className={styles.aside} aria-label="Guidance">
          <div className={styles.guide}>
            <h3>{step.aside.title}</h3>
            <p>{step.aside.text}</p>
          </div>
          <div className={styles.rules}>
            <h3>Start generic, then go specific</h3>
            <ul>
              {RULES.map((rule) => (
                <li key={rule}>{rule}</li>
              ))}
            </ul>
          </div>
        </aside>
      </div>
    </>
  );
}

/** Errors for the required fields someone has started but not finished. */
function fieldErrors(draft: Draft) {
  const problems = missing(draft);
  const has = (text: string, value: string) =>
    value.trim()
      ? problems.find((problem) => problem.message.includes(text))
      : undefined;
  return {
    title: has("title", draft.title)?.message,
    summary: has("summary", draft.summary)?.message,
    description: has("Describe", draft.description)?.message,
  };
}

const SCOPE_LABELS = { generic: "All countries", IN: "India only", KE: "Kenya only" };

/** 05d · every answer by section, with an Edit link back to its step. */
function Review({ draft, onEdit }: { draft: Draft; onEdit: (id: StepId) => void }) {
  const who = draft.submitter;
  const join = (values: string[]) => values.join(", ");
  const withCountries = (generic: string, india: string, kenya: string) =>
    [generic, india && `India: ${india}`, kenya && `Kenya: ${kenya}`]
      .filter(Boolean)
      .join("\n\n");
  const sections: [StepId, string, [string, string][]][] = [
    [
      "where",
      "Where it applies",
      [
        ["Scope", SCOPE_LABELS[draft.scope]],
        [
          "Submitted by",
          [who.name, who.organisation, who.email].filter(Boolean).join(", "),
        ],
      ],
    ],
    [
      "action",
      "The action",
      [
        ["Title", draft.title],
        ["Summary", draft.summary],
        ["Climate hazard", join(draft.hazards)],
        ["Health outcome", join(draft.health_outcomes)],
        ["Target population", join(draft.target_populations)],
      ],
    ],
    [
      "what",
      "What to do",
      [
        [
          "Description and key steps",
          withCountries(draft.description, draft.description_in, draft.description_ke),
        ],
        ["Timing", join(draft.timing)],
        ["Action type", join(draft.action_types)],
        ["Level", join(draft.levels)],
      ],
    ],
    [
      "who",
      "Who's responsible",
      [
        ["Responsible department", draft.departments],
        [
          "Responsible stakeholders",
          withCountries(
            draft.stakeholders,
            draft.stakeholders_in,
            draft.stakeholders_ke,
          ),
        ],
        ["Other stakeholders", draft.other_stakeholders],
      ],
    ],
    [
      "why",
      "Why and cost",
      [
        ["Rationale", draft.rationale],
        ["Expected outcomes", draft.expected_outcomes],
        ["Cost level", draft.cost_level ?? ""],
        ["Cost reasoning", draft.cost_reasoning],
      ],
    ],
    [
      "evidence",
      "Evidence",
      [
        ["References", draft.references],
        ["Case studies", draft.case_studies],
        ["CHART trigger (internal)", draft.decision_trigger],
        ["Note to reviewers", draft.note],
      ],
    ],
  ];
  return (
    <div className={styles.review}>
      {sections.map(([id, title, rows]) => (
        <section key={id} aria-label={title}>
          <header>
            <h3>{title}</h3>
            <button
              type="button"
              onClick={() => onEdit(id)}
              aria-label={`Edit ${title}`}
            >
              Edit
            </button>
          </header>
          <dl>
            {rows.map(([label, value]) => (
              <div key={label}>
                <dt>{label}</dt>
                <dd data-empty={!value.trim() || undefined}>
                  {value.trim() || "Not filled in"}
                </dd>
              </div>
            ))}
          </dl>
        </section>
      ))}
    </div>
  );
}

/** 05e · sent. */

function Sent({
  title,
  scope,
  onAnother,
}: {
  title: string;
  scope: Draft["scope"];
  onAnother: () => void;
}) {
  return (
    <section className={styles.sent} aria-labelledby="suggest-sent">
      <span className={styles.check} aria-hidden="true">
        ✓
      </span>
      <h1 id="suggest-sent">Thank you, your suggestion has been sent</h1>
      <p>
        “{title}” ({SCOPE_LABELS[scope].toLowerCase()}) is waiting for review. The CHART
        collaborators will check it and publish it when it&rsquo;s ready.
      </p>
      <div className={styles.sentActions}>
        <Button variant="secondary" onClick={onAnother}>
          Suggest another action
        </Button>
        <Link href="/actions" className={buttonClassName()}>
          Back to the action repository
        </Link>
      </div>
    </section>
  );
}
