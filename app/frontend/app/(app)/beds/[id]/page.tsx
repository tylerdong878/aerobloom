import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { BedView } from "./bed-view";
import { isBedRange } from "./time";

export const metadata: Metadata = {
  title: "Bed",
};

export default async function BedPage({ params, searchParams }: PageProps<"/beds/[id]">) {
  const id = Number((await params).id);
  if (!Number.isInteger(id) || id <= 0) notFound();
  // ?range= keeps the range when switching beds, and in shared links
  const { range } = await searchParams;
  return (
    <div className="mx-auto w-full max-w-7xl">
      <BedView bedId={id} initialRange={isBedRange(range) ? range : "30d"} />
    </div>
  );
}
