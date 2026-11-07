import type { Metadata } from "next";
import { Suspense } from "react";

import { HistoryView } from "./history-view";

export const metadata: Metadata = { title: "History" };

export default function HistoryPage() {
  return (
    <Suspense>
      <HistoryView />
    </Suspense>
  );
}
