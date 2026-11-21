"use client";

import { ChevronsUpDownIcon, PlusIcon, SproutIcon } from "lucide-react";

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
import {
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
  useSidebar,
} from "@/components/ui/sidebar";

import { useSession } from "./session-provider";

/** The top of the sidebar: the garden every page shows, with switching and starting one. */
export function GardenSwitcher() {
  const { gardens, garden, chooseGarden, newGarden } = useSession();
  const { isMobile } = useSidebar();

  return (
    <SidebarMenu>
      <SidebarMenuItem>
        <DropdownMenu>
          <DropdownMenuTrigger
            render={<SidebarMenuButton size="lg" className="aria-expanded:bg-muted" />}
          >
            <span className="flex aspect-square size-8 items-center justify-center rounded-lg bg-primary text-primary-foreground">
              <SproutIcon className="size-4" />
            </span>
            <span className="grid flex-1 text-left text-sm leading-tight">
              <span className="truncate font-semibold">{garden.name}</span>
              <span className="truncate text-xs text-muted-foreground">
                AeroBloom · {garden.role}
              </span>
            </span>
            <ChevronsUpDownIcon className="ml-auto size-4" />
          </DropdownMenuTrigger>
          <DropdownMenuContent
            className="min-w-56"
            side={isMobile ? "bottom" : "right"}
            align="start"
            sideOffset={4}
          >
            <DropdownMenuGroup>
              <DropdownMenuLabel>Gardens</DropdownMenuLabel>
              <DropdownMenuRadioGroup
                value={String(garden.id)}
                onValueChange={(value: string) => chooseGarden(Number(value))}
              >
                {gardens.map((option) => (
                  <DropdownMenuRadioItem key={option.id} value={String(option.id)} closeOnClick>
                    <span className="truncate">{option.name}</span>
                    {option.role === "member" && (
                      <span className="text-xs text-muted-foreground">member</span>
                    )}
                  </DropdownMenuRadioItem>
                ))}
              </DropdownMenuRadioGroup>
            </DropdownMenuGroup>
            <DropdownMenuSeparator />
            <DropdownMenuItem onClick={newGarden}>
              <PlusIcon />
              New garden
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </SidebarMenuItem>
    </SidebarMenu>
  );
}
