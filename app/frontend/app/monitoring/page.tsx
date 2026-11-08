import type { Metadata } from "next";
import { MonitoringView } from "./monitoring-view";

export const metadata: Metadata = {
  title: "Monitoring",
};

export default function MonitoringPage() {
  return (
    <main className="mx-auto w-full max-w-3xl flex-1 p-4">
      <MonitoringView />
    </main>
  );
}
