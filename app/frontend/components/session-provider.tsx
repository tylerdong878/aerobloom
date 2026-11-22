"use client";

import type { Session } from "@supabase/supabase-js";
import { usePathname, useRouter } from "next/navigation";
import { createContext, useContext, useEffect, useState } from "react";

import { messageOf } from "@/app/dashboard/use-fetch";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { type Garden, gardensListGardens } from "@/lib/client";
import { supabase } from "@/lib/supabase";

import { CreateGarden } from "./create-garden";

// The garden picked last, so the dashboard opens on it next time
const GARDEN_KEY = "aerobloom-garden";

type SessionContext = {
  session: Session;
  gardens: Garden[];
  /** The garden every page shows. */
  garden: Garden;
  chooseGarden: (id: number) => void;
  /** Shows the new-garden form in place of the page. */
  newGarden: () => void;
  /** Loads the gardens again, such as after renaming or leaving one. */
  refreshGardens: () => void;
  signOut: () => Promise<void>;
};

const Context = createContext<SessionContext | null>(null);

/** The signed-in user and their garden. Only for pages behind sign-in (all but /login). */
export function useSession(): SessionContext {
  const value = useContext(Context);
  if (!value) throw new Error("useSession is only available behind sign-in");
  return value;
}

/**
 * Keeps every page but /login behind sign-in, and picks the garden they show. Someone
 * signed in with no garden yet gets the form to start one.
 */
export function SessionProvider({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const onLogin = usePathname() === "/login";
  // undefined until Supabase has read the saved session
  const [session, setSession] = useState<Session | null | undefined>(undefined);
  const [loaded, setLoaded] = useState<{ userId: string; gardens: Garden[] } | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [chosenId, setChosenId] = useState<number | null>(readSavedGarden);
  const [creating, setCreating] = useState(false);

  useEffect(() => {
    // Fires right away with the saved session, then on every sign-in, sign-out and refresh.
    const { data } = supabase().auth.onAuthStateChange((_event, next) => setSession(next));
    return () => data.subscription.unsubscribe();
  }, []);

  useEffect(() => {
    if (session === undefined) return;
    if (session === null && !onLogin) router.replace("/login");
    if (session !== null && onLogin) router.replace("/");
  }, [session, onLogin, router]);

  const userId = session?.user.id;
  useEffect(() => {
    if (!userId) return;
    let cancelled = false;
    gardensListGardens().then(
      ({ data: gardens }) => {
        if (cancelled) return;
        setLoaded({ userId, gardens });
        setLoadError(null);
      },
      (error: unknown) => !cancelled && setLoadError(messageOf(error)),
    );
    return () => {
      cancelled = true;
    };
  }, [userId, attempt]);

  function chooseGarden(id: number) {
    setChosenId(id);
    setCreating(false);
    try {
      localStorage.setItem(GARDEN_KEY, String(id));
    } catch {
      // Private windows can refuse storage; the choice just won't be remembered.
    }
  }

  if (onLogin) return session === null ? children : <Loading />;
  if (!session) return <Loading />;

  const gardens = loaded?.userId === session.user.id ? loaded.gardens : null;
  if (gardens === null) {
    return loadError ? (
      <Centered>
        <p className="text-muted-foreground">{loadError}</p>
        <Button variant="outline" onClick={() => setAttempt((current) => current + 1)}>
          Try again
        </Button>
      </Centered>
    ) : (
      <Loading />
    );
  }

  const signOut = async () => {
    await supabase().auth.signOut();
  };

  if (gardens.length === 0 || creating) {
    return (
      <CreateGarden
        email={session.user.email ?? null}
        onCreated={(garden) => {
          setLoaded({ userId: session.user.id, gardens: [...gardens, garden] });
          chooseGarden(garden.id);
        }}
        onCancel={gardens.length > 0 ? () => setCreating(false) : undefined}
        onSignOut={signOut}
      />
    );
  }

  const garden = gardens.find((candidate) => candidate.id === chosenId) ?? gardens[0];
  return (
    <Context.Provider
      value={{
        session,
        gardens,
        garden,
        chooseGarden,
        newGarden: () => setCreating(true),
        // The current gardens stay up while they reload, so the page doesn't flash
        refreshGardens: () => setAttempt((current) => current + 1),
        signOut,
      }}
    >
      {children}
    </Context.Provider>
  );
}

function readSavedGarden(): number | null {
  if (typeof window === "undefined") return null;
  try {
    const saved = Number(localStorage.getItem(GARDEN_KEY));
    return Number.isInteger(saved) && saved > 0 ? saved : null;
  } catch {
    return null; // storage is blocked
  }
}

function Centered({ children }: { children: React.ReactNode }) {
  return <div className="flex min-h-svh flex-col items-center justify-center gap-3 p-6">{children}</div>;
}

function Loading() {
  return (
    <Centered>
      <Spinner className="size-6 text-muted-foreground" />
    </Centered>
  );
}
