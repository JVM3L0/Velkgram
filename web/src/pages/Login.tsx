import { motion } from "motion/react";
import { type FormEvent, useState } from "react";
import { Navigate, useLocation } from "react-router-dom";

import { ApiError } from "../api/errors";
import { useLogin } from "../auth/useAuth";
import { useMe } from "../auth/useMe";
import { Icon } from "../components/Icon";
import { useMotion } from "../motion/useMotion";

export function Login() {
  const me = useMe();
  const login = useLogin();
  const location = useLocation();
  const { transition, distance, reduced } = useMotion();
  const [show, setShow] = useState(false);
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

  return (
    <div className="login-page">
      <Backdrop />
      <main className="auth login-main">
        <motion.img
          className="login-mark"
          src={`${import.meta.env.BASE_URL}favicon.svg`}
          alt=""
          width={72}
          height={72}
          initial={{ opacity: 0, scale: distance(0.6) || 1, y: distance(16) }}
          animate={{ opacity: 1, scale: 1, y: 0 }}
          transition={{ scale: transition("spatial", "slow"), y: transition("spatial", "slow"), opacity: effects }}
        />
        <motion.section
          className="login-card"
          aria-labelledby="login-title"
          initial={{ opacity: 0, y: distance(32) }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ y: spatial, opacity: effects, delay: reduced ? 0 : 0.08 }}
        >
          <p className="login-brand" aria-hidden="true">
            velkgram
          </p>
          <h1 id="login-title">Entrar</h1>
          <p className="login-lead">Alertas de ofertas dos seus canais do Telegram, em tempo real.</p>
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
          <form className="stack" onSubmit={submit}>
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
            <div className="field label border has-peek">
              <input
                id="password"
                type={show ? "text" : "password"}
                placeholder=" "
                autoComplete="current-password"
                required
                aria-invalid={error ? true : undefined}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
              <label htmlFor="password">Senha</label>
              <button
                type="button"
                className="circle transparent small login-peek"
                aria-label={show ? "Ocultar senha" : "Mostrar senha"}
                aria-pressed={show}
                onClick={() => setShow((v) => !v)}
              >
                <Icon name={show ? "visibility_off" : "visibility"} />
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
  );
}

const RADIUS_REST = 20;
const RADIUS_PRESSED = 6;

/** Soft pastel shapes behind the card: they drift in on the slow spring (decoration only). */
function Backdrop() {
  const { transition, distance } = useMotion();
  const shapes = [
    { cls: "login-shape login-shape-a", x: -60, y: -40 },
    { cls: "login-shape login-shape-b", x: 60, y: 50 },
    { cls: "login-shape login-shape-c", x: 40, y: -60 },
  ];
  return (
    <div className="login-backdrop" aria-hidden="true">
      {shapes.map((s, i) => (
        <motion.span
          key={s.cls}
          className={s.cls}
          initial={{ opacity: 0, x: distance(s.x), y: distance(s.y) }}
          animate={{ opacity: 1, x: 0, y: 0 }}
          transition={{
            x: { ...transition("spatial", "slow"), delay: i * 0.08 },
            y: { ...transition("spatial", "slow"), delay: i * 0.08 },
            opacity: transition("effects", "slow"),
          }}
        />
      ))}
    </div>
  );
}
