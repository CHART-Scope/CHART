import type { Metadata } from "next";

import { ActionLibrary } from "@/features/actionRepository/ActionLibrary";
import { PublicPage } from "@/features/publicSite";

export const metadata: Metadata = {
  title: "Action repository | CHART",
  description:
    "A searchable library of evidence-based climate x health actions, with the steps, rationale, cost and evidence behind each.",
};

export default function ActionsPage() {
  return (
    <PublicPage active="actions">
      <ActionLibrary />
    </PublicPage>
  );
}
