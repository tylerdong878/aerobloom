"use client";

import { ChevronsUpDownIcon, PlusIcon } from "lucide-react";

import { bedStatus, statusLook } from "@/app/dashboard/status";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import type { BedSnapshot } from "@/lib/client";
import { cn } from "@/lib/utils";

/** The bed's name, as a menu of the garden's beds to switch to, and adding one. */
export function BedPicker({
  bed,
  beds,
  onPick,
  onAdd,
}: {
  bed: BedSnapshot;
  beds: BedSnapshot[];
  onPick: (id: number) => void;
  onAdd: () => void;
}) {
  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        render={<Button variant="ghost" className="-ml-2 h-auto gap-2 px-2 py-1 text-left" />}
        aria-label={`${bed.plant_name}, bed ${bed.id}. Switch bed`}
      >
        <span className="text-xl font-semibold">{bed.plant_name}</span>
        <span className="text-sm font-normal text-muted-foreground">Bed {bed.id}</span>
        <ChevronsUpDownIcon className="size-4 text-muted-foreground" />
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className="min-w-64">
        <DropdownMenuGroup>
          <DropdownMenuLabel>Beds</DropdownMenuLabel>
          <DropdownMenuRadioGroup value={String(bed.id)} onValueChange={(value: string) => onPick(Number(value))}>
            {beds.map((option) => {
              const look = statusLook(bedStatus(option));
              return (
                <DropdownMenuRadioItem key={option.id} value={String(option.id)} closeOnClick>
                  <span className={cn("size-2 shrink-0 rounded-full", look.dot)} title={look.label} />
                  <span className="truncate">{option.plant_name}</span>
                  <span className="ml-auto pl-3 text-xs text-muted-foreground tabular-nums">
                    {option.moisture_pct === null ? `Bed ${option.id}` : `${Math.round(option.moisture_pct)}% · Bed ${option.id}`}
                  </span>
                </DropdownMenuRadioItem>
              );
            })}
          </DropdownMenuRadioGroup>
        </DropdownMenuGroup>
        <DropdownMenuSeparator />
        <DropdownMenuItem onClick={onAdd}>
          <PlusIcon />
          Add bed
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
