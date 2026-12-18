import { notFound } from "next/navigation";

import { ClimateLab } from "@/features/climateLab/ClimateLab";

export const metadata = { title: "Climate lab · CHART" };

/** Local design work only: the page exists when NEXT_PUBLIC_CLIMATE_LAB=1. */
export default function ClimateLabPage() {
  if (process.env.NEXT_PUBLIC_CLIMATE_LAB !== "1") notFound();
  return <ClimateLab />;
}
