import { motion } from "motion/react";
import type React from "react";
import { type FormEvent, useRef, useState } from "react";
import { Navigate, useLocation } from "react-router-dom";

import { ApiError } from "../api/errors";
import { useLogin } from "../auth/useAuth";
import { useMe } from "../auth/useMe";
import { Icon } from "../components/Icon";
import { useCompact } from "../lib/useCompact";
import { useMotion } from "../motion/useMotion";
import { KeycapsHero } from "./KeycapsHero";
import { PasswordShapes } from "./PasswordShapes";
import {
  FORM_SHAPES,
  FORM_SHAPES_COMPACT,
  HERO_SHAPES,
  HERO_SHAPES_COMPACT,
  ShapeField,
} from "./ShapeField";

export function Login() {
  const me = useMe();
  const login = useLogin();
  const location = useLocation();
  const { transition, distance, reduced } = useMotion();
  const compact = useCompact();
  const [show, setShow] = useState(false);
  const [focused, setFocused] = useState(false);
  const [selection, setSelection] = useState({ start: 0, end: 0 });
  const [pressed, setPressed] = useState<number[]>([]);
  const next = useRef(0); // the key the next keystroke presses: they take turns
  const held = useRef(new Map<string, number>()); // physical key -> hero key it is holding down
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const from = (location.state as { from?: string } | null)?.from ?? "/";

  if (me.data) return <Navigate to={from} replace />;

  const error = login.error instanceof ApiError ? login.error : null;

  function submit(event: FormEvent) {
    event.preventDefault();
    login.mutate({ username, password });
  }

  const spatial = transition("spatial", "default");
  const effects = transition("effects", "default");

  // Each keystroke presses the next key of the hero (they take turns, so fast typing presses
  // several at once) and that key comes up when the keystroke is released.
  function press(e: React.KeyboardEvent) {
    if (e.repeat || held.current.has(e.code)) return;
    const key = next.current;
    next.current = (key + 1) % 5;
    held.current.set(e.code, key);
    setPressed((p) => [...p, key]);
  }
  function release(e: React.KeyboardEvent) {
    const key = held.current.get(e.code);
    if (key === undefined) return;
    held.current.delete(e.code);
    setPressed((p) => p.filter((k) => k !== key));
  }

  return (
    <div className="login-page">
      <motion.aside
        className="login-hero"
        initial={compact ? { opacity: 0 } : { clipPath: "inset(40% 32% 40% 32% round 3rem)", rotate: reduced ? 0 : -6 }}
        animate={compact ? { opacity: 1 } : { clipPath: "inset(0% 0% 0% 0% round 2.5rem)", rotate: 0 }}
        transition={{ clipPath: transition("spatial", "slow"), rotate: transition("spatial", "slow"), opacity: transition("effects", "default") }}
      >
        <ShapeField
          shapes={compact ? HERO_SHAPES_COMPACT : HERO_SHAPES}
          opacity={compact ? 0.28 : 0.07}
        />
        <KeycapsHero pressed={pressed} failed={!!error} />
        <motion.div
          className="login-hero-copy"
          initial={{ opacity: 0, y: distance(16) }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ y: transition("spatial", "slow"), opacity: effects, delay: reduced ? 0 : 0.35 }}
        >
          <p className="login-brand" aria-hidden="true">
            velkgram
          </p>
          <p className="login-tagline">Suas ofertas do Telegram, no instante em que aparecem.</p>
        </motion.div>
      </motion.aside>

      <div className="login-side">
        <ShapeField shapes={compact ? FORM_SHAPES_COMPACT : FORM_SHAPES} opacity={compact ? 0.28 : 0.3} />
        <main className="auth login-main">
        <motion.section
          className="login-card"
          aria-labelledby="login-title"
          initial={{ opacity: 0, y: distance(32) }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ y: spatial, opacity: effects, delay: reduced ? 0 : 0.15 }}
        >
          <h1 id="login-title">Entrar</h1>
          <p className="login-lead">Use a conta que o administrador criou para você.</p>
          {error ? (
            <motion.p
              key={login.submittedAt}
              className="error"
              role="alert"
              initial={{ opacity: 0, x: distance(16) }}
              animate={{ opacity: 1, x: 0 }}
              transition={{ x: transition("spatial", "fast"), opacity: effects }}
            >
              <Icon name="error" /> {error.message}
            </motion.p>
          ) : null}
          <form className="stack" onSubmit={submit} onKeyDown={press}
            onKeyUp={release}
            onBlur={() => {
              held.current.clear(); // a key released elsewhere must not stay down
              setPressed([]);
            }}>
            <div className="field label border">
              <input
                id="username"
                type="text"
                placeholder=" "
                autoComplete="username"
                autoCapitalize="none"
                spellCheck={false}
                required
                aria-invalid={error ? true : undefined}
                value={username}
                onChange={(e) => setUsername(e.target.value)}
              />
              <label htmlFor="username">Usuário</label>
            </div>
            <div className={`field label border has-peek${password && !show ? " shapes-on" : ""}`}>
              <input
                id="password"
                type={show ? "text" : "password"}
                placeholder=" "
                autoComplete="current-password"
                required
                aria-invalid={error ? true : undefined}
                value={password}
                onFocus={() => setFocused(true)}
                onBlur={() => setFocused(false)}
                onChange={(e) => setPassword(e.target.value)}
                onSelect={(e) =>
                  setSelection({ start: e.currentTarget.selectionStart ?? 0, end: e.currentTarget.selectionEnd ?? 0 })
                }
              />
              <label htmlFor="password">Senha</label>
              <PasswordShapes length={password.length} hidden={show} focused={focused} selection={selection} />
              <button
                type="button"
                className="circle transparent small login-peek"
                aria-label={show ? "Ocultar senha" : "Mostrar senha"}
                aria-pressed={show}
                onClick={() => setShow((v) => !v)}
              >
                <Icon name="visibility" />
                {show ? <span className="peek-strike" aria-hidden="true" /> : null}
              </button>
            </div>
            <motion.button
              type="submit"
              className="login-submit"
              disabled={login.isPending}
              style={{ borderRadius: RADIUS_REST }}
              whileTap={{ borderRadius: RADIUS_PRESSED, scale: reduced ? 1 : 0.98 }}
              transition={transition("spatial", "fast")}
            >
              {login.isPending ? <progress className="circle small" aria-label="Entrando" /> : <span>Entrar</span>}
            </motion.button>
          </form>
        </motion.section>
        </main>
      </div>
    </div>
  );
}

const RADIUS_REST = 20;
const RADIUS_PRESSED = 6;
