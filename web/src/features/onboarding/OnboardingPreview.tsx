"use client";

import { useCallback, useEffect, useState } from "react";

import { Button, buttonClassName } from "@/components/Button";
import {
  getSetupOptions,
  loadActionRepository,
  type ActionRepositoryStatus,
} from "@/lib/setupClient";

import type { SetupCountryOption } from "./data/geo";
import {
  exampleSetupSectors,
  OnboardingWizard,
  type SetupSector,
} from "./OnboardingWizard";
import { useOnboardingStore } from "./store";
import styles from "./OnboardingPreview.module.css";

type PreviewState =
  | { phase: "loading" }
  | {
      phase: "wizard";
      sectors: SetupSector[];
      geographies: SetupCountryOption[];
      repository: ActionRepositoryStatus;
    }
  | { phase: "finished" }
  | { phase: "error"; message: string };

/**
 * The setup wizard as a reviewer sees it, on an installation that is already
 * set up (`/onboarding?preview=1`). It reads the same public setup choices and
 * action count as real setup, but "Launch CHART" saves nothing: no
 * `POST /setup/complete`, no sign-in needed, and the installation is never
 * reset. The wizard's draft is cleared on the way in and out.
 */
export function OnboardingPreview() {
  const [state, setState] = useState<PreviewState>({ phase: "loading" });

  const start = useCallback(async () => {
    setState({ phase: "loading" });
    useOnboardingStore.getState().reset();
    try {
      const [options, repository] = await Promise.all([
        getSetupOptions(),
        loadActionRepository(),
      ]);
      setState({
        phase: "wizard",
        sectors: options.sectors?.length ? options.sectors : exampleSetupSectors,
        geographies: options.geographies ?? [],
        repository,
      });
    } catch (error) {
      setState({
        phase: "error",
        message:
          error instanceof Error ? error.message : "The setup preview could not load.",
      });
    }
  }, []);

  useEffect(() => {
    void start();
  }, [start]);

  const banner = (
    <p className={styles.banner} role="status">
      <strong>Preview</strong> Nothing you choose here is saved, and this CHART
      installation is not changed.
    </p>
  );

  if (state.phase === "wizard") {
    return (
      <OnboardingWizard
        notice={banner}
        sectors={state.sectors}
        geographyCatalog={state.geographies}
        actionRepositoryCount={state.repository.actionCount}
        onLaunch={() => {
          useOnboardingStore.getState().reset();
          setState({ phase: "finished" });
        }}
      />
    );
  }

  return (
    <main className={styles.page}>
      {banner}
      <section className={styles.card} aria-live="polite">
        <span>Setup preview</span>
        <h1>
          {state.phase === "finished"
            ? "That is the end of setup"
            : state.phase === "error"
              ? "The preview could not open"
              : "Opening the setup preview"}
        </h1>
        <p>
          {state.phase === "finished"
            ? "On a new installation, Launch CHART would now create the workspace and open its dashboard. In this preview nothing was saved."
            : state.phase === "error"
              ? state.message
              : "Loading the setup choices and the action repository."}
        </p>
        {state.phase !== "loading" && (
          <div className={styles.actions}>
            <Button onClick={() => void start()}>
              {state.phase === "finished" ? "Start the preview again" : "Try again"}
            </Button>
            <a className={buttonClassName({ variant: "secondary" })} href="/">
              Back to CHART
            </a>
          </div>
        )}
      </section>
    </main>
  );
}
