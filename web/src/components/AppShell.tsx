import { useQueryClient } from "@tanstack/react-query";
import { AnimatePresence, motion } from "motion/react";
import { useEffect, useRef, useState } from "react";
import { Outlet, useNavigate } from "react-router-dom";

import type { Theme } from "../api/types";
import { useLogout, useSetTheme } from "../auth/useAuth";
import { useMe } from "../auth/useMe";
import { useMotion } from "../motion/useMotion";
import { Button } from "./Button";

const THEMES: { value: Theme; label: string }[] = [
  { value: "system", label: "Sistema" },
  { value: "light", label: "Claro" },
  { value: "dark", label: "Escuro" },
];

export function AppShell() {
  const me = useMe();
  const logout = useLogout();
  const setTheme = useSetTheme();
  const navigate = useNavigate();
  const client = useQueryClient();
  const { transition, distance } = useMotion();
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const opener = useRef<HTMLButtonElement>(null);

  const close = () => {
    setOpen(false);
    opener.current?.focus();
  };

  // Escape or a click elsewhere closes the panel.
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOpen(false);
        opener.current?.focus();
      }
    };
    const onPointer = (e: PointerEvent) => {
      if (box.current && !box.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("keydown", onKey);
    document.addEventListener("pointerdown", onPointer);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("pointerdown", onPointer);
    };
  }, [open]);

  function leave() {
    logout.mutate(undefined, {
      onSuccess: () => {
        client.clear();
        navigate("/login", { replace: true });
      },
    });
  }

  return (
    <div className="min-h-dvh">
      <header className="sticky top-0 z-10 flex items-center justify-between bg-surface/90 px-4 py-3 backdrop-blur">
        <span className="text-[length:var(--type-title-lg)] font-bold lowercase tracking-tight">
          velkgram
        </span>
        <div className="relative" ref={box}>
          <Button
            ref={opener}
            variant="tonal"
            aria-expanded={open}
            aria-controls="account-panel"
            onClick={() => setOpen((v) => !v)}
          >
            {me.data?.user.username}
          </Button>
          <AnimatePresence>
            {open ? (
              <motion.div
                id="account-panel"
                className="absolute right-0 mt-2 grid min-w-48 gap-1 rounded-[var(--shape-lg)] bg-surface-container-high p-2 shadow-lg"
                initial={{ opacity: 0, y: distance(-8), scale: distance(0.96) || 1 }}
                animate={{ opacity: 1, y: 0, scale: 1 }}
                exit={{ opacity: 0, y: distance(-8), scale: distance(0.96) || 1 }}
                transition={{
                  y: transition("spatial", "default"),
                  scale: transition("spatial", "default"),
                  opacity: transition("effects", "default"),
                }}
              >
                <p className="px-3 pt-1 text-[length:var(--type-label-md)] text-on-surface-variant">Tema</p>
                {THEMES.map((t) => (
                  <button
                    key={t.value}
                    type="button"
                    aria-pressed={me.data?.theme === t.value}
                    className="min-h-12 rounded-[var(--shape-sm)] px-3 text-left aria-pressed:bg-primary-container aria-pressed:text-on-primary-container"
                    onClick={() => {
                      setTheme.mutate(t.value);
                      close();
                    }}
                  >
                    {t.label}
                  </button>
                ))}
                <button type="button" className="min-h-12 rounded-[var(--shape-sm)] px-3 text-left" onClick={leave}>
                  Sair
                </button>
              </motion.div>
            ) : null}
          </AnimatePresence>
        </div>
      </header>
      <Outlet />
    </div>
  );
}
