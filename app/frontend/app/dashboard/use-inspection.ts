"use client";

import { useState } from "react";

import { messageOf } from "./use-fetch";

export type Inspecting = {
  /** The bed a photo is being analysed for, with the error if it failed. */
  upload: { bedId: number; error: string | null } | null;
  /** Whether a photo is with SAM 3 right now. */
  busy: boolean;
  /** Inspects the bed with whatever take sends, such as the drone camera's current frame. */
  inspect: (bedId: number, take: (bedId: number) => Promise<unknown>) => Promise<void>;
};

/** Sending a photo of a bed through SAM 3, then calling onDone so the page reloads. */
export function useInspection(onDone: () => void): Inspecting {
  const [upload, setUpload] = useState<Inspecting["upload"]>(null);

  async function inspect(bedId: number, take: (bedId: number) => Promise<unknown>) {
    setUpload({ bedId, error: null });
    try {
      await take(bedId);
      setUpload(null);
      onDone();
    } catch (error) {
      setUpload({ bedId, error: messageOf(error) });
    }
  }

  return { upload, busy: upload !== null && upload.error === null, inspect };
}
