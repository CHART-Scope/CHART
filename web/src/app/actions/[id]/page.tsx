import type { Metadata } from "next";

import { ActionDetail } from "@/features/actionRepository/ActionDetail";
import { PublicPage } from "@/features/publicSite";

export const metadata: Metadata = { title: "Action | CHART" };

export default async function ActionPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  return (
    <PublicPage active="actions">
      <ActionDetail id={id} />
    </PublicPage>
  );
}
