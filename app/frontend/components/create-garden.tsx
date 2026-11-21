"use client";

import { SproutIcon } from "lucide-react";
import { useState } from "react";

import { messageOf } from "@/app/dashboard/use-fetch";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Field, FieldDescription, FieldError, FieldGroup, FieldLabel } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { type Garden, gardensCreateGarden } from "@/lib/client";

/** Start a garden: shown to someone with none yet, or when they ask for another. */
export function CreateGarden({
  email,
  onCreated,
  onCancel,
  onSignOut,
}: {
  email: string | null;
  onCreated: (garden: Garden) => void;
  /** Absent for a first garden, which there's no going back from. */
  onCancel?: () => void;
  onSignOut: () => void;
}) {
  const [name, setName] = useState("");
  // The browser's zone is almost always the garden's.
  const [timezone, setTimezone] = useState(() => Intl.DateTimeFormat().resolvedOptions().timeZone);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function create(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const { data } = await gardensCreateGarden({ body: { name: name.trim(), timezone: timezone.trim() } });
      onCreated(data);
    } catch (createError) {
      setError(messageOf(createError));
      setBusy(false);
    }
  }

  return (
    <div className="flex min-h-svh flex-col items-center justify-center gap-6 bg-muted p-6 md:p-10">
      <div className="flex w-full max-w-sm flex-col gap-6">
        <span className="flex items-center gap-2 self-center font-medium">
          <span className="flex size-6 items-center justify-center rounded-md bg-primary text-primary-foreground">
            <SproutIcon className="size-4" />
          </span>
          AeroBloom
        </span>
        <Card>
          <CardHeader className="text-center">
            <CardTitle className="text-xl">{onCancel ? "New garden" : "Start your garden"}</CardTitle>
            <CardDescription>
              You&apos;ll be its owner. Beds, sensors and the drone all belong to a garden.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={create}>
              <FieldGroup>
                <Field>
                  <FieldLabel htmlFor="garden-name">Name</FieldLabel>
                  <Input
                    id="garden-name"
                    value={name}
                    onChange={(event) => setName(event.target.value)}
                    placeholder="Community plot"
                    maxLength={60}
                    required
                  />
                </Field>
                <Field>
                  <FieldLabel htmlFor="garden-timezone">Time zone</FieldLabel>
                  <Input
                    id="garden-timezone"
                    value={timezone}
                    onChange={(event) => setTimezone(event.target.value)}
                    required
                  />
                  <FieldDescription>Watering and flight times follow it.</FieldDescription>
                </Field>
                {error && <FieldError>{error}</FieldError>}
                <Field>
                  <Button type="submit" disabled={busy || !name.trim()}>
                    {busy ? "Creating…" : "Create garden"}
                  </Button>
                  {onCancel && (
                    <Button type="button" variant="ghost" onClick={onCancel}>
                      Cancel
                    </Button>
                  )}
                </Field>
              </FieldGroup>
            </form>
          </CardContent>
        </Card>
        <FieldDescription className="text-center">
          {email && <>Signed in as {email}. </>}
          <button type="button" className="underline underline-offset-4" onClick={onSignOut}>
            Sign out
          </button>
        </FieldDescription>
      </div>
    </div>
  );
}
