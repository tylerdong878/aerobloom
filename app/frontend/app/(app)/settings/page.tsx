import type { Metadata } from "next";

import { SettingsView } from "./settings-view";

export const metadata: Metadata = {
  title: "Settings",
};

export default function SettingsPage() {
  return (
    <div className="mx-auto w-full max-w-7xl">
      <SettingsView />
    </div>
  );
}
