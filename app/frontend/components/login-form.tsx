"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Field, FieldDescription, FieldError, FieldGroup, FieldLabel } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { supabase } from "@/lib/supabase";
import { cn } from "@/lib/utils";

/**
 * Sign in, or create an account, with email and password through Supabase Auth.
 * The session provider takes over once signed in and opens the dashboard.
 */
export function LoginForm({ className, ...props }: React.ComponentProps<"div">) {
  const [mode, setMode] = useState<"sign-in" | "sign-up">("sign-in");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // Set when the project asks new accounts to confirm their email first
  const [confirmEmail, setConfirmEmail] = useState(false);
  const signingUp = mode === "sign-up";

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    const auth = supabase().auth;
    try {
      if (signingUp) {
        const { data, error } = await auth.signUp({
          email,
          password,
          options: { data: { full_name: name.trim() || undefined } },
        });
        if (error) throw error;
        if (!data.session) setConfirmEmail(true);
      } else {
        const { error } = await auth.signInWithPassword({ email, password });
        if (error) throw error;
      }
    } catch (authError) {
      setError(authError instanceof Error ? authError.message : String(authError));
    } finally {
      setBusy(false);
    }
  }

  function switchMode() {
    setMode(signingUp ? "sign-in" : "sign-up");
    setError(null);
    setConfirmEmail(false);
  }

  return (
    <div className={cn("flex flex-col gap-6", className)} {...props}>
      <Card>
        <CardHeader className="text-center">
          <CardTitle className="text-xl">{signingUp ? "Create an account" : "Welcome back"}</CardTitle>
          <CardDescription>
            {signingUp ? "Then start a garden, or ask its owner to add you." : "Sign in to your garden dashboard"}
          </CardDescription>
        </CardHeader>
        <CardContent>
          {confirmEmail ? (
            <FieldDescription className="text-center">
              Check {email} for a link to confirm your account, then sign in.{" "}
              <button type="button" className="underline underline-offset-4" onClick={switchMode}>
                Back to sign in
              </button>
            </FieldDescription>
          ) : (
            <form onSubmit={submit}>
              <FieldGroup>
                {signingUp && (
                  <Field>
                    <FieldLabel htmlFor="name">Name</FieldLabel>
                    <Input
                      id="name"
                      autoComplete="name"
                      value={name}
                      onChange={(event) => setName(event.target.value)}
                    />
                  </Field>
                )}
                <Field>
                  <FieldLabel htmlFor="email">Email</FieldLabel>
                  <Input
                    id="email"
                    type="email"
                    autoComplete="email"
                    placeholder="m@example.com"
                    value={email}
                    onChange={(event) => setEmail(event.target.value)}
                    required
                  />
                </Field>
                <Field>
                  <FieldLabel htmlFor="password">Password</FieldLabel>
                  <Input
                    id="password"
                    type="password"
                    autoComplete={signingUp ? "new-password" : "current-password"}
                    minLength={signingUp ? 6 : undefined}
                    value={password}
                    onChange={(event) => setPassword(event.target.value)}
                    required
                  />
                </Field>
                {error && <FieldError>{error}</FieldError>}
                <Field>
                  <Button type="submit" disabled={busy}>
                    {busy ? "One moment…" : signingUp ? "Create account" : "Sign in"}
                  </Button>
                  <FieldDescription className="text-center">
                    {signingUp ? "Already have an account? " : "Don't have an account? "}
                    <button type="button" className="underline underline-offset-4" onClick={switchMode}>
                      {signingUp ? "Sign in" : "Sign up"}
                    </button>
                  </FieldDescription>
                </Field>
              </FieldGroup>
            </form>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
