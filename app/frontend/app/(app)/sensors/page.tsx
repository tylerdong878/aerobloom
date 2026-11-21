import type { Metadata } from "next";

import { SensorsView } from "./sensors-view";

export const metadata: Metadata = {
  title: "Sensors",
};

export default function SensorsPage() {
  return (
    <div className="mx-auto w-full max-w-7xl">
      <SensorsView />
    </div>
  );
}
