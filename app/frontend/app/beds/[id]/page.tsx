import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { BedView } from "./bed-view";

export async function generateMetadata(props: PageProps<"/beds/[id]">): Promise<Metadata> {
  const { id } = await props.params;
  return { title: `Bed ${id}` };
}

export default async function BedPage(props: PageProps<"/beds/[id]">) {
  const { id } = await props.params;
  const bedId = Number(id);
  if (!Number.isInteger(bedId) || bedId < 1) notFound();
  return <BedView id={bedId} />;
}
