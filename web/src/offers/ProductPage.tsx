import { Link, useParams, useSearchParams } from "react-router-dom";

import { ApiError } from "../api/errors";
import { Icon } from "../components/Icon";
import { PressLink } from "../components/PressLink";
import { PriceChart } from "../components/PriceChart";
import { Sparkline } from "../components/Sparkline";
import { formatPrice } from "../lib/format";
import { relativeTime } from "../lib/relativeTime";
import { RevealItem } from "./Reveal";
import { dateText, dateTimeText } from "./format";
import { type Product, RANGES, type Range, useProduct } from "./hooks";

const DASH = "—";
const DEFAULT_RANGE: Range = "90";

const VERDICTS = {
  below: ["trending_down", "abaixo da média"],
  average: ["trending_flat", "na média"],
  above: ["trending_up", "acima da média"],
  unknown: ["info", "Poucos dados para comparar"],
} as const;

export function parseRange(raw: string | null): Range {
  return RANGES.some(([key]) => key === raw) ? (raw as Range) : DEFAULT_RANGE;
}

/** The product page: price insight, range switch, chart, stores and the latest offers. */
export function ProductPage() {
  const { channelId = "", messageId = "" } = useParams();
  const [params] = useSearchParams();
  const range = parseRange(params.get("range"));
  const product = useProduct(channelId, messageId, range);

  if (product.isPending) {
    return (
      <div className="product-page">
        <p role="status" className="muted">
          Carregando o produto…
        </p>
      </div>
    );
  }
  if (product.isError) {
    const missing = product.error instanceof ApiError && product.error.status === 404;
    return (
      <div className="product-page">
        <div className="empty" role="alert">
          <Icon name={missing ? "search_off" : "error"} />
          <p className="empty-title">{missing ? product.error.message : "Não foi possível carregar o produto."}</p>
          {missing ? (
            <Link className="button border" to="/">
              Voltar às ofertas
            </Link>
          ) : (
            <button type="button" className="border" onClick={() => void product.refetch()}>
              Tentar de novo
            </button>
          )}
        </div>
      </div>
    );
  }
  return <ProductView product={product.data} range={range} />;
}

function ProductView({ product, range }: { product: Product; range: Range }) {
  const now = new Date();
  const { stats, insight } = product;
  const [icon, verdict] = VERDICTS[insight.verdict];
  const many = product.stores.length > 1;
  return (
    <div className="product-page">
      <header className="product-head">
        <div className="product-title">
          <h1>{product.title}</h1>
        </div>
        <p className="muted product-limit">Menor preço entre as lojas</p>
      </header>

      <section id="chart-block" className="chart-block" aria-label="Preços">
        <div className={`insight insight-${insight.verdict}`} role="status">
          <Icon name={icon} />
          <div className="insight-body">
            {stats.current_cents !== null ? (
              <>
                <p className="insight-label">Preço atual</p>
                <p className="insight-main">
                  <strong className="insight-price">{formatPrice(stats.current_cents)}</strong>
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
              to={{ search: key === DEFAULT_RANGE ? "" : `?range=${key}` }}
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
          <span className="key-line" aria-hidden="true" />
          menor preço do dia
          <span className="key-avg" aria-hidden="true" />
          média do período
        </p>
      </section>

      {!product.other_stores ? (
        <p className="muted">
          Não encontrei este produto em outras lojas. Só aparecem aqui produtos com um código de modelo no título (como
          U34G4C ou VG27AQME5F), e só quando o código identifica um modelo e não uma família inteira.
        </p>
      ) : null}

      {product.stores.length > 0 ? (
        <section aria-labelledby="stores-title">
          <h2 id="stores-title" className="section-title">
            Por loja
          </h2>
          <ul className="store-list">
            {product.stores.map((row, i) => (
              <RevealItem key={row.store} index={i} className={`alert-card store-row${row.cheapest_now ? " store-cheapest" : ""}`}>
                <p className="store-head">
                  <span className="chip small store-chip" data-store={row.store}>
                    {row.store_name}
                  </span>
                  {row.cheapest_now && many ? <span className="chip small tonal-chip">mais barato agora</span> : null}
                </p>
                <p className="store-price">{formatPrice(row.latest_cents)}</p>
                <p className="store-meta">
                  menor {formatPrice(row.lowest_cents)} em {dateText(row.lowest_at)} · {row.offers}{" "}
                  {row.offers === 1 ? "oferta" : "ofertas"} · última {relativeTime(new Date(row.last_seen_at), now)}
                </p>
                {row.offers >= 2 ? (
                  <div className="store-spark">
                    <Sparkline values={row.history_cents} />
                  </div>
                ) : null}
                {row.link ? (
                  <PressLink className="button small" href={row.link} rel="noopener noreferrer" target="_blank">
                    <Icon name="open_in_new" />
                    <span>Abrir</span>
                  </PressLink>
                ) : null}
              </RevealItem>
            ))}
          </ul>
        </section>
      ) : null}

      {product.offers.length > 0 ? (
        <section aria-labelledby="offers-title">
          <h2 id="offers-title" className="section-title">
            Ofertas
          </h2>
          <ul className="offer-history">
            {product.offers.map((offer, i) => (
              <RevealItem key={`${offer.channel_id}:${offer.message_id}`} index={i}>
                <span className="chip small store-chip" data-store={offer.store}>
                  {offer.store_name}
                </span>
                <strong className="offer-history-price">{formatPrice(offer.price_cents)}</strong>
                <time className="muted" dateTime={offer.at}>
                  {dateTimeText(offer.at)}
                </time>
                {offer.link ? (
                  <PressLink
                    className="button small border"
                    href={offer.link}
                    rel="noopener noreferrer"
                    target="_blank"
                    aria-label={`Abrir a oferta da ${offer.store_name}`}
                  >
                    <Icon name="open_in_new" />
                    <span>Abrir</span>
                  </PressLink>
                ) : null}
              </RevealItem>
            ))}
          </ul>
        </section>
      ) : null}
    </div>
  );
}
