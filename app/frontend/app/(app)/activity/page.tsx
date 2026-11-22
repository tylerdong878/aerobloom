import type { Metadata } from "next";

import { ActivityView } from "./activity-view";

export const metadata: Metadata = {
  title: "Activity",
};

export default function ActivityPage() {
  return (
    <div className="mx-auto w-full max-w-7xl">
      <ActivityView />
    </div>
  );
}
