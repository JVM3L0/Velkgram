import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { Icon } from "../components/Icon";
import { PullIndicator } from "../feed/PullIndicator";
import { SkeletonCards } from "../feed/SkeletonCards";
import { ToTop } from "../feed/ToTop";
import { usePullToRefresh } from "../feed/usePullToRefresh";
import { CouponCard } from "./CouponCard";
import { CouponLivePill } from "./CouponLivePill";
import { parseCouponFilters, serializeCouponFilters } from "./couponFilters";
import { type CouponFilters, useCouponStores, useCoupons, useNewCoupons } from "./hooks";

const SEARCH_DEBOUNCE_MS = 400;

/** The coupons tab: search, store chips, "só ativos", copyable codes and the live count. */
export function CouponsPage() {
  const [params, setParams] = useSearchParams();
  const filters = useMemo(() => parseCouponFilters(params), [params]);
  const client = useQueryClient();
  const coupons = useCoupons(filters);
  const storeOptions = useCouponStores();
  const [search, setSearch] = useState(filters.q);
  const sentinel = useRef<HTMLDivElement>(null);

  const since = coupons.data?.pages[0]?.newest_cursor;
  const fresh = useNewCoupons(filters, since);

  const write = (next: CouponFilters) => setParams(serializeCouponFilters(next), { replace: true });

  // The search box follows the URL (back navigation, links) ...
  const [seenQ, setSeenQ] = useState(filters.q);
  if (seenQ !== filters.q) {
    setSeenQ(filters.q);
    setSearch(filters.q);
  }
  // ... and writes to it after a pause, on top of the filters as they are then, not as they were.
  const latest = useRef(filters);
  useEffect(() => {
    latest.current = filters;
  });
  useEffect(() => {
    if (search.trim() === latest.current.q) return;
    const timer = setTimeout(() => {
      setParams(serializeCouponFilters({ ...latest.current, q: search.trim() }), { replace: true });
    }, SEARCH_DEBOUNCE_MS);
    return () => clearTimeout(timer);
  }, [search, setParams]);

  const { hasNextPage, isFetchingNextPage, fetchNextPage } = coupons;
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

  const pullState = usePullToRefresh(() => client.resetQueries({ queryKey: ["coupons"] }));

  function showNew() {
    window.scrollTo({ top: 0, behavior: "smooth" });
    // Back to the first page only; its newest_cursor restarts the count from now.
    void client.resetQueries({ queryKey: ["coupons"] });
  }

  // A store from the URL the API does not list (no coupons from it now) stays selectable.
  const known = storeOptions.data ?? [];
  const options = [...known, ...filters.stores.filter((s) => !known.some((k) => k.key === s)).map((s) => ({ key: s, name: s }))];
  const toggleStore = (key: string) =>
    write({
      ...filters,
      stores: filters.stores.includes(key) ? filters.stores.filter((s) => s !== key) : [...filters.stores, key],
    });

  const pages = coupons.data?.pages ?? [];
  const now = new Date();
  const empty = pages.every((p) => p.items.length === 0);
  const hasFilters = filters.q !== "" || filters.stores.length > 0;

  return (
    <div className="feed-page coupons-page">
      <PullIndicator {...pullState} />
      <h1>Cupons</h1>
      <nav className="tabs feed-tabs" aria-label="Seções do feed">
        <Link to="/">
          <Icon name="sell" />
          <span>Ofertas</span>
        </Link>
        <Link to="/cupons" className="active" aria-current="page">
          <Icon name="confirmation_number" />
          <span>Cupons</span>
        </Link>
      </nav>

      <form id="coupon-filters" className="coupon-filters" onSubmit={(e) => e.preventDefault()}>
        <div className="field prefix border filters-search">
          <Icon name="search" />
          <input
            type="search"
            id="q"
            name="q"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Buscar por código, título ou loja"
            aria-label="Buscar cupons"
            enterKeyHint="search"
          />
        </div>
        {options.length > 0 ? (
          <div className="filter-group" role="group" aria-labelledby="stores-label">
            <p id="stores-label" className="filter-label">
              Lojas
            </p>
            <div className="chip-row">
              {options.map((s) => (
                <label key={s.key} className="chip">
                  <input type="checkbox" checked={filters.stores.includes(s.key)} onChange={() => toggleStore(s.key)} />
                  <span>{s.name}</span>
                </label>
              ))}
            </div>
          </div>
        ) : null}
        <label className="switch filter-switch">
          <input
            type="checkbox"
            checked={filters.active}
            onChange={(e) => write({ ...filters, active: e.target.checked })}
          />
          <span>Só ativos</span>
        </label>
      </form>

      <section id="results" className="results" aria-label="Cupons">
        <CouponLivePill count={fresh.data?.count ?? 0} capped={fresh.data?.capped ?? false} onShow={showNew} />
        <div id="feed" className="feed feed-cards coupon-feed">
          {coupons.isPending ? (
            <>
              <p role="status" className="sr-only">
                Carregando cupons…
              </p>
              <SkeletonCards />
            </>
          ) : coupons.isError ? (
            <div className="empty" role="alert">
              <Icon name="error" />
              <p className="empty-title">Não foi possível carregar os cupons.</p>
              <button type="button" className="border" onClick={() => void coupons.refetch()}>
                Tentar de novo
              </button>
            </div>
          ) : empty ? (
            <div className="empty">
              <Icon name="confirmation_number" />
              <p className="empty-title">Nenhum cupom por aqui.</p>
              {filters.active && !hasFilters ? (
                <>
                  <p className="muted">Os cupons ativos são os postados nas últimas 24 horas.</p>
                  <Link className="button border" to="/cupons?ativos=0">
                    Ver cupons antigos
                  </Link>
                </>
              ) : (
                <>
                  <p className="muted">Ajuste a busca ou limpe os filtros para ver mais cupons.</p>
                  <Link className="button border" to="/cupons">
                    Limpar filtros
                  </Link>
                </>
              )}
            </div>
          ) : (
            pages.flatMap((page, pageIndex) =>
              page.items.map((card, i) => (
                <CouponCard
                  key={`${card.channel_id}:${card.message_id}`}
                  card={card}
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
            className={`tonal load-more${coupons.isFetchNextPageError ? " is-error" : ""}`}
            disabled={isFetchingNextPage}
            onClick={() => void fetchNextPage()}
          >
            {isFetchingNextPage ? (
              <progress className="circle small" aria-label="Carregando" />
            ) : coupons.isFetchNextPageError ? (
              <span>Falha ao carregar. Tentar de novo</span>
            ) : (
              <span>Carregar mais</span>
            )}
          </button>
        ) : !empty ? (
          <p className="load-end muted">Fim da lista</p>
        ) : null}
      </section>
      <ToTop />
    </div>
  );
}
