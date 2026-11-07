import type { Metadata } from "next";

import { MissionView } from "./mission-view";

export const metadata: Metadata = { title: "Live mission" };

export default function MissionPage() {
  return <MissionView />;
}
