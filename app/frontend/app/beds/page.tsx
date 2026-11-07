import type { Metadata } from "next";

import { BedsView } from "./beds-view";

export const metadata: Metadata = { title: "Beds" };

export default function BedsPage() {
  return <BedsView />;
}
