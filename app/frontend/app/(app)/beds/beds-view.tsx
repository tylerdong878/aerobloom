"use client";

import { PlusIcon, SproutIcon } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { BedForm } from "@/app/dashboard/bed-form";
import { useFetch } from "@/app/dashboard/use-fetch";
import { useSession } from "@/components/session-provider";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Empty, EmptyContent, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from "@/components/ui/empty";
import { Skeleton } from "@/components/ui/skeleton";
import { gardenListBeds } from "@/lib/client";

import { readLastBed } from "./last-bed";

/** Beds opens straight on a bed (the last one looked at, or the first); its page switches between them. */
export function BedsView() {
  const router = useRouter();
  const { garden } = useSession();
  const beds = useFetch(() => gardenListBeds({ path: { garden_id: garden.id } }), [garden.id]);
  const [form, setForm] = useState({ open: false, key: 0 });

  const list = beds.data;
  useEffect(() => {
    if (!list?.length) return;
    const last = readLastBed(garden.id);
    const bed = list.find((candidate) => candidate.id === last) ?? list[0];
    router.replace(`/beds/${bed.id}`);
  }, [list, garden.id, router]);

  if (beds.error && !list) {
    return (
      <Alert variant="destructive">
        <AlertDescription>{beds.error}</AlertDescription>
      </Alert>
    );
  }
  if (!list || list.length > 0) return <Skeleton className="h-96 rounded-xl" />;

  return (
    <>
      <Empty className="border">
        <EmptyHeader>
          <EmptyMedia variant="icon">
            <SproutIcon />
          </EmptyMedia>
          <EmptyTitle>No beds yet</EmptyTitle>
          <EmptyDescription>Add the garden&rsquo;s first bed to start inspecting it.</EmptyDescription>
        </EmptyHeader>
        <EmptyContent>
          <Button onClick={() => setForm((current) => ({ open: true, key: current.key + 1 }))}>
            <PlusIcon />
            Add bed
          </Button>
        </EmptyContent>
      </Empty>
      {form.key > 0 && (
        <BedForm
          key={form.key}
          open={form.open}
          onOpenChange={(open) => setForm((current) => ({ ...current, open }))}
          bed={null}
          onSaved={(bed) => router.push(`/beds/${bed.id}`)}
          onDeleted={() => {}}
        />
      )}
    </>
  );
}
