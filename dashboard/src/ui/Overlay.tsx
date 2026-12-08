import React, { useRef } from "react";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import { X } from "lucide-react";
import { Button } from "./Button";

export interface DialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description?: string;
  onBeforeClose?: () => boolean;
  children: React.ReactNode;
  maxWidthClass?: string;
}

export function Dialog({
  open, onOpenChange, title, description, onBeforeClose, children, maxWidthClass = "max-w-[520px]",
}: DialogProps) {
  return (
    <Overlay open={open} title={title} description={description} className={`pg-dialog ${maxWidthClass}`}
      onOpenChange={(next) => {
        if (next || !onBeforeClose || onBeforeClose()) onOpenChange(next);
      }}>
      {children}
    </Overlay>
  );
}

export interface DrawerProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  subtitle?: string;
  children: React.ReactNode;
}

export function Drawer({ open, onOpenChange, title, subtitle, children }: DrawerProps) {
  return (
    <Overlay open={open} onOpenChange={onOpenChange} title={title} description={subtitle} className="pg-drawer" drawer>
      {children}
    </Overlay>
  );
}

function Overlay({ open, onOpenChange, title, description, className, children, drawer = false }: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description?: string;
  className: string;
  children: React.ReactNode;
  drawer?: boolean;
}) {
  const opener = useRef<HTMLElement | null>(null);
  return (
    <DialogPrimitive.Root open={open} onOpenChange={onOpenChange}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className="pg-overlay-backdrop" />
        <DialogPrimitive.Content className={`pg-overlay-panel ${className}`}
          onOpenAutoFocus={(event) => {
            opener.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
            const scope = event.currentTarget as HTMLElement | null;
            const target = scope?.querySelector<HTMLElement>("input:not([disabled]), button:not([disabled],[data-overlay-close])");
            if (target) {
              event.preventDefault();
              target.focus();
            }
          }}
          onCloseAutoFocus={(event) => {
            if (opener.current?.isConnected) {
              event.preventDefault();
              opener.current.focus({ preventScroll: true });
            }
          }}>
          <header className="pg-overlay-header">
            <div className="min-w-0">
              <DialogPrimitive.Title className="pg-headline-sm break-words">{title}</DialogPrimitive.Title>
              <DialogPrimitive.Description className={description ? "pg-body-sm pg-muted mt-1" : "sr-only"}>
                {description || title}
              </DialogPrimitive.Description>
            </div>
            <DialogPrimitive.Close asChild>
              <Button variant="ghost" size="compact" className="pg-icon-button shrink-0"
                aria-label={drawer ? "Close drawer" : "Close dialog"} data-overlay-close>
                <X size={20} strokeWidth={1.5} aria-hidden="true" />
              </Button>
            </DialogPrimitive.Close>
          </header>
          {children}
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}
