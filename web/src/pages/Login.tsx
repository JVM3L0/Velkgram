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
  const { transition, distance } = useMotion();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const from = (location.state as { from?: string } | null)?.from ?? "/";

  if (me.data) return <Navigate to={from} replace />;

  const error = login.error instanceof ApiError ? login.error : null;

  function submit(event: FormEvent) {
    event.preventDefault();
    login.mutate({ username, password });
  }

  return (
    <main className="auth">
      <motion.section
        className="login-card"
        aria-labelledby="login-title"
        initial={{ opacity: 0, y: distance(24) }}
        animate={{ opacity: 1, y: 0 }}
        transition={{
          y: transition("spatial", "default"),
          opacity: transition("effects", "default"),
        }}
      >
        <p className="login-brand" aria-hidden="true">
          Velkgram
        </p>
        <h1 id="login-title">Entrar</h1>
        {error ? (
          <p className="error" role="alert">
            <Icon name="error" /> {error.message}
          </p>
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
              value={username}
              onChange={(e) => setUsername(e.target.value)}
            />
            <label htmlFor="username">Usuário</label>
          </div>
          <div className="field label border">
            <input
              id="password"
              type="password"
              placeholder=" "
              autoComplete="current-password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
            <label htmlFor="password">Senha</label>
          </div>
          <button type="submit" disabled={login.isPending}>
            Entrar
          </button>
        </form>
      </motion.section>
    </main>
  );
}
