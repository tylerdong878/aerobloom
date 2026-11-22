"use client";

import { CheckIcon, XIcon } from "lucide-react";
import { useState } from "react";

import { messageOf, useFetch } from "@/app/dashboard/use-fetch";
import { useSession } from "@/components/session-provider";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Field, FieldDescription, FieldError, FieldGroup, FieldLabel } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Skeleton } from "@/components/ui/skeleton";
import { gardensUpdateGarden, processingModelStatus } from "@/lib/client";

import { DevicesCard } from "./devices-card";
import { MembersCard } from "./members-card";

/**
 * The garden's name and time zone, its members, its devices, and whether plant analysis
 * is ready. Only the owner changes them; members see them. Starts afresh for each garden.
 */
export function SettingsView() {
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <GardenCard />
      <ModelCard />
      <MembersCard />
      <DevicesCard />
    </div>
  );
}

function GardenCard() {
  const { garden, refreshGardens } = useSession();
  const owner = garden.role === "owner";
  const [name, setName] = useState(garden.name);
  const [timezone, setTimezone] = useState(garden.timezone);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [zones] = useState(() => timeZones(garden.timezone));
  const dirty = name.trim() !== garden.name || timezone !== garden.timezone;

  async function save(event: React.FormEvent) {
    event.preventDefault();
    setSaving(true);
    setError(null);
    try {
      await gardensUpdateGarden({ path: { garden_id: garden.id }, body: { name: name.trim(), timezone } });
      refreshGardens();
    } catch (saveError) {
      setError(messageOf(saveError));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Garden</CardTitle>
        <CardDescription>
          {owner
            ? "Schedules, and what counts as today, follow the garden’s time zone."
            : "Only the garden’s owner changes its name and time zone."}
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={save}>
          <FieldGroup>
            <Field>
              <FieldLabel htmlFor="garden-name">Name</FieldLabel>
              <Input
                id="garden-name"
                value={name}
                onChange={(event) => setName(event.target.value)}
                maxLength={60}
                required
                disabled={!owner}
              />
            </Field>
            <Field>
              <FieldLabel htmlFor="garden-timezone">Time zone</FieldLabel>
              <NativeSelect
                id="garden-timezone"
                value={timezone}
                onChange={(event) => setTimezone(event.target.value)}
                disabled={!owner}
              >
                {zones.map((zone) => (
                  <NativeSelectOption key={zone} value={zone}>
                    {zone.replaceAll("_", " ")}
                  </NativeSelectOption>
                ))}
              </NativeSelect>
              <FieldDescription>Watering times and inspection flights are in this zone.</FieldDescription>
            </Field>
            {error && <FieldError>{error}</FieldError>}
            {owner && (
              <div className="flex gap-2">
                <Button type="submit" disabled={saving || !dirty || !name.trim()}>
                  {saving ? "Saving…" : "Save"}
                </Button>
                {dirty && (
                  <Button
                    type="button"
                    variant="outline"
                    disabled={saving}
                    onClick={() => {
                      setName(garden.name);
                      setTimezone(garden.timezone);
                      setError(null);
                    }}
                  >
                    Discard
                  </Button>
                )}
              </div>
            )}
          </FieldGroup>
        </form>
      </CardContent>
    </Card>
  );
}

/** Whether SAM 3 can analyse the drone's photos yet, and how to get it there. */
function ModelCard() {
  const status = useFetch(() => processingModelStatus(), []);

  return (
    <Card>
      <CardHeader>
        <CardTitle>Plant analysis</CardTitle>
        <CardDescription>
          The backend finds plants in the drone&rsquo;s photos with SAM 3, then measures them for each
          bed&rsquo;s plant type.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3 text-sm">
        {status.error && !status.data && <p className="text-muted-foreground">{status.error}</p>}
        {!status.data && !status.error && <Skeleton className="h-24" />}
        {status.data && (
          <>
            <ul className="flex flex-col gap-2">
              <Check done={status.data.signed_in}>Signed in to Hugging Face, for the gated weights</Check>
              <Check done={status.data.downloaded}>Weights downloaded to the backend</Check>
              <Check done={status.data.loaded}>
                Loaded{status.data.loaded ? "" : ", which the first photo after a restart waits for"}
              </Check>
            </ul>
            <p className="text-muted-foreground">
              Running on{" "}
              <span className="font-medium text-foreground">
                {status.data.device === "cpu" ? "the CPU, tens of seconds a photo" : status.data.device.toUpperCase()}
              </span>
              .
            </p>
            {!status.data.signed_in && (
              <p className="text-muted-foreground">
                Accept the licence at huggingface.co/facebook/sam3, then run{" "}
                <code className="rounded bg-muted px-1 py-0.5 font-mono text-xs">uv run hf auth login</code> in
                app/backend.
              </p>
            )}
          </>
        )}
      </CardContent>
    </Card>
  );
}

function Check({ done, children }: { done: boolean; children: React.ReactNode }) {
  return (
    <li className="flex items-center gap-2">
      {done ? (
        <CheckIcon className="size-4 shrink-0 text-emerald-600 dark:text-emerald-400" aria-label="Done" />
      ) : (
        <XIcon className="size-4 shrink-0 text-muted-foreground" aria-label="Not yet" />
      )}
      {children}
    </li>
  );
}

/** Every IANA zone the browser knows, with the garden's own even if it doesn't. */
function timeZones(current: string) {
  const zones = Intl.supportedValuesOf("timeZone");
  return zones.includes(current) ? zones : [current, ...zones];
}
