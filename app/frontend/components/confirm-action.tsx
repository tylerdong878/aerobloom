"use client";

import { useState, type ReactNode } from "react";

import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";

type ButtonProps = React.ComponentProps<typeof Button>;

/** A button that asks before doing something hard to undo, and disables while it runs. */
export function ConfirmAction({
  children,
  title,
  description,
  confirmLabel,
  pendingLabel = "Sending…",
  onConfirm,
  variant = "default",
  confirmVariant,
  size = "touch",
  className,
  disabled,
}: {
  children: ReactNode;
  title: string;
  description: ReactNode;
  confirmLabel: string;
  pendingLabel?: string;
  onConfirm: () => Promise<unknown>;
  variant?: ButtonProps["variant"];
  confirmVariant?: ButtonProps["variant"];
  size?: ButtonProps["size"];
  className?: string;
  disabled?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function confirm() {
    setPending(true);
    setError(null);
    try {
      await onConfirm();
      setOpen(false);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setPending(false);
    }
  }

  return (
    <AlertDialog
      open={open}
      onOpenChange={(next) => {
        if (pending) return;
        setOpen(next);
        if (next) setError(null);
      }}
    >
      <AlertDialogTrigger
        render={<Button variant={variant} size={size} className={className} disabled={disabled || pending} />}
      >
        {children}
      </AlertDialogTrigger>
      <AlertDialogContent className="gap-5 p-5 sm:max-w-md">
        <AlertDialogHeader>
          <AlertDialogTitle className="text-lg font-bold">{title}</AlertDialogTitle>
          <AlertDialogDescription className="text-sm text-ink-muted">{description}</AlertDialogDescription>
        </AlertDialogHeader>
        {error && (
          <p role="alert" className="rounded-lg bg-alert-soft px-3 py-2 text-sm text-alert-text">
            {error}
          </p>
        )}
        <AlertDialogFooter className="-mx-5 -mb-5 bg-bg p-4">
          <AlertDialogCancel size="touch" disabled={pending}>
            Cancel
          </AlertDialogCancel>
          <Button variant={confirmVariant ?? variant} size="touch" disabled={pending} onClick={confirm}>
            {pending ? pendingLabel : confirmLabel}
          </Button>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}
