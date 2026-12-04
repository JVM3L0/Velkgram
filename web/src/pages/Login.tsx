import { motion } from "motion/react";
import { type FormEvent, useState } from "react";
import { Navigate, useLocation } from "react-router-dom";

import { ApiError } from "../api/errors";
import { useLogin } from "../auth/useAuth";
import { useMe } from "../auth/useMe";
import { Button } from "../components/Button";
import { Field } from "../components/Field";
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
    <main className="grid min-h-dvh place-items-center p-6">
      <motion.form
        onSubmit={submit}
        className="grid w-full max-w-sm gap-4 rounded-[var(--shape-xl)] bg-surface-container p-8"
        initial={{ opacity: 0, y: distance(24) }}
        animate={{ opacity: 1, y: 0 }}
        transition={{
          y: transition("spatial", "default"),
          opacity: transition("effects", "default"),
        }}
      >
        <h1 className="text-[length:var(--type-headline-md)] font-bold lowercase tracking-tight">
          velkgram
        </h1>
        <Field
          label="Usuário"
          autoComplete="username"
          autoCapitalize="none"
          value={username}
          onChange={(e) => setUsername(e.target.value)}
        />
        <Field
          label="Senha"
          type="password"
          autoComplete="current-password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
        />
        {error ? (
          <p role="alert" className="rounded-[var(--shape-sm)] bg-error-container p-3 text-on-error-container">
            {error.message}
          </p>
        ) : null}
        <Button type="submit" disabled={login.isPending}>
          Entrar
        </Button>
      </motion.form>
    </main>
  );
}
