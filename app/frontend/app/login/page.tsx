import type { Metadata } from "next";
import { SproutIcon } from "lucide-react";

import { LoginForm } from "@/components/login-form";

export const metadata: Metadata = {
  title: "Sign in",
};

// From the shadcn login-03 block
export default function LoginPage() {
  return (
    <div className="flex min-h-svh flex-col items-center justify-center gap-6 bg-muted p-6 md:p-10">
      <div className="flex w-full max-w-sm flex-col gap-6">
        <span className="flex items-center gap-2 self-center font-medium">
          <span className="flex size-6 items-center justify-center rounded-md bg-primary text-primary-foreground">
            <SproutIcon className="size-4" />
          </span>
          AeroBloom
        </span>
        <LoginForm />
      </div>
    </div>
  );
}
