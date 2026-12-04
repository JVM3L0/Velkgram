import { motion } from "motion/react";
import { type FormEvent, useState } from "react";

import { ApiError } from "../api/errors";
import { Icon } from "../components/Icon";
import { ago } from "./format";
import { useAddChannel, useChannels, useDeleteChannel, useSetChannelEnabled } from "./hooks";
import type { Channel } from "./types";
import { useEnter } from "./useEnter";

const message = (e: unknown) => (e instanceof ApiError ? e.message : "Algo deu errado");

function ChannelRow({
  channel,
  now,
  onError,
}: {
  channel: Channel;
  now: Date;
  onError: (m: string | null) => void;
}) {
  const enter = useEnter();
  const toggle = useSetChannelEnabled();
  const remove = useDeleteChannel();
  const label = channel.name || channel.ref;
  const last = channel.last_message_at ? ago(new Date(channel.last_message_at), now) : null;

  return (
    <motion.li
      id={`channel-${channel.id}`}
      className={`channel-item${channel.enabled ? "" : " channel-paused"}`}
      {...enter}
    >
      <div className="channel-main">
        <span className="channel-name">{label}</span>
        {channel.name && <span className="channel-handle muted">{channel.ref}</span>}
        <span className="channel-meta">
          {channel.status === "error" ? (
            <span className="chip small flag-error">erro{channel.error ? `: ${channel.error}` : ""}</span>
          ) : channel.status === "pending" ? (
            <span className="chip small state-off">pendente</span>
          ) : channel.enabled ? (
            <span className="chip small state-on">ativo</span>
          ) : (
            <span className="chip small state-off">pausado</span>
          )}
          {channel.status === "active" && (
            <span className="muted">{last ? `última mensagem ${last}` : "nenhuma mensagem ainda"}</span>
          )}
        </span>
      </div>
      <label className="switch channel-switch">
        <input
          type="checkbox"
          aria-label="Ativo"
          checked={channel.enabled}
          disabled={toggle.isPending}
          onChange={() => {
            onError(null);
            toggle.mutate(
              { id: channel.id, enabled: !channel.enabled },
              { onError: (e) => onError(message(e)) },
            );
          }}
        />
        <span></span>
      </label>
      <div className="row-menu-wrap">
        <button
          className="circle transparent"
          type="button"
          {...{ popovertarget: `channel-menu-${channel.id}` }}
          aria-label="Mais ações"
          title="Mais ações"
          aria-haspopup="menu"
        >
          <Icon name="more_vert" />
        </button>
        <div id={`channel-menu-${channel.id}`} className="vg-menu row-menu" popover="auto" role="menu">
          <form
            className="inline"
            onSubmit={(e) => {
              e.preventDefault();
              if (!window.confirm(`Remover o canal ${label}? As ofertas já coletadas continuam no histórico.`)) {
                return;
              }
              onError(null);
              remove.mutate(channel.id, { onError: (err) => onError(message(err)) });
            }}
          >
            <button type="submit">
              <Icon name="delete" />
              <span>Remover</span>
            </button>
          </form>
        </div>
      </div>
    </motion.li>
  );
}

export function ChannelsPage() {
  const channels = useChannels();
  const add = useAddChannel();
  const [ref, setRef] = useState("");
  const [error, setError] = useState<string | null>(null);
  const now = new Date();

  function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    add.mutate(ref, {
      onSuccess: () => setRef(""),
      onError: (err) => setError(err instanceof ApiError ? (err.fields.ref ?? err.message) : message(err)),
    });
  }

  const rows = channels.data ?? [];
  return (
    <div className="list-page">
      <h1>Canais</h1>
      {error && (
        <p className="error" role="alert">
          <Icon name="error" /> {error}
        </p>
      )}
      <form className="add-row" onSubmit={submit}>
        <div className="field label border">
          <input
            id="ref"
            type="text"
            name="ref"
            value={ref}
            onChange={(e) => setRef(e.target.value)}
            placeholder=" "
            aria-describedby="ref-hint"
            required
          />
          <label htmlFor="ref">Canal</label>
        </div>
        <button type="submit" aria-label="Adicionar canal" disabled={add.isPending}>
          <Icon name="add" />
          <span>Adicionar</span>
        </button>
      </form>
      <p id="ref-hint" className="add-hint muted">
        @canal ou https://t.me/canal
      </p>
      {channels.isError && (
        <p className="error" role="alert">
          <Icon name="error" /> Não foi possível carregar os canais
        </p>
      )}
      {rows.length > 0 ? (
        <ul className="channel-list" aria-label="Canais">
          {rows.map((c) => (
            <ChannelRow key={c.id} channel={c} now={now} onError={setError} />
          ))}
        </ul>
      ) : (
        channels.isSuccess && (
          <div className="empty empty-compact">
            <Icon name="campaign" />
            <p className="empty-title">Nenhum canal cadastrado</p>
            <p className="muted">Adicione o @ ou o link de um canal de ofertas para o coletor começar a ler.</p>
          </div>
        )
      )}
    </div>
  );
}
