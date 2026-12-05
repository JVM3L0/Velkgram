import { useQueryClient } from "@tanstack/react-query";
import { AnimatePresence, motion } from "motion/react";
import { useEffect, useRef, useState } from "react";
import { Link, Outlet, useLocation, useMatches, useNavigate } from "react-router-dom";

import type { Theme } from "../api/types";
import { useLogout, useSetTheme } from "../auth/useAuth";
import { useMe } from "../auth/useMe";
import { useMotion } from "../motion/useMotion";
import { PushBanner, detachPushDevice } from "../push";
import { Icon } from "./Icon";

const RAIL_KEY = "rail-collapsed";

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
}

const DESTINATIONS: Destination[] = [
  { href: "/", label: "Feed", icon: "home" },
  { href: "/wishes", label: "Desejos", icon: "favorite" },
  { href: "/alerts", label: "Alertas", icon: "notifications" },
  { href: "/channels", label: "Canais", icon: "campaign", admin: true },
  { href: "/status", label: "Status", icon: "monitor_heart", admin: true },
];

/** The destination a path belongs to: the feed also covers coupons and product pages. */
export function destinationOf(path: string): string {
  if (path === "/" || path === "/cupons" || path.startsWith("/cupons/") || path.startsWith("/produto/")) return "/";
  const found = DESTINATIONS.find((d) => d.href !== "/" && (path === d.href || path.startsWith(`${d.href}/`)));
  return found?.href ?? "";
}

function Nav({
  className,
  admin,
  current,
  collapsed,
  onToggle,
}: {
  className: "left" | "bottom";
  admin: boolean;
  current: string;
  collapsed?: boolean;
  onToggle?: () => void;
}) {
  const { transition } = useMotion();
  const links = DESTINATIONS.filter((d) => admin || !d.admin).map((d) => {
    const active = d.href === current;
    return (
      <Link
        key={d.href}
        to={d.href}
        className={active ? "active" : undefined}
        aria-current={active ? "page" : undefined}
        title={collapsed ? d.label : undefined}
      >
        {active ? (
          // One pill shared by every destination: it slides to the one that becomes active.
          <motion.span layoutId={`nav-pill-${className}`} className="nav-pill" transition={transition("spatial", "default")} />
        ) : null}
        <Icon name={d.icon} />
        <span>{d.label}</span>
      </Link>
    );
  });
  if (className === "bottom") {
    return (
      <nav className="bottom" aria-label="Navegação principal">
        {links}
      </nav>
    );
  }
  return (
    // `layout` lets the rail's width follow the labels coming and going on the spatial spring.
    <motion.nav
      className="left"
      aria-label="Navegação principal"
      layout
      style={{ borderRadius: "2rem" }}
      transition={transition("spatial", "default")}
    >
      <button
        type="button"
        className="rail-toggle"
        aria-label={collapsed ? "Expandir o menu" : "Recolher o menu"}
        aria-expanded={!collapsed}
        title={collapsed ? "Expandir o menu" : "Recolher o menu"}
        onClick={onToggle}
      >
        <motion.span
          style={{ display: "inline-flex" }}
          animate={{ rotate: collapsed ? 0 : 180 }}
          transition={transition("spatial", "fast")}
        >
          <Icon name="chevron_right" />
        </motion.span>
      </button>
      {links}
    </motion.nav>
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
  const current = destinationOf(useLocation().pathname);
  // The rail can shrink to its icons; the choice is remembered on this device.
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem(RAIL_KEY) === "1");
  const toggleRail = () =>
    setCollapsed((c) => {
      localStorage.setItem(RAIL_KEY, c ? "0" : "1");
      return !c;
    });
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

  async function leave() {
    // The session is still valid here, which the unsubscribe call needs; a failure must not trap
    // the user in the app.
    if (me.data?.push_available) await detachPushDevice().catch(() => undefined);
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
      <div className={`shell${collapsed ? " rail-collapsed" : ""}`}>
        <header className="appbar">
          <p className="title">
            <span className="brand">Velkgram</span>
            {title ? <span className="page-title">{title}</span> : null}
          </p>
          {admin ? (
            <Link className="button circle transparent" to="/usuarios" aria-label="Usuários" title="Usuários">
              <Icon name="group" />
            </Link>
          ) : null}
          <Link className="button circle transparent" to="/perfil" aria-label="Perfil" title="Perfil">
            <Icon name="person" />
          </Link>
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
              void leave();
            }}
          >
            <button className="transparent" type="submit" aria-label="Sair" title="Sair">
              <Icon name="logout" />
              <span>Sair</span>
            </button>
          </form>
        </header>

        <Nav className="left" admin={admin} current={current} collapsed={collapsed} onToggle={toggleRail} />
        <main id="conteudo" className="has-page-title">
          <PushBanner />
          <Outlet />
        </main>
        <Nav className="bottom" admin={admin} current={current} />
      </div>
    </>
  );
}
