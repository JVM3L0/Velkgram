import { useEffect, useRef } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";

import { Icon } from "../components/Icon";
import { PriceChart } from "../components/PriceChart";
import { ToTop } from "../feed/ToTop";
import { formatPrice } from "../lib/format";
import { useDeleteWish, useMatches, useProduct, useRetro, useWish } from "./hooks";
import { MatchCard } from "./MatchCard";
import type { RangeKey, WishProduct } from "./types";

const RANGES: [RangeKey, string][] = [
  ["30", "30 dias"],
  ["90", "90 dias"],
  ["all", "Tudo"],
];
const VERDICTS = {
  below: ["trending_down", "abaixo da média"],
  average: ["trending_flat", "na média"],
  above: ["trending_up", "acima da média"],
  unknown: ["info", "Poucos dados para comparar"],
} as const;
const DASH = "—";

function Chart({ product, range, id }: { product: WishProduct; range: RangeKey; id: number }) {
  const { insight, stats } = product;
  const [icon, verdict] = VERDICTS[insight.verdict];
  const current = stats.current_cents;
  return (
    <section id="chart-block" className="chart-block" aria-label="Preços">
      <div className={`insight insight-${insight.verdict}`} role="status">
        <Icon name={icon} />
        <div className="insight-body">
          {current !== null ? (
            <>
              <p className="insight-label">Preço atual</p>
              <p className="insight-main">
                <strong className="insight-price">{formatPrice(current)}</strong>
                <span className="insight-verdict">{verdict}</span>
              </p>
            </>
          ) : (
            <p className="insight-main">
              <span className="insight-verdict">{verdict}</span>
            </p>
          )}
          {insight.average_cents !== null ? (
            <p className="insight-sub">Média do período: {formatPrice(insight.average_cents)}</p>
          ) : null}
        </div>
        <dl className="stats-mini">
          <div>
            <dt>Menor preço (sempre)</dt>
            <dd>{stats.lowest_cents === null ? DASH : formatPrice(stats.lowest_cents)}</dd>
          </div>
          <div>
            <dt>Ofertas</dt>
            <dd>{stats.offer_count ? stats.offer_count : DASH}</dd>
          </div>
        </dl>
      </div>
      <nav className="range-switch" aria-label="Período do gráfico">
        {RANGES.map(([key, label]) => (
          <Link
            key={key}
            to={`/wishes/${id}?range=${key}`}
            replace
            preventScrollReset
            aria-current={key === range ? "true" : undefined}
          >
            {label}
          </Link>
        ))}
      </nav>
      <PriceChart svg={product.chart_svg} />
      <p className="chart-key muted">
        <span className="key-line" aria-hidden="true"></span>menor preço do dia
        <span className="key-avg" aria-hidden="true"></span>média do período
        <span className="key-dash" aria-hidden="true"></span>seu alerta
      </p>
    </section>
  );
}

function RetroLine({ id, initial }: { id: string; initial: WishProduct["retro"] }) {
  const { status, retry } = useRetro(id, initial);
  if (status === undefined || status === "running") {
    return (
      <p id="retro-status" className="retro retro-running" role="status">
        <Icon name="progress_activity" />
        Buscando no histórico…
      </p>
    );
  }
  if (status === "done") {
    return (
      <p id="retro-status" className="retro retro-done" role="status">
        <Icon name="check_circle" />
        Histórico atualizado
      </p>
    );
  }
  return (
    <p id="retro-status" className="retro retro-failed" role="status">
      <Icon name="error" />
      Não foi possível buscar o histórico
      <button className="small border" type="button" disabled={retry.isPending} onClick={() => retry.mutate()}>
        Tentar de novo
      </button>
    </p>
  );
}

