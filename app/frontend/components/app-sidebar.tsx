"use client";

import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarHeader,
  SidebarRail,
} from "@/components/ui/sidebar";

import { MAIN_PAGES, SECONDARY_PAGES } from "./app-nav";
import { GardenSwitcher } from "./garden-switcher";
import { NavMain } from "./nav-main";
import { NavUser } from "./nav-user";

// From the shadcn dashboard-01 block. Collapses to icons on a laptop (Cmd/Ctrl+B) and
// becomes a sheet on a phone.
export function AppSidebar(props: React.ComponentProps<typeof Sidebar>) {
  return (
    <Sidebar collapsible="icon" {...props}>
      <SidebarHeader>
        <GardenSwitcher />
      </SidebarHeader>
      <SidebarContent>
        <NavMain pages={MAIN_PAGES} />
        <NavMain pages={SECONDARY_PAGES} className="mt-auto" />
      </SidebarContent>
      <SidebarFooter>
        <NavUser />
      </SidebarFooter>
      <SidebarRail />
    </Sidebar>
  );
}
