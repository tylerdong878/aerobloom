"use client";

import { CopyIcon, PlusIcon } from "lucide-react";
import { useState } from "react";

import { ago } from "@/app/dashboard/status";
import { messageOf, useFetch, useNow } from "@/app/dashboard/use-fetch";
import { useSession } from "@/components/session-provider";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Field, FieldError, FieldGroup, FieldLabel } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Skeleton } from "@/components/ui/skeleton";
import {
  type DevicePairing,
  type GardenDevice,
  type IssuedDevice,
  monitoringListDevices,
  monitoringPairDevice,
  monitoringRevokeDevice,
} from "@/lib/client";

type Kind = GardenDevice["kind"];

const KIND_NAME: Record<Kind, string> = { caretaker: "Caretaker", drone: "Drone ground station" };
// Where each kind of device reads its token
const WHERE_TOKEN_GOES: Record<Kind, React.ReactNode> = {
  caretaker: (
    <>
      Put it in the firmware&rsquo;s <code>monitoring/firmware/include/secrets.h</code> as{" "}
      <code>DEVICE_TOKEN</code>, then flash the ESP32.
    </>
  ),
  drone: (
    <>
      Export it on the ground station as <code>AEROBLOOM_DEVICE_TOKEN</code> before launching the drone
      stack.
    </>
  ),
};

/**
 * The Caretakers and drone ground stations that call the backend for this garden. Owners
 * pair them (getting a token, shown once), pair them again for a new token, or revoke one.
 */
