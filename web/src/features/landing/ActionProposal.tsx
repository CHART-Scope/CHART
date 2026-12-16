"use client";

import { type FormEvent, useState } from "react";
import { Button } from "@/components/Button";
import { Modal } from "@/components/Modal";
import { submitProposal } from "@/lib/actionsClient";
import styles from "./Landing.module.css";

export function ActionProposal() {
  const [open, setOpen] = useState(false);
  const [state, setState] = useState<"idle" | "sending" | "sent" | "failed">("idle");
  const sending = state === "sending";
  function close() {
    if (!sending) {
      setOpen(false);
      setState("idle");
    }
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (sending) return;
    const data = new FormData(event.currentTarget);
    setState("sending");
    try {
      await submitProposal({
        title: String(data.get("title")).trim(),
        description: String(data.get("description")).trim(),
        evidence: String(data.get("evidence")).trim(),
      });
      setState("sent");
    } catch {
      setState("failed");
    }
  }

  return (
    <>
      <Button size="sm" variant="secondary" onClick={() => setOpen(true)}>
        Suggest an action
      </Button>
      <Modal open={open} onClose={close} title="Suggest an action">
        {state === "sent" ? (
          <>
            <p role="status">
              Your action is pending review. The team will check the evidence before
              publication.
            </p>
            <Button onClick={close}>Done</Button>
          </>
        ) : (
          <form className={styles.form} onSubmit={submit}>
            <p>
              Share a climate and health action for the team to review. Leave out
              personal or confidential information.
            </p>
            <label>
              Action title
              <input type="text" name="title" minLength={3} maxLength={200} required />
            </label>
            <label>
              What should people do, and who would benefit?
              <textarea
                name="description"
                rows={4}
                minLength={20}
                maxLength={4000}
                required
              />
            </label>
            <label>
              Supporting evidence or source
              <textarea
                name="evidence"
                rows={2}
                minLength={5}
                maxLength={1000}
                required
              />
            </label>
            {state === "failed" && (
              <p role="alert">
                We couldn’t confirm receipt. Keep a copy of your proposal and contact
                the CHART team if this continues.
              </p>
            )}
            <div className={styles.formActions}>
              <Button
                type="button"
                variant="secondary"
                disabled={sending}
                onClick={close}
              >
                Cancel
              </Button>
              <Button type="submit" disabled={sending}>
                {sending ? "Submitting…" : "Submit for review"}
              </Button>
            </div>
          </form>
        )}
      </Modal>
    </>
  );
}
