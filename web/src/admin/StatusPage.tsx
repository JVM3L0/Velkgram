import { motion } from "motion/react";
import { Link } from "react-router-dom";

import { Icon } from "../components/Icon";
import { ago, localDateTime, plural } from "./format";
import { useIngestionStatus } from "./hooks";
import type { SystemStatus } from "./types";
import { useEnter } from "./useEnter";

const STATE_PT = { connected: "conectado", reconnecting: "reconectando", fatal: "erro fatal" } as const;
const FAILURE_PT: Record<string, string> = {
  failed: "falhou",
  expired: "expirado",
  pending: "pendente",
  sent: "enviado",
};

/** The API carries the banner's kind, not its icon: the same ones the Jinja page picked. */
function bannerIcon(status: SystemStatus): string {
  const { kind } = status.banner;
  if (kind === "ok") return "check_circle";
  if (kind === "error") return "error";
  return status.collector?.state === "reconnecting" && !status.collector.stale ? "sync_problem" : "warning";
}

function botLine(bot: NonNullable<SystemStatus["bot"]>): string {
  if (bot.status === "ok") return "Bot de alertas: conectado";
  if (bot.status === "needs_start") return "Bot de alertas: abra o bot no Telegram e toque em Iniciar";
  if (bot.status === "disabled") return "Bot de alertas: desativado (NOTIFIER=log)";
  return bot.detail ? `Bot de alertas: erro (${bot.detail})` : "Bot de alertas: erro";
}

export function StatusPage() {
  const query = useIngestionStatus();
  const enter = useEnter();
  const status = query.data;

  if (!status) {
    return (
      <div className="list-page">
        <h1>Status</h1>
        {query.isError && (
          <p className="error" role="alert">
            <Icon name="error" /> Não foi possível carregar o status
          </p>
        )}
      </div>
    );
  }

  const now = new Date();
  const { collector, enrich, bot, channels, failures } = status;
  const silentCount = channels.filter((c) => c.silent).length;

  return (
    <div className="list-page">
      <h1>Status</h1>
      <motion.section
        className={`health health-${status.banner.kind}`}
        aria-label="Situação do coletor"
        role="status"
        {...enter}
      >
        <Icon name={bannerIcon(status)} />
        <div>
          <p className="health-title">{status.banner.title}</p>
          <p className="health-detail">{status.banner.detail}</p>
        </div>
      </motion.section>

      <section className="status-card" aria-labelledby="collector-title">
        <h2 id="collector-title" className="section-title">
          Coletor
        </h2>
        {collector ? (
          <dl className="kv">
            <div className="kv-row">
              <dt>
                <Icon name="sync_alt" />
                Conexão
              </dt>
              <dd>
                <span className={`chip small ${collector.state === "fatal" ? "flag-error" : "state-on"}`}>
                  {STATE_PT[collector.state]}
                </span>
                {collector.reason && <> <span>{collector.reason}</span></>}
              </dd>
            </div>
            <div className="kv-row">
              <dt>
                <Icon name="schedule" />
                Último sinal
              </dt>
              <dd>
                {localDateTime(new Date(collector.last_seen_at), true)}{" "}
                <span className="muted">({ago(new Date(collector.last_seen_at), now)})</span>
                {collector.stale && <> <span className="chip small flag-error">desatualizado</span></>}
              </dd>
            </div>
            <div className="kv-row">
              <dt>
                <Icon name="mail" />
                Mensagens lidas
              </dt>
              <dd>
                {collector.messages_seen} {plural(collector.messages_seen, "mensagem", "mensagens")}
              </dd>
            </div>
            <div className="kv-row">
              <dt>
                <Icon name="notifications_active" />
                Alertas
              </dt>
              <dd>
                {collector.alerts_sent} {plural(collector.alerts_sent, "alerta enviado", "alertas enviados")}
              </dd>
            </div>
          </dl>
        ) : (
          <p className="status-line">
            <span className="chip small flag-error">coletor nunca rodou</span>
          </p>
        )}
        <p className="status-line muted">
          {enrich.last_run_at
            ? `Enriquecimento de links: última execução ${ago(new Date(enrich.last_run_at), now)}; ${enrich.pending} pendentes, ${enrich.blocked} bloqueados`
            : "Enriquecimento de links: ainda não executado"}
        </p>
        {bot && <p className="status-line muted">{botLine(bot)}</p>}
      </section>

      <section aria-labelledby="channels-title">
        <h2 id="channels-title" className="section-title">
          Canais
        </h2>
        {channels.length > 0 ? (
          <>
            <p className="status-card show-compact">
              <strong>
                {channels.length} {plural(channels.length, "canal", "canais")}, {silentCount}{" "}
                {plural(silentCount, "silencioso", "silenciosos")}
              </strong>
            </p>
            <div className="table-wrap hide-compact">
              <table className="data">
                <thead>
                  <tr>
                    <th>Canal</th>
                    <th>Última mensagem</th>
                    <th>
                      <span className="sr-only">Situação</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {channels.map((c, i) => (
                    <tr key={`${c.name}-${i}`}>
                      <td>{c.name}</td>
                      <td>
                        {c.last_message_at ? (
                          <>
                            {localDateTime(new Date(c.last_message_at))}{" "}
                            <span className="muted">({ago(new Date(c.last_message_at), now)})</span>
                          </>
                        ) : (
                          <span className="muted">nenhuma</span>
                        )}
                      </td>
                      <td>
                        {c.silent && (
                          <span className="chip small flag-error">silencioso (&gt; {c.silent_after_hours} h)</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        ) : (
          <div className="empty empty-compact">
            <Icon name="campaign" />
            <p className="empty-title">Nenhum canal ativo</p>
            <p className="muted">Adicione um canal de ofertas para o coletor começar a ler.</p>
            <Link className="button border" to="/channels">
              <Icon name="add" />
              <span>Adicionar canal</span>
            </Link>
          </div>
        )}
      </section>

      <section aria-labelledby="failures-title">
        <h2 id="failures-title" className="section-title">
          Falhas recentes
        </h2>
        {failures.length > 0 ? (
          <div className="table-wrap">
            <table className="data">
              <thead>
                <tr>
                  <th>Quando</th>
                  <th>Desejo</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {failures.map((f, i) => (
                  <tr key={`${f.at}-${i}`}>
                    <td>{localDateTime(new Date(f.at))}</td>
                    <td>{f.wish}</td>
                    <td>
                      <span className={`chip small status-${f.status}`}>{FAILURE_PT[f.status] ?? f.status}</span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="empty empty-compact">
            <Icon name="check_circle" />
            <p className="empty-title">Nenhuma falha recente</p>
            <p className="muted">Alertas que falharem ao enviar aparecem aqui.</p>
          </div>
        )}
      </section>
    </div>
  );
}