export function DevicesCard() {
  const { garden } = useSession();
  const owner = garden.role === "owner";
  const now = useNow();
  const [version, setVersion] = useState(0);
  const devices = useFetch(() => monitoringListDevices({ path: { garden_id: garden.id } }), [garden.id, version]);
  const [pairing, setPairing] = useState(false);
  const [issued, setIssued] = useState<IssuedDevice | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  // The device whose token is about to be replaced or revoked, waiting on a second click
  const [confirming, setConfirming] = useState<{ id: string; action: "replace" | "revoke" } | null>(null);

  async function pair(body: DevicePairing) {
    setBusy(body.device_id);
    setError(null);
    try {
      const { data } = await monitoringPairDevice({ path: { garden_id: garden.id }, body });
      setIssued(data);
      setPairing(false);
      setVersion((current) => current + 1);
    } catch (pairError) {
      setError(messageOf(pairError));
    } finally {
      setBusy(null);
      setConfirming(null);
    }
  }

  async function revoke(device: GardenDevice) {
    setBusy(device.id);
    setError(null);
    try {
      await monitoringRevokeDevice({ path: { garden_id: garden.id, device_id: device.id } });
      if (issued?.id === device.id) setIssued(null);
      setVersion((current) => current + 1);
    } catch (revokeError) {
      setError(messageOf(revokeError));
    } finally {
      setBusy(null);
      setConfirming(null);
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Devices</CardTitle>
        <CardDescription>
          The Caretakers and the drone&rsquo;s ground station, each signing in with a token of its own.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        {issued && <IssuedToken device={issued} onDone={() => setIssued(null)} />}

        {!devices.data ? (
          devices.error ? (
            <p className="text-sm text-muted-foreground">{devices.error}</p>
          ) : (
            <Skeleton className="h-24" />
          )
        ) : devices.data.length === 0 ? (
          <p className="text-sm text-muted-foreground">
            {owner ? "No devices yet. Pair the Caretaker or the drone to get started." : "No devices yet."}
          </p>
        ) : (
          <ul className="flex flex-col divide-y">
            {devices.data.map((device) => (
              <li key={device.id} className="flex flex-wrap items-center gap-x-3 gap-y-2 py-2.5 first:pt-0">
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-medium">
                    {device.name ?? device.id}
                    {device.name && <span className="font-normal text-muted-foreground"> {device.id}</span>}
                  </p>
                  <p className="text-xs text-muted-foreground">
                    {KIND_NAME[device.kind]} ·{" "}
                    {device.last_seen_at && now > 0 ? `seen ${ago(device.last_seen_at, now)}` : "never seen"}
                  </p>
                </div>
                {device.simulated && <Badge variant="outline">Simulated</Badge>}
                {!device.paired && <Badge variant="destructive">Revoked</Badge>}
                {owner &&
                  (confirming?.id === device.id ? (
                    // Either one stops its current token working, and drops the drone mid-flight
                    <span className="flex w-full items-center gap-1">
                      <span className="mr-auto text-xs text-muted-foreground">Its current token stops working.</span>
                      <Button
                        variant="destructive"
                        size="sm"
                        disabled={busy !== null}
                        onClick={() => (confirming.action === "revoke" ? revoke(device) : pair(pairingOf(device)))}
                      >
                        {confirming.action === "revoke" ? "Revoke" : "New token"}
                      </Button>
                      <Button variant="ghost" size="sm" onClick={() => setConfirming(null)}>
                        Cancel
                      </Button>
                    </span>
                  ) : (
                    <span className="flex gap-1">
                      <Button
                        variant="ghost"
                        size="sm"
                        disabled={busy !== null}
                        onClick={() =>
                          device.paired
                            ? setConfirming({ id: device.id, action: "replace" })
                            : pair(pairingOf(device))
                        }
                      >
                        {device.paired ? "New token" : "Pair again"}
                      </Button>
                      {device.paired && (
                        <Button
                          variant="ghost"
                          size="sm"
                          disabled={busy !== null}
                          onClick={() => setConfirming({ id: device.id, action: "revoke" })}
                        >
                          Revoke
                        </Button>
                      )}
                    </span>
                  ))}
              </li>
            ))}
          </ul>
        )}

        {error && <FieldError>{error}</FieldError>}
        {owner &&
          (pairing ? (
            <PairForm busy={busy !== null} onPair={pair} onCancel={() => setPairing(false)} />
          ) : (
            <Button variant="outline" className="self-start" onClick={() => setPairing(true)}>
              <PlusIcon />
              Pair a device
            </Button>
          ))}
      </CardContent>
    </Card>
  );
}

function PairForm({
  busy,
  onPair,
  onCancel,
}: {
  busy: boolean;
  onPair: (pairing: DevicePairing) => void;
  onCancel: () => void;
}) {
  const [deviceId, setDeviceId] = useState("");
  const [name, setName] = useState("");
  const [kind, setKind] = useState<Kind>("caretaker");

  return (
    <form
      className="rounded-lg border p-3"
      onSubmit={(event) => {
        event.preventDefault();
        onPair({ device_id: deviceId.trim(), name: name.trim() || null, kind });
      }}
    >
      <FieldGroup className="gap-3">
        <Field>
          <FieldLabel htmlFor="device-kind">Kind</FieldLabel>
          <NativeSelect id="device-kind" value={kind} onChange={(event) => setKind(event.target.value as Kind)}>
            <NativeSelectOption value="caretaker">{KIND_NAME.caretaker}</NativeSelectOption>
            <NativeSelectOption value="drone">{KIND_NAME.drone}</NativeSelectOption>
          </NativeSelect>
        </Field>
        <Field>
          <FieldLabel htmlFor="device-id">Device ID</FieldLabel>
          <Input
            id="device-id"
            value={deviceId}
            onChange={(event) => setDeviceId(event.target.value)}
            placeholder={kind === "drone" ? "ground-station" : "caretaker-1"}
            maxLength={64}
            required
          />
        </Field>
        <Field>
          <FieldLabel htmlFor="device-name">Name (optional)</FieldLabel>
          <Input
            id="device-name"
            value={name}
            onChange={(event) => setName(event.target.value)}
            placeholder={kind === "drone" ? "Lab laptop" : "Tomato bed Caretaker"}
            maxLength={60}
          />
        </Field>
        <div className="flex gap-2">
          <Button type="submit" disabled={busy || !deviceId.trim()}>
            {busy ? "Pairing…" : "Pair"}
          </Button>
          <Button type="button" variant="outline" onClick={onCancel}>
            Cancel
          </Button>
        </div>
      </FieldGroup>
    </form>
  );
}

/** A new token, shown only this once, with where it goes. */
function IssuedToken({ device, onDone }: { device: IssuedDevice; onDone: () => void }) {
  const [copied, setCopied] = useState(false);

  async function copy() {
    try {
      await navigator.clipboard.writeText(device.token);
      setCopied(true);
    } catch {
      // Clipboard blocked (such as over plain http on a phone); the token can still be selected
    }
  }

  return (
    <Alert>
      <AlertTitle>Token for {device.name ?? device.id}</AlertTitle>
      <AlertDescription className="flex flex-col gap-2">
        <p>This is the only time it&rsquo;s shown. Any older token for this device has stopped working.</p>
        <div className="flex items-center gap-2">
          <code className="min-w-0 flex-1 truncate rounded bg-muted px-2 py-1 font-mono text-xs select-all">
            {device.token}
          </code>
          <Button variant="outline" size="sm" onClick={copy}>
            <CopyIcon />
            {copied ? "Copied" : "Copy"}
          </Button>
        </div>
        <p>{WHERE_TOKEN_GOES[device.kind]}</p>
        <Button variant="ghost" size="sm" className="self-start" onClick={onDone}>
          Done
        </Button>
      </AlertDescription>
    </Alert>
  );
}

/** Pairing an existing device again, which gives it a new token. */
function pairingOf(device: GardenDevice): DevicePairing {
  return { device_id: device.id, name: device.name, kind: device.kind };
}
