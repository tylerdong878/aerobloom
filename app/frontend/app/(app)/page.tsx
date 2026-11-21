import type { Metadata } from "next";

import { DashboardView } from "../dashboard/dashboard-view";

export const metadata: Metadata = {
  title: "Overview",
};

export default function OverviewPage() {
  return <DashboardView />;
}
