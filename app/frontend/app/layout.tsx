import type { Metadata, Viewport } from "next";
import { DM_Sans, JetBrains_Mono } from "next/font/google";

import { MobileTabBar } from "@/components/nav/mobile-tab-bar";
import { DemoBanner } from "@/components/nav/mode-switch";
import { TopNav } from "@/components/nav/top-nav";
import { LiveProvider } from "@/lib/socket";
import { cn } from "@/lib/utils";
import "./globals.css";

const dmSans = DM_Sans({ subsets: ["latin"], variable: "--font-dm-sans" });
const jetbrainsMono = JetBrains_Mono({
  subsets: ["latin"],
  weight: ["400", "500"],
  variable: "--font-jetbrains-mono",
});

export const metadata: Metadata = {
  title: { default: "AeroBloom", template: "%s · AeroBloom" },
  description: "Drone inspection and irrigation for community gardens",
};

export const viewport: Viewport = {
  themeColor: "#fbfaf5",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang="en"
      className={cn("h-full antialiased", dmSans.variable, jetbrainsMono.variable)}
    >
      <body className="flex min-h-full flex-col bg-bg font-sans text-ink">
        <LiveProvider>
          <TopNav />
          <DemoBanner />
          <div className="flex flex-1 flex-col pb-24 md:pb-0">{children}</div>
          <MobileTabBar />
        </LiveProvider>
      </body>
    </html>
  );
}
