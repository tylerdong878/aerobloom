"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import {
  SidebarGroup,
  SidebarGroupContent,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
  useSidebar,
} from "@/components/ui/sidebar";

import { isCurrent, type NavPage } from "./app-nav";

// From the shadcn dashboard-01 block. Also used for the secondary pages at the bottom.
export function NavMain({
  pages,
  ...props
}: { pages: NavPage[] } & React.ComponentProps<typeof SidebarGroup>) {
  const pathname = usePathname();
  const { isMobile, setOpenMobile } = useSidebar();

  return (
    <SidebarGroup {...props}>
      <SidebarGroupContent>
        <SidebarMenu>
          {pages.map((page) => (
            <SidebarMenuItem key={page.url}>
              <SidebarMenuButton
                tooltip={page.title}
                isActive={isCurrent(page.url, pathname)}
                // On a phone the sidebar is a sheet over the page; close it once a page is picked.
                render={<Link href={page.url} onClick={() => isMobile && setOpenMobile(false)} />}
              >
                <page.icon />
                <span>{page.title}</span>
              </SidebarMenuButton>
            </SidebarMenuItem>
          ))}
        </SidebarMenu>
      </SidebarGroupContent>
    </SidebarGroup>
  );
}
