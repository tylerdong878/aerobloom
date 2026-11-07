import type { Metadata } from "next";

import { ScheduleView } from "./schedule-view";

export const metadata: Metadata = { title: "Watering schedule" };

export default function SchedulePage() {
  return <ScheduleView />;
}
