import type { Metadata } from "next";
import { DashboardView } from "./dashboard/dashboard-view";

export const metadata: Metadata = {
  title: "Garden dashboard",
};

export default function Home() {
  return (
    <main className="mx-auto w-full max-w-7xl flex-1 p-4 sm:p-6">
      <DashboardView />
    </main>
  );
}
