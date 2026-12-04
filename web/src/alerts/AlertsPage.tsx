import { Link } from "react-router-dom";

import { Icon } from "../components/Icon";
import { AlertCard } from "./AlertCard";
import { useAlerts } from "./hooks";

/** `/alerts`: the signed-in user's alert history, newest first, loaded page by page. */
export function AlertsPage() {
  const alerts = useAlerts();
  const { hasNextPage, isFetchingNextPage, fetchNextPage } = alerts;
  const pages = alerts.data?.pages ?? [];
  const empty = pages.every((p) => p.items.length === 0);

  return (
    <div className="list-page">
      <h1>Alertas</h1>
      {alerts.isPending ? (
        <p role="status" className="muted">
          Carregando alertas…
        </p>
      ) : alerts.isError ? (
        <div className="empty" role="alert">
          <Icon name="error" />
          <p className="empty-title">Não foi possível carregar os alertas.</p>
          <button type="button" className="border" onClick={() => void alerts.refetch()}>
            Tentar de novo
          </button>
        </div>
      ) : empty ? (
        <div className="empty">
          <Icon name="notifications_off" />
          <p className="empty-title">Nenhum alerta ainda</p>
          <p className="muted">Quando uma oferta combinar com um desejo, o alerta aparece aqui.</p>
          <Link className="button border" to="/wishes">
            <Icon name="favorite" />
            <span>Ver desejos</span>
          </Link>
        </div>
      ) : (
        <>
          <ul className="alert-list">
            {pages.flatMap((page, pageIndex) =>
              page.items.map((alert, i) => (
                <AlertCard
                  key={`${alert.channel_id}:${alert.message_id}:${alert.wish_id}:${alert.created_at}`}
                  alert={alert}
                  stagger={pageIndex === 0 ? i : null}
                />
              )),
            )}
          </ul>
          {hasNextPage ? (
            <button
              type="button"
              className={`tonal load-more${alerts.isFetchNextPageError ? " is-error" : ""}`}
              disabled={isFetchingNextPage}
              onClick={() => void fetchNextPage()}
            >
              {isFetchingNextPage ? (
                <progress className="circle small" aria-label="Carregando" />
              ) : alerts.isFetchNextPageError ? (
                <span>Falha ao carregar. Tentar de novo</span>
              ) : (
                <span>Carregar mais</span>
              )}
            </button>
          ) : (
            <p className="load-end muted">Fim da lista</p>
          )}
        </>
      )}
    </div>
  );
}
