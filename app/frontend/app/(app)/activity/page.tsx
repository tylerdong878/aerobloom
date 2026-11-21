import { ActivityIcon } from "lucide-react";
import type { Metadata } from "next";

import { ComingSoon } from "@/components/coming-soon";

export const metadata: Metadata = {
  title: "Activity",
};

export default function ActivityPage() {
  return (
    <ComingSoon icon={ActivityIcon} title="Activity">
      The garden’s whole history, filtered by type and bed, with a CSV download. The latest events are on Overview for now.
    </ComingSoon>
  );
}
