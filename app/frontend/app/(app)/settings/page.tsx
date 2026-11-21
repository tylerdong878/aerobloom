import { Settings2Icon } from "lucide-react";
import type { Metadata } from "next";

import { ComingSoon } from "@/components/coming-soon";

export const metadata: Metadata = {
  title: "Settings",
};

export default function SettingsPage() {
  return (
    <ComingSoon icon={Settings2Icon} title="Settings">
      The garden’s name and time zone, its members, and its devices, with pairing for owners. Pair devices with issue_device_token.py in app/backend for now.
    </ComingSoon>
  );
}