export function WishPage() {
  const { id } = useParams();
  const [params] = useSearchParams();
  const raw = params.get("range");
  const range: RangeKey = raw === "30" || raw === "all" ? raw : "90";
  const navigate = useNavigate();
  const wish = useWish(id);
  const product = useProduct(id, range);
  const matches = useMatches(id);
  const remove = useDeleteWish();
  const sentinel = useRef<HTMLDivElement>(null);

  const { hasNextPage, isFetchingNextPage, fetchNextPage } = matches;
  useEffect(() => {
    const node = sentinel.current;
    if (!node || !hasNextPage) return;
    const observer = new IntersectionObserver(
      (entries) => entries.some((e) => e.isIntersecting) && !isFetchingNextPage && void fetchNextPage(),
      { rootMargin: "600px" },
    );
    observer.observe(node);
    return () => observer.disconnect();
  }, [hasNextPage, isFetchingNextPage, fetchNextPage]);

  if (wish.isError) {
    return (
      <div className="empty" role="alert">
        <Icon name="error" />
        <p className="empty-title">{(wish.error as Error).message}</p>
        <Link className="button border" to="/wishes">
          Voltar aos desejos
        </Link>
      </div>
    );
  }
  const w = wish.data;
  if (!w) {
    return (
      <p role="status" className="sr-only">
        Carregando desejo…
      </p>
    );
  }

  function onRemove() {
    if (!window.confirm("Remover este desejo e o histórico de ofertas dele?")) return;
    remove.mutate(w!.id, { onSuccess: () => navigate("/wishes") });
  }

  const now = new Date();
  const pages = matches.data?.pages ?? [];
  const empty = pages.every((p) => p.items.length === 0);

  return (
    <div className="product-page">
      <header className="product-head">
        <div className="product-title">
          <h1>{w.name}</h1>
          <span className={`chip small ${w.enabled ? "state-on" : "state-off"}`}>{w.enabled ? "ativo" : "pausado"}</span>
        </div>
        {w.required_terms.length > 0 ? (
          <p className="product-terms">
            <span className="terms-label">Termos:</span>
            {w.required_terms.map((term, i) => (
              <span key={`${i}:${term}`} className="chip small tonal-chip">
                {term}
              </span>
            ))}
          </p>
        ) : null}
        {w.excluded_terms.length > 0 ? (
          <p className="product-terms">
            <span className="terms-label">Ignorar:</span>
            {w.excluded_terms.map((term, i) => (
              <span key={`${i}:${term}`} className="chip small flag-error">
                <s>{term}</s>
              </span>
            ))}
          </p>
        ) : null}
        <p className="muted product-limit">Alerta até {formatPrice(w.max_price_cents)}</p>
        <div className="product-actions">
          <Link className="button border" to={`/wishes/${w.id}/edit`}>
            <Icon name="edit" />
            <span>Editar</span>
          </Link>
          <button className="border" type="button" disabled={remove.isPending} onClick={onRemove}>
            <Icon name="delete" />
            <span>Remover</span>
          </button>
        </div>
        {remove.isError ? (
          <p className="error" role="alert">
            <Icon name="error" /> {remove.error.message}
          </p>
        ) : null}
      </header>

      {product.data ? (
        <Chart product={product.data} range={range} id={w.id} />
      ) : product.isError ? (
        <div className="empty" role="alert">
          <Icon name="error" />
          <p className="empty-title">Não foi possível carregar o gráfico.</p>
          <button type="button" className="border" onClick={() => void product.refetch()}>
            Tentar de novo
          </button>
        </div>
      ) : (
        <p role="status" className="sr-only">
          Carregando preços…
        </p>
      )}

      <div className="retro-line">
        {product.data ? (
          <RetroLine id={String(w.id)} initial={product.data.retro} />
        ) : (
          <p id="retro-status" className="retro retro-running" role="status">
            <Icon name="progress_activity" />
            Buscando no histórico…
          </p>
        )}
      </div>

      <section aria-labelledby="matches-title">
        <h2 id="matches-title" className="section-title">
          Ofertas
        </h2>
        <span id="source-retro-desc" className="sr-only">
          Encontrada na busca retroativa ao criar ou editar o desejo
        </span>
        <span id="source-live-desc" className="sr-only">
          Recebida em tempo real
        </span>
        <div id="matches" className="feed feed-list">
          {matches.isPending ? (
            <p role="status" className="sr-only">
              Carregando ofertas…
            </p>
          ) : matches.isError && pages.length === 0 ? (
            <div className="empty" role="alert">
              <Icon name="error" />
              <p className="empty-title">Não foi possível carregar as ofertas.</p>
              <button type="button" className="border" onClick={() => void matches.refetch()}>
                Tentar de novo
              </button>
            </div>
          ) : (
            pages.flatMap((page, pageIndex) =>
              page.items.map((m, i) => (
                <MatchCard
                  key={`${m.channel_id}:${m.message_id}`}
                  match={m}
                  now={now}
                  stagger={pageIndex === 0 ? i : null}
                />
              )),
            )
          )}
        </div>
        <div ref={sentinel} aria-hidden="true" />
        {hasNextPage ? (
          <button
            type="button"
            className={`tonal load-more${matches.isFetchNextPageError ? " is-error" : ""}`}
            disabled={isFetchingNextPage}
            onClick={() => void fetchNextPage()}
          >
            {isFetchingNextPage ? (
              <progress className="circle small" aria-label="Carregando" />
            ) : matches.isFetchNextPageError ? (
              <span>Falha ao carregar. Tentar de novo</span>
            ) : (
              <span>Carregar mais</span>
            )}
          </button>
        ) : !empty ? (
          <p className="load-end muted">Fim da lista</p>
        ) : null}
        {matches.isSuccess && empty ? (
          <div className="empty">
            <Icon name="manage_search" />
            <p className="empty-title">Nenhuma oferta ainda</p>
            <p className="muted">Quando uma oferta combinar com este desejo, ela aparece aqui.</p>
          </div>
        ) : null}
      </section>
      <ToTop />
    </div>
  );
}
