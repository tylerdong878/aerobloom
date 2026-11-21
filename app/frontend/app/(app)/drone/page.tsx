import type { Metadata } from "next";

import { DroneView } from "./drone-view";

export const metadata: Metadata = {
  title: "Drone",
};

export default function DronePage() {
  return (
    <div className="mx-auto w-full max-w-7xl">
      <DroneView />
    </div>
  );
}
