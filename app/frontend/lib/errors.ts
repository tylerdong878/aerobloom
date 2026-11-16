/** offline: backend unreachable. missing: the backend doesn't provide this yet. */
export type ErrorKind = "offline" | "missing" | "failed";

export class ApiError extends Error {
  constructor(
    message: string,
    readonly kind: ErrorKind,
    /** The HTTP status, when the backend answered. */
    readonly status?: number,
  ) {
    super(message);
  }
}

export const errorKind = (error: unknown): ErrorKind => (error instanceof ApiError ? error.kind : "failed");
