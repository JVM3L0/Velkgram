import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { Icon } from "../components/Icon";
import { FiltersForm, type View } from "./FiltersForm";
import { LivePill } from "./LivePill";
import { PullIndicator } from "./PullIndicator";
import { usePullToRefresh } from "./usePullToRefresh";
import { OfferCard } from "./OfferCard";
import { SkeletonCards } from "./SkeletonCards";
import { ToTop } from "./ToTop";
import { type FeedFilters, parseFilters, serializeFilters } from "./filters";
import { useFeed, useFilterOptions, useNewCount } from "./hooks";

const SEARCH_DEBOUNCE_MS = 400;

export function FeedPage() {
  const [params, setParams] = useSearchParams();
  const filters = useMemo(() => parseFilters(params), [params]);
  const view: View = params.get("view") === "list" ? "list" : "cards";
  const client = useQueryClient();
  const feed = useFeed(filters);
  const options = useFilterOptions();
  const [search, setSearch] = useState(filters.q);
  const sentinel = useRef<HTMLDivElement>(null);

  const since = feed.data?.pages[0]?.newest_cursor;
  const fresh = useNewCount(filters, since);

  const write = (next: FeedFilters, nextView: View = view) => {
    const out = serializeFilters(next);
    if (nextView === "list") out.set("view", "list");
    setParams(out, { replace: true });
  };

  // The search box follows the URL (back navigation, links) ...
  const [seenQ, setSeenQ] = useState(filters.q);
  if (seenQ !== filters.q) {
    setSeenQ(filters.q);
    setSearch(filters.q);
  }
  // ... and writes to it after a pause, on top of the filters as they are then, not as they were.
  const latest = useRef({ filters, view });
  useEffect(() => {
    latest.current = { filters, view };
  });
  useEffect(() => {
    if (search.trim() === latest.current.filters.q) return;
    const timer = setTimeout(() => {
      const { filters: current, view: currentView } = latest.current;
      const out = serializeFilters({ ...current, q: search.trim() });
      if (currentView === "list") out.set("view", "list");
      setParams(out, { replace: true });
    }, SEARCH_DEBOUNCE_MS);
    return () => clearTimeout(timer);
  }, [search, setParams]);

  const { hasNextPage, isFetchingNextPage, fetchNextPage } = feed;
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

  const pullState = usePullToRefresh(() => client.resetQueries({ queryKey: ["feed"] }));

  function showNew() {
    window.scrollTo({ top: 0, behavior: "smooth" });
    // Back to the first page only; its newest_cursor restarts the count from now.
    void client.resetQueries({ queryKey: ["feed"] });
  }

  const pages = feed.data?.pages ?? [];
  const now = new Date();
  const empty = pages.every((p) => p.items.length === 0);

  return (
    <div className="feed-page">
      <PullIndicator {...pullState} />
      <h1>Ofertas</h1>
      <nav className="tabs feed-tabs" aria-label="Seções do feed">
        <Link to="/" className="active" aria-current="page">
          <Icon name="sell" />
          <span>Ofertas</span>
        </Link>
        <Link to="/cupons">
          <Icon name="confirmation_number" />
          <span>Cupons</span>
        </Link>
      </nav>

      <FiltersForm
        filters={filters}
        options={options.data}
        view={view}
        search={search}
        onSearch={setSearch}
        onChange={(next) => write(next)}
        onView={(v) => write(filters, v)}
      />

      <section id="results" className="results" aria-label="Resultados">
        <LivePill count={fresh.data?.count ?? 0} capped={fresh.data?.capped ?? false} onShow={showNew} />
        <div id="feed" className={`feed feed-${view}`}>
          {feed.isPending ? (
            <>
              <p role="status" className="sr-only">
                Carregando ofertas…
              </p>
              <SkeletonCards />
            </>
          ) : feed.isError ? (
            <div className="empty" role="alert">
              <Icon name="error" />
              <p className="empty-title">Não foi possível carregar as ofertas.</p>
              <button type="button" className="border" onClick={() => void feed.refetch()}>
                Tentar de novo
              </button>
            </div>
          ) : empty ? (
            <div className="empty">
              <Icon name="search_off" />
              <p className="empty-title">Nenhuma oferta encontrada</p>
              <p className="muted">Ajuste a busca ou limpe os filtros para ver mais ofertas.</p>
              <Link className="button border" to="/">
                Limpar filtros
              </Link>
            </div>
          ) : (
            pages.flatMap((page, pageIndex) =>
              page.items.map((card, i) => (
                <OfferCard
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
            className={`tonal load-more${feed.isFetchNextPageError ? " is-error" : ""}`}
            disabled={isFetchingNextPage}
            onClick={() => void fetchNextPage()}
          >
            {isFetchingNextPage ? (
              <progress className="circle small" aria-label="Carregando" />
            ) : feed.isFetchNextPageError ? (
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
