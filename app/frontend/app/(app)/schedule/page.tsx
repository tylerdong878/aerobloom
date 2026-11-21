import type { Metadata } from "next";

import { ScheduleView } from "./schedule-view";

export const metadata: Metadata = {
  title: "Schedule",
};

export default function SchedulePage() {
  return (
    <div className="mx-auto w-full max-w-7xl">
      <ScheduleView />
    </div>
  );
}
