import { AppSidebar } from "@/components/app-sidebar";
import { GardenScope } from "@/components/garden-scope";
import { SiteHeader } from "@/components/site-header";
import { SidebarInset, SidebarProvider } from "@/components/ui/sidebar";
import { TooltipProvider } from "@/components/ui/tooltip";

// Every page behind sign-in: the sidebar, the header, and the page under them.
// /login sits outside this group, so it has neither.
export default function AppLayout({ children }: LayoutProps<"/">) {
  return (
    <TooltipProvider>
      <SidebarProvider
        style={
          {
            "--sidebar-width": "calc(var(--spacing) * 64)",
            "--header-height": "calc(var(--spacing) * 12)",
          } as React.CSSProperties
        }
      >
        <AppSidebar variant="inset" />
        {/* min-w-0: a wide child, such as a row of photos, scrolls itself rather than the page */}
        <SidebarInset className="min-w-0">
          <SiteHeader />
          <div className="flex flex-1 flex-col p-4 lg:p-6">
            <GardenScope>{children}</GardenScope>
          </div>
        </SidebarInset>
      </SidebarProvider>
    </TooltipProvider>
  );
}
