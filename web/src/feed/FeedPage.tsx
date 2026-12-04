import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";

import { Button } from "../components/Button";
import { FilterSheet } from "./FilterSheet";
import { NewBanner } from "./NewBanner";
import { OfferCard } from "./OfferCard";
import { type FeedFilters, activeCount, parseFilters, serializeFilters } from "./filters";
import { useFeed, useFilterOptions, useNewCount } from "./hooks";

const SEARCH_DEBOUNCE_MS = 400;

export function FeedPage() {
  const [params, setParams] = useSearchParams();
  const filters = useMemo(() => parseFilters(params), [params]);
  const client = useQueryClient();
  const feed = useFeed(filters);
  const options = useFilterOptions();
  const [sheet, setSheet] = useState(false);
  const [search, setSearch] = useState(filters.q);
  const sentinel = useRef<HTMLDivElement>(null);

  const since = feed.data?.pages[0]?.newest_cursor;
  const fresh = useNewCount(filters, since);

  const trigger = useRef<HTMLButtonElement>(null);
  const latest = useRef(filters);
  useEffect(() => {
    latest.current = filters;
  });

  const closeSheet = () => {
    setSheet(false);
    trigger.current?.focus(); // back to the button that opened it
  };
  const apply = (next: FeedFilters) => {
    setParams(serializeFilters(next), { replace: true });
    closeSheet();
  };

  // The search box follows the URL (back navigation, links) ...
  const [seenQ, setSeenQ] = useState(filters.q);
  if (seenQ !== filters.q) {
    setSeenQ(filters.q);
    setSearch(filters.q);
  }
  // ... and writes to it after a pause, on top of the filters as they are then, not as they were.
  useEffect(() => {
    if (search.trim() === latest.current.q) return;
    const timer = setTimeout(() => {
      setParams(serializeFilters({ ...latest.current, q: search.trim() }), { replace: true });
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

  function showNew() {
    window.scrollTo({ top: 0, behavior: "smooth" });
    // Back to the first page only; its newest_cursor restarts the count from now.
    void client.resetQueries({ queryKey: ["feed"] });
  }

  const pages = feed.data?.pages ?? [];
  const active = activeCount(filters);

  return (
    <main className="mx-auto grid max-w-3xl grid-cols-[minmax(0,1fr)] gap-4 p-4">
      <NewBanner count={fresh.data?.count ?? 0} capped={fresh.data?.capped ?? false} onShow={showNew} />
      <div className="flex items-center gap-3">
        <input
          type="search"
          aria-label="Buscar ofertas"
          placeholder="Buscar ofertas"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          className="min-h-12 min-w-0 flex-1 rounded-[var(--shape-full)] bg-surface-container px-5 text-[length:var(--type-body-lg)]"
        />
        <Button ref={trigger} variant="tonal" className="shrink-0" onClick={() => setSheet(true)}>
          {active > 0 ? `Filtros (${active})` : "Filtros"}
        </Button>
      </div>

      {feed.isPending ? (
        <p role="status" className="p-6 text-center text-on-surface-variant">Carregando ofertas…</p>
      ) : feed.isError ? (
        <p role="alert" className="p-6 text-center">
          Não foi possível carregar as ofertas.{" "}
          <Button variant="text" onClick={() => void feed.refetch()}>Tentar de novo</Button>
        </p>
      ) : pages.every((p) => p.items.length === 0) ? (
        <p className="p-6 text-center text-on-surface-variant">Nenhuma oferta encontrada.</p>
      ) : (
        <ul className="m-0 grid list-none gap-3 p-0">
          {pages.flatMap((page, pageIndex) =>
            page.items.map((card, i) => (
              <OfferCard
                key={`${card.channel_id}:${card.message_id}`}
                card={card}
                stagger={pageIndex === 0 ? i : null}
              />
            )),
          )}
        </ul>
      )}
      <div ref={sentinel} aria-hidden="true" />
      {isFetchingNextPage ? (
        <p role="status" className="p-4 text-center text-on-surface-variant">Carregando mais…</p>
      ) : null}

      <FilterSheet
        open={sheet}
        filters={filters}
        options={options.data}
        onApply={apply}
        onClose={closeSheet}
      />
    </main>
  );
}
