"use client";

import { UserPlusIcon } from "lucide-react";
import { useState } from "react";

import { messageOf, useFetch } from "@/app/dashboard/use-fetch";
import { useSession } from "@/components/session-provider";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { FieldError } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import {
  gardensAddMember,
  gardensChangeRole,
  gardensListMembers,
  gardensRemoveMember,
  type Member,
} from "@/lib/client";

/** Who's in the garden. Owners add people by email and change roles; anyone can leave. */
export function MembersCard() {
  const { garden, refreshGardens } = useSession();
  const owner = garden.role === "owner";
  const [version, setVersion] = useState(0);
  const members = useFetch(() => gardensListMembers({ path: { garden_id: garden.id } }), [garden.id, version]);
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState<string | null>(null); // what's being changed
  const [error, setError] = useState<string | null>(null);
  const [confirming, setConfirming] = useState<string | null>(null); // whose removal

  async function run(key: string, change: () => Promise<unknown>) {
    setBusy(key);
    setError(null);
    try {
      await change();
      setVersion((current) => current + 1);
      return true;
    } catch (changeError) {
      setError(messageOf(changeError));
      return false;
    } finally {
      setBusy(null);
      setConfirming(null);
    }
  }

  async function add(event: React.FormEvent) {
    event.preventDefault();
    const added = await run("add", () =>
      gardensAddMember({ path: { garden_id: garden.id }, body: { email: email.trim() } }),
    );
    if (added) setEmail("");
  }

  async function remove(member: Member) {
    const removed = await run(member.user_id, () =>
      gardensRemoveMember({ path: { garden_id: garden.id, user_id: member.user_id } }),
    );
    // Leaving takes the garden off your list, and its role decides what you can change
    if (removed && member.you) refreshGardens();
  }

  async function toggleRole(member: Member) {
    const changed = await run(member.user_id, () =>
      gardensChangeRole({
        path: { garden_id: garden.id, user_id: member.user_id },
        body: { role: member.role === "owner" ? "member" : "owner" },
      }),
    );
    if (changed && member.you) refreshGardens();
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Members</CardTitle>
        <CardDescription>
          Everyone here sees the garden and can water and inspect beds. Owners also change schedules, pair
          devices and manage members.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        {!members.data ? (
          members.error ? (
            <p className="text-sm text-muted-foreground">{members.error}</p>
          ) : (
            <Skeleton className="h-24" />
          )
        ) : (
          <ul className="flex flex-col divide-y">
            {members.data.map((member) => {
              const label = member.name ?? member.email ?? "Someone";
              const canRemove = owner || member.you;
              return (
                <li key={member.user_id} className="flex flex-wrap items-center gap-x-3 gap-y-2 py-2.5 first:pt-0">
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm font-medium">
                      {label}
                      {member.you && <span className="font-normal text-muted-foreground"> (you)</span>}
                    </p>
                    {member.email && member.email !== label && (
                      <p className="truncate text-xs text-muted-foreground">{member.email}</p>
                    )}
                  </div>
                  <Badge variant={member.role === "owner" ? "default" : "secondary"}>
                    {member.role === "owner" ? "Owner" : "Member"}
                  </Badge>
                  {owner && (
                    <Button
                      variant="ghost"
                      size="sm"
                      disabled={busy !== null}
                      onClick={() => toggleRole(member)}
                    >
                      {member.role === "owner" ? "Make member" : "Make owner"}
                    </Button>
                  )}
                  {canRemove &&
                    (confirming === member.user_id ? (
                      <span className="flex gap-1">
                        <Button
                          variant="destructive"
                          size="sm"
                          disabled={busy !== null}
                          onClick={() => remove(member)}
                        >
                          {member.you ? "Leave garden" : "Remove"}
                        </Button>
                        <Button variant="ghost" size="sm" onClick={() => setConfirming(null)}>
                          Cancel
                        </Button>
                      </span>
                    ) : (
                      <Button
                        variant="ghost"
                        size="sm"
                        disabled={busy !== null}
                        onClick={() => setConfirming(member.user_id)}
                      >
                        {member.you ? "Leave" : "Remove"}
                      </Button>
                    ))}
                </li>
              );
            })}
          </ul>
        )}
        {error && <FieldError>{error}</FieldError>}
        {owner && (
          <form onSubmit={add} className="flex gap-2">
            <Input
              type="email"
              aria-label="Email of the person to add"
              placeholder="Their email, once they've signed up"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              required
            />
            <Button type="submit" variant="outline" disabled={busy !== null || !email.trim()}>
              <UserPlusIcon />
              {busy === "add" ? "Adding…" : "Add"}
            </Button>
          </form>
        )}
      </CardContent>
    </Card>
  );
}
