import { useMutation, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";

import { api } from "../api/client";
import { ApiError } from "../api/errors";
import type { Me, User } from "../api/types";
import { ME_KEY, useMe } from "../auth/useMe";
import { Icon } from "../components/Icon";
import { PushControls } from "../push";

type Status = { kind: "notice" | "error"; text: string } | null;

function failure(error: unknown): Status {
  return { kind: "error", text: error instanceof ApiError ? error.message : "Algo deu errado" };
}

/** `/perfil`: Telegram id, test alert, push on this device and the password. */
export function ProfilePage() {
  const { data: me } = useMe();
  const client = useQueryClient();
  const [status, setStatus] = useState<Status>(null);
  const [chatId, setChatId] = useState<string | null>(null);
  const [current, setCurrent] = useState("");
  const [fresh, setFresh] = useState("");
  const [repeat, setRepeat] = useState("");

  const saveChat = useMutation({
    mutationFn: (value: string) => api.put<User>("/me/telegram", { chat_id: value }),
    onSuccess: (user) => {
      client.setQueryData<Me>(ME_KEY, (old) => (old ? { ...old, user } : old));
      setChatId(null);
      setStatus({ kind: "notice", text: "Id do Telegram salvo" });
    },
    onError: (e) => setStatus(failure(e)),
  });
  const testAlert = useMutation({
    mutationFn: () => api.post<{ sent: boolean }>("/me/telegram/test"),
    onSuccess: () => setStatus({ kind: "notice", text: "Alerta de teste enviado" }),
    onError: (e) => setStatus(failure(e)),
  });
  const changePassword = useMutation({
    mutationFn: () => api.put<void>("/me/password", { current, new: fresh }),
    onSuccess: () => {
      setCurrent("");
      setFresh("");
      setRepeat("");
      setStatus({ kind: "notice", text: "Senha alterada" });
    },
    onError: (e) => setStatus(failure(e)),
  });

  if (!me) return null;
  const { user } = me;

  function submitChat(event: FormEvent) {
    event.preventDefault();
    setStatus(null);
    saveChat.mutate(chatId ?? user.telegram_chat_id ?? "");
  }

  function submitPassword(event: FormEvent) {
    event.preventDefault();
    setStatus(null);
    if (fresh !== repeat) {
      setStatus({ kind: "error", text: "As senhas novas não conferem" });
      return;
    }
    changePassword.mutate();
  }

  return (
    <div className="list-page">
      <h1>Perfil</h1>
      <p className="muted">
        Conectado como <strong>{user.username}</strong>
        {user.role === "admin" ? " (administrador)" : ""}.
      </p>
      {status?.kind === "notice" ? (
        <p className="notice" role="status">
          <Icon name="check_circle" /> {status.text}
        </p>
      ) : null}
      {status?.kind === "error" ? (
        <p className="error" role="alert">
          <Icon name="error" /> {status.text}
        </p>
      ) : null}

      <article className="border profile-section">
        <h2>Alertas no Telegram</h2>
        <p className="muted">
          Abra o bot do Velkgram no Telegram e toque em <strong>Iniciar</strong>. Depois informe aqui o seu id
          numérico (peça ao <code>@userinfobot</code>). Os alertas dos seus desejos chegam nesse chat.
        </p>
        <form className="stack" onSubmit={submitChat}>
          <div className="field label border">
            <input
              id="chat_id"
              type="text"
              inputMode="numeric"
              name="chat_id"
              placeholder=" "
              autoComplete="off"
              value={chatId ?? user.telegram_chat_id ?? ""}
              onChange={(e) => setChatId(e.target.value)}
            />
            <label htmlFor="chat_id">Id do Telegram</label>
          </div>
          <div className="row">
            <button type="submit" disabled={saveChat.isPending}>
              Salvar
            </button>
          </div>
        </form>
        <button
          className="border"
          type="button"
          disabled={!user.telegram_configured || testAlert.isPending}
          onClick={() => {
            setStatus(null);
            testAlert.mutate();
          }}
        >
          <Icon name="send" />
          <span>Enviar alerta de teste</span>
        </button>
      </article>

      {me.push_available ? <PushControls /> : null}

      <article className="border profile-section">
        <h2>Trocar a senha</h2>
        <form className="stack" onSubmit={submitPassword}>
          <div className="field label border">
            <input
              id="current"
              type="password"
              name="current"
              placeholder=" "
              autoComplete="current-password"
              required
              value={current}
              onChange={(e) => setCurrent(e.target.value)}
            />
            <label htmlFor="current">Senha atual</label>
          </div>
          <div className="field label border">
            <input
              id="new"
              type="password"
              name="new"
              placeholder=" "
              autoComplete="new-password"
              minLength={8}
              required
              value={fresh}
              onChange={(e) => setFresh(e.target.value)}
            />
            <label htmlFor="new">Nova senha (8 ou mais caracteres)</label>
          </div>
          <div className="field label border">
            <input
              id="repeat"
              type="password"
              name="repeat"
              placeholder=" "
              autoComplete="new-password"
              minLength={8}
              required
              value={repeat}
              onChange={(e) => setRepeat(e.target.value)}
            />
            <label htmlFor="repeat">Repita a nova senha</label>
          </div>
          <div className="row">
            <button type="submit" disabled={changePassword.isPending}>
              Trocar senha
            </button>
          </div>
        </form>
      </article>
    </div>
  );
}
