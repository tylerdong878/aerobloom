import { PlaneIcon } from "lucide-react";
import type { Metadata } from "next";

import { ComingSoon } from "@/components/coming-soon";

export const metadata: Metadata = {
  title: "Drone",
};

export default function DronePage() {
  return (
    <ComingSoon icon={PlaneIcon} title="Drone">
      The live camera, battery and height, and inspecting a bed from the drone. The live camera shows on Overview while the drone bridge is connected.
    </ComingSoon>
  );
}
