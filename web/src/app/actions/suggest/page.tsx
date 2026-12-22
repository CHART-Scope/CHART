import type { Metadata } from "next";

import { SuggestAction } from "@/features/actionRepository/suggest/SuggestAction";
import { PublicPage } from "@/features/publicSite";

export const metadata: Metadata = {
  title: "Suggest an action | CHART",
  description:
    "Share an action that helps protect health from climate hazards. The CHART team reviews every suggestion.",
};

export default function SuggestActionPage() {
  return (
    <PublicPage active="actions">
      <SuggestAction />
    </PublicPage>
  );
}
