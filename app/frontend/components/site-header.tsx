"use client";

import { ChevronRightIcon } from "lucide-react";
import { usePathname } from "next/navigation";

import { Separator } from "@/components/ui/separator";
import { SidebarTrigger } from "@/components/ui/sidebar";
import { useCrumb } from "@/lib/page-crumb";
import { cn } from "@/lib/utils";

import { currentTitle } from "./app-nav";
import { ThemeToggle } from "./theme-toggle";

// From the shadcn dashboard-01 block: the sidebar toggle and the page's title, followed
// by what the page is showing within it, such as which bed.
export function SiteHeader() {
  const title = currentTitle(usePathname());
  const crumb = useCrumb();

  return (
    <header className="flex h-(--header-height) shrink-0 items-center gap-2 border-b transition-[width,height] ease-linear group-has-data-[collapsible=icon]/sidebar-wrapper:h-(--header-height)">
      <div className="flex w-full items-center gap-1 px-4 lg:gap-2 lg:px-6">
        <SidebarTrigger className="-ml-1" />
        <Separator orientation="vertical" className="mx-2 h-4 data-vertical:self-auto" />
        <h1 className="flex min-w-0 items-center gap-1.5 text-base font-medium">
          <span className={cn(crumb && "text-muted-foreground")}>{title}</span>
          {crumb && (
            <>
              <ChevronRightIcon className="size-4 shrink-0 text-muted-foreground" aria-hidden />
              <span className="truncate">{crumb}</span>
            </>
          )}
        </h1>
        <div className="ml-auto">
          <ThemeToggle />
        </div>
      </div>
    </header>
  );
}
