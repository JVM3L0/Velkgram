import { motion } from "motion/react";
import { type FormEvent, useState } from "react";

import { ApiError } from "../api/errors";
import { Icon } from "../components/Icon";
import {
  useBroadcastTest,
  useCreateUser,
  useResetPassword,
  useSetUserChat,
  useSetUserEnabled,
  useUsers,
} from "./hooks";
import type { AdminUser, GeneratedPassword, TestResults } from "./types";
import { useEnter } from "./useEnter";

const message = (e: unknown) => (e instanceof ApiError ? (e.fields.chat_id ?? e.message) : "Algo deu errado");

interface Actions {
  onError: (m: string | null) => void;
  onGenerated: (g: GeneratedPassword) => void;
}

function UserCard({ user, onError, onGenerated }: Actions & { user: AdminUser }) {
  const enter = useEnter();
  const chat = useSetUserChat();
  const enabled = useSetUserEnabled();
  const reset = useResetPassword();
  const current = user.telegram_chat_id ?? "";
  const [draft, setDraft] = useState(current);

  function saveChat(e: FormEvent) {
    e.preventDefault();
    onError(null);
    chat.mutate(
      { id: user.id, chat_id: draft.trim() === "" ? null : draft.trim() },
      { onError: (err) => onError(message(err)) },
    );
  }

  return (
    <motion.li className="alert-card user-card" {...enter}>
      <p className="alert-head">
        <span className="alert-wish">{user.username}</span>
        <span className="chip small">{user.role === "admin" ? "administrador" : "usuário"}</span>
        {!user.enabled && <span className="chip small flag-warn">desativado</span>}
      </p>
      <p className="alert-tech">Telegram: {user.telegram_chat_id ?? "não configurado"}</p>
      <div className="user-controls">
        <form className="user-chat" onSubmit={saveChat}>
          <div className="field border">
            <input
              type="text"
              inputMode="numeric"
              name="chat_id"
              placeholder="id do Telegram"
              aria-label={`Id do Telegram de ${user.username}`}
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
            />
          </div>
          <button className="border" type="submit" disabled={chat.isPending}>
            Salvar id
          </button>
        </form>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            onError(null);
            reset.mutateAsync(user.id).then(
              (g) => {
                onGenerated(g);
                reset.reset();
              },
              (err) => onError(message(err)),
            );
          }}
        >
          <button className="border" type="submit" disabled={reset.isPending}>
            <Icon name="key" />
            <span>Nova senha</span>
          </button>
        </form>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            onError(null);
            enabled.mutate({ id: user.id, enabled: !user.enabled }, { onError: (err) => onError(message(err)) });
          }}
        >
          <button type="submit" disabled={enabled.isPending}>
            <span>{user.enabled ? "Desativar" : "Ativar"}</span>
          </button>
        </form>
      </div>
    </motion.li>
  );
}

export function UsersPage() {
  const users = useUsers();
  const create = useCreateUser();
  const broadcast = useBroadcastTest();
  const [error, setError] = useState<string | null>(null);
  // The generated password lives only in this component's state: it is gone when the screen is.
  const [generated, setGenerated] = useState<GeneratedPassword | null>(null);
  const [results, setResults] = useState<TestResults["results"] | null>(null);
  const [username, setUsername] = useState("");
  const [role, setRole] = useState<"user" | "admin">("user");
  const enter = useEnter();

  const show = (g: GeneratedPassword) => {
    setGenerated(g);
    setResults(null);
  };

  function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setGenerated(null);
    create.mutateAsync({ username, role }).then(
      (g) => {
        show(g);
        setUsername("");
        create.reset();
      },
      (err) => setError(err instanceof ApiError ? (err.fields.username ?? err.message) : message(err)),
    );
  }

  function sendTest(e: FormEvent) {
    e.preventDefault();
    setError(null);
    broadcast.mutateAsync().then(
      (r) => {
        setResults(r.results);
        setGenerated(null);
        broadcast.reset();
      },
      (err) => setError(message(err)),
    );
  }

  return (
    <div className="list-page">
      <h1>Usuários</h1>
      {error && (
        <p className="error" role="alert">
          <Icon name="error" /> {error}
        </p>
      )}
      {generated && (
        <motion.article className="border generated" role="status" {...enter}>
          <p>
            Senha de <strong>{generated.user.username}</strong>. Ela aparece só desta vez; passe para a pessoa
            agora.
          </p>
          <p>
            <code data-generated-password>{generated.password}</code>
          </p>
        </motion.article>
      )}

      <article className="border profile-section">
        <h2>Novo usuário</h2>
        <form className="stack" onSubmit={submit}>
          <div className="field label border">
            <input
              id="new-username"
              type="text"
              name="username"
              placeholder=" "
              autoComplete="off"
              autoCapitalize="none"
              spellCheck={false}
              required
              value={username}
              onChange={(e) => setUsername(e.target.value)}
            />
            <label htmlFor="new-username">Usuário</label>
          </div>
          <div className="field label suffix border">
            <select id="new-role" name="role" value={role} onChange={(e) => setRole(e.target.value as "user" | "admin")}>
              <option value="user">Usuário</option>
              <option value="admin">Administrador</option>
            </select>
            <label htmlFor="new-role">Perfil</label>
            <Icon name="arrow_drop_down" />
          </div>
          <div className="row">
            <button type="submit" disabled={create.isPending}>
              Criar
            </button>
          </div>
        </form>
      </article>

      <article className="border profile-section">
        <h2>Testar os alertas</h2>
        <p className="muted">
          Envia uma mensagem de teste para todos os usuários ativos que já salvaram o id do Telegram.
        </p>
        <form onSubmit={sendTest}>
          <button className="border" type="submit" disabled={broadcast.isPending}>
            <Icon name="send" />
            <span>Enviar teste para todos</span>
          </button>
        </form>
      </article>

      {results && results.length > 0 && (
        <article className="border profile-section" role="status">
          <h2>Resultado do teste</h2>
          <ul className="test-results">
            {results.map((r) => (
              <li key={r.username} className={r.sent ? "test-ok" : "test-fail"}>
                <Icon name={r.sent ? "check_circle" : "error"} /> <strong>{r.username}</strong>: {r.detail}
              </li>
            ))}
          </ul>
        </article>
      )}

      {users.isError && (
        <p className="error" role="alert">
          <Icon name="error" /> Não foi possível carregar os usuários
        </p>
      )}
      <ul className="alert-list">
        {(users.data ?? []).map((u) => (
          <UserCard key={u.id} user={u} onError={setError} onGenerated={show} />
        ))}
      </ul>
    </div>
  );
}
