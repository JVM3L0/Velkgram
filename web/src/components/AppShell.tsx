import { useQueryClient } from "@tanstack/react-query";
import { AnimatePresence, motion } from "motion/react";
import { useEffect, useRef, useState } from "react";
import { Link, Outlet, useMatches, useNavigate } from "react-router-dom";

import type { Theme } from "../api/types";
import { useLogout, useSetTheme } from "../auth/useAuth";
import { useMe } from "../auth/useMe";
import { useMotion } from "../motion/useMotion";
import { Icon } from "./Icon";

const THEMES: { value: Theme; label: string }[] = [
  { value: "system", label: "Sistema" },
  { value: "dark", label: "Escuro" },
  { value: "light", label: "Claro" },
];

interface Destination {
  href: string;
  label: string;
  icon: string;
  admin?: boolean;
  /** Served by this app (a router link); the others are still Jinja pages (a full page load). */
  here?: boolean;
}

// The same destinations as the Jinja rail; Feed is the one this app serves so far.
const DESTINATIONS: Destination[] = [
  { href: "/", label: "Feed", icon: "home", here: true },
  { href: "/wishes", label: "Desejos", icon: "favorite" },
  { href: "/alerts", label: "Alertas", icon: "notifications" },
  { href: "/channels", label: "Canais", icon: "campaign", admin: true },
  { href: "/status", label: "Status", icon: "monitor_heart", admin: true },
];

function Nav({
  className,
  admin,
  current,
  onPick,
}: {
  className: "left" | "bottom";
  admin: boolean;
  /** The destination shown as active: the page we are on, or the one just tapped. */
  current: string;
  onPick: (href: string) => void;
}) {
  const { transition } = useMotion();
  return (
    <nav className={className} aria-label="Navegação principal">
      {DESTINATIONS.filter((d) => admin || !d.admin).map((d) => {
        const active = d.href === current;
        const body = (
          <>
            {active ? (
              // One pill shared by every destination: it slides to the one that becomes active.
              <motion.span layoutId={`nav-pill-${className}`} className="nav-pill" transition={transition("spatial", "default")} />
            ) : null}
            <Icon name={d.icon} />
            <span>{d.label}</span>
          </>
        );
        const props = { className: active ? "active" : undefined, "aria-current": active ? ("page" as const) : undefined };
        return d.here ? (
          <Link key={d.href} to={d.href} {...props} onClick={() => onPick(d.href)}>
            {body}
          </Link>
        ) : (
          // Still a Jinja page: a full page load, but the pill starts sliding at the tap.
          <a key={d.href} href={d.href} {...props} onClick={() => onPick(d.href)}>
            {body}
          </a>
        );
      })}
    </nav>
  );
}

export function AppShell() {
  const me = useMe();
  const logout = useLogout();
  const setTheme = useSetTheme();
  const navigate = useNavigate();
  const client = useQueryClient();
  const { transition, distance } = useMotion();
  const [open, setOpen] = useState(false);
  const [picked, setPicked] = useState("/");
  const box = useRef<HTMLDivElement>(null);
  const opener = useRef<HTMLButtonElement>(null);
  const admin = me.data?.user.role === "admin";
  const title = useMatches().map((m) => (m.handle as { title?: string } | undefined)?.title).findLast(Boolean);

  const close = () => {
    setOpen(false);
    opener.current?.focus();
  };

  // Escape or a click elsewhere closes the menu.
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
    <>
      <a className="sr-only" href="#conteudo">
        Pular para o conteúdo
      </a>
      <div className="shell">
        <header className="appbar">
          <p className="title">
            <span className="brand">Velkgram</span>
            {title ? <span className="page-title">{title}</span> : null}
          </p>
          {admin ? (
            <a className="button circle transparent" href="/usuarios" aria-label="Usuários" title="Usuários">
              <Icon name="group" />
            </a>
          ) : null}
          <a className="button circle transparent" href="/perfil" aria-label="Perfil" title="Perfil">
            <Icon name="person" />
          </a>
          <div className="theme-menu-wrap" ref={box}>
            <button
              ref={opener}
              className="circle transparent"
              type="button"
              aria-label="Tema"
              title="Tema"
              aria-expanded={open}
              aria-controls="theme-menu"
              onClick={() => setOpen((v) => !v)}
            >
              <Icon name="palette" />
            </button>
            <AnimatePresence>
              {open ? (
                <motion.div
                  id="theme-menu"
                  className="vg-menu theme-menu"
                  initial={{ opacity: 0, y: distance(-8), scale: distance(0.96) || 1 }}
                  animate={{ opacity: 1, y: 0, scale: 1 }}
                  exit={{ opacity: 0, y: distance(-8), scale: distance(0.96) || 1 }}
                  transition={{
                    y: transition("spatial", "default"),
                    scale: transition("spatial", "default"),
                    opacity: transition("effects", "default"),
                  }}
                >
                  {THEMES.map((t) => (
                    <button
                      key={t.value}
                      type="button"
                      aria-current={me.data?.theme === t.value ? "true" : undefined}
                      onClick={() => {
                        setTheme.mutate(t.value);
                        close();
                      }}
                    >
                      <span className={`swatch swatch-${t.value}`} aria-hidden="true" />
                      <span>{t.label}</span>
                    </button>
                  ))}
                </motion.div>
              ) : null}
            </AnimatePresence>
          </div>
          <form
            className="inline"
            onSubmit={(e) => {
              e.preventDefault();
              leave();
            }}
          >
            <button className="transparent" type="submit" aria-label="Sair" title="Sair">
              <Icon name="logout" />
              <span>Sair</span>
            </button>
          </form>
        </header>

        <Nav className="left" admin={admin} current={picked} onPick={setPicked} />
        <main id="conteudo" className="has-page-title">
          <Outlet />
        </main>
        <Nav className="bottom" admin={admin} current={picked} onPick={setPicked} />
      </div>
    </>
  );
}
