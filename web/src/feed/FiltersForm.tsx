import { motion, useAnimationControls, useDragControls } from "motion/react";
import { type FormEvent, useRef, useState } from "react";

import type { Filters } from "../api/types";
import { Icon } from "../components/Icon";
import { parseReais, reaisText } from "../lib/format";
import { useCompact } from "../lib/useCompact";
import { useMotion } from "../motion/useMotion";
import { type FeedFilters, NO_FILTERS } from "./filters";

export type View = "cards" | "list";

interface Props {
  filters: FeedFilters;
  options: Filters | undefined;
  view: View;
  search: string;
  onSearch: (value: string) => void;
  onChange: (next: FeedFilters) => void;
  onView: (view: View) => void;
}

/**
 * The Jinja page's filter bar and panel. The panel is a modal bottom sheet on compact screens
 * and an inline block from 600 px (the stylesheet decides); either way a change applies at once.
 */
export function FiltersForm({ filters, options, view, search, onSearch, onChange, onView }: Props) {
  const panel = useRef<HTMLDialogElement>(null);
  const controls = useAnimationControls();
  const drag = useDragControls();
  const compact = useCompact();
  const { transition, reduced } = useMotion();
  const OFFSCREEN = 640; // px: far enough below the screen for any sheet

  // Compact screens: a bottom sheet that rises on the spatial spring and goes down the same way,
  // by the close button, the backdrop, Escape or a drag of the sheet itself.
  function openPanel() {
    const dialog = panel.current;
    if (!dialog) return;
    dialog.showModal();
    controls.set({ y: reduced ? 0 : OFFSCREEN });
    void controls.start({ y: 0, transition: transition("spatial", "default") });
  }
  async function closePanel() {
    const dialog = panel.current;
    if (!dialog?.open) return;
    if (compact) await controls.start({ y: reduced ? 0 : OFFSCREEN, transition: transition("spatial", "default") });
    dialog.close();
    controls.set({ y: 0 });
  }
  const set = (patch: Partial<FeedFilters>) => onChange({ ...filters, ...patch });
  const toggleStore = (key: string) =>
    set({
      stores: filters.stores.includes(key) ? filters.stores.filter((s) => s !== key) : [...filters.stores, key],
    });

  return (
    <form id="feed-filters" className="filters" onSubmit={(e) => e.preventDefault()}>
      <div className="filters-bar">
        <div className="field prefix border filters-search">
          <Icon name="search" />
          <input
            type="search"
            id="q"
            name="q"
            value={search}
            onChange={(e) => onSearch(e.target.value)}
            placeholder="Buscar ofertas"
            aria-label="Buscar ofertas"
            enterKeyHint="search"
          />
        </div>
        <button
          className="filters-open"
          type="button"
          aria-haspopup="dialog"
          onClick={openPanel}
        >
          <Icon name="tune" />
          <span>Filtros</span>
        </button>
        <div className="view-toggle" role="group" aria-label="Exibição">
          <label className="view-option">
            <input type="radio" name="view" value="list" checked={view === "list"} onChange={() => onView("list")} />
            <span>
              <Icon name="view_list" />
              Lista
            </span>
          </label>
          <label className="view-option">
            <input type="radio" name="view" value="cards" checked={view === "cards"} onChange={() => onView("cards")} />
            <span>
              <Icon name="grid_view" />
              Grade
            </span>
          </label>
        </div>
      </div>

      <motion.dialog
        ref={panel}
        id="filters-panel"
        className="filters-panel"
        aria-label="Filtros"
        animate={controls}
        drag={compact ? "y" : false}
        dragControls={drag}
        dragListener={false} // only the handle and the title drag it: the content keeps scrolling
        dragConstraints={{ top: 0, bottom: 0 }}
        dragElastic={{ top: 0, bottom: 0.7 }}
        dragMomentum={false}
        onDragEnd={(_, info) => {
          if (info.offset.y > 120 || info.velocity.y > 600) void closePanel();
          else void controls.start({ y: 0, transition: transition("spatial", "fast") });
        }}
        onCancel={(e) => {
          e.preventDefault(); // Escape: go down the same way as the other ways to close
          void closePanel();
        }}
        onClick={(e) => e.target === panel.current && void closePanel()}
      >
        <div className="filters-drag" onPointerDown={(e) => compact && drag.start(e)}>
          <div className="filters-grab" aria-hidden="true" />
        </div>
        <div className="filters-panel-head" onPointerDown={(e) => compact && e.target === e.currentTarget && drag.start(e)}>
          <h2>Filtros</h2>
          <button className="circle transparent" type="button" aria-label="Fechar filtros" onClick={() => void closePanel()}>
            <Icon name="close" />
          </button>
        </div>
        {options && options.stores.length > 0 ? (
          <div className="filter-group" role="group" aria-labelledby="stores-label">
            <p id="stores-label" className="filter-label">
              Lojas
            </p>
            <div className="chip-row">
              {options.stores.map((s) => (
                <label key={s.key} className="chip">
                  <input type="checkbox" checked={filters.stores.includes(s.key)} onChange={() => toggleStore(s.key)} />
                  <span>{s.name}</span>
                </label>
              ))}
            </div>
          </div>
        ) : null}
        <label className="switch filter-switch">
          <input type="checkbox" checked={filters.priced} onChange={(e) => set({ priced: e.target.checked })} />
          <span>Só com preço</span>
        </label>
        {options && options.channels.length > 0 ? (
          <div className="field label suffix border filter-channel">
            <select id="channel" value={filters.channel ?? ""} onChange={(e) => set({ channel: e.target.value || null })}>
              <option value="">Todos os canais</option>
              {options.channels.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
            <label htmlFor="channel">Canal</label>
            <Icon name="arrow_drop_down" />
          </div>
        ) : null}
        <div className="filter-prices">
          <PriceField id="min" label="Mínimo (R$)" cents={filters.min} onCommit={(min) => set({ min })} />
          <PriceField id="max" label="Máximo (R$)" cents={filters.max} onCommit={(max) => set({ max })} />
        </div>
        <button className="filters-done" type="button" onClick={() => void closePanel()}>
          Ver ofertas
        </button>
      </motion.dialog>
    </form>
  );
}

/** A price in reais, applied when the field loses focus or Enter is pressed; a bad value is said. */
function PriceField({ id, label, cents, onCommit }: { id: string; label: string; cents: number | null; onCommit: (c: number | null) => void }) {
  const [text, setText] = useState(reaisText(cents));
  const [seen, setSeen] = useState(cents);
  const [error, setError] = useState<string | null>(null);
  if (seen !== cents) {
    setSeen(cents);
    setText(reaisText(cents));
  }
  function commit(event?: FormEvent) {
    event?.preventDefault();
    if (!text.trim()) {
      setError(null);
      if (cents !== null) onCommit(null);
      return;
    }
    const value = parseReais(text);
    if (value === null) {
      setError("Informe um valor, como 1299,90");
      return;
    }
    setError(null);
    if (value !== cents) onCommit(value);
  }
  return (
    <div className={`field label border${error ? " invalid" : ""}`}>
      <input
        id={id}
        type="search"
        inputMode="decimal"
        autoComplete="off"
        placeholder=" "
        value={text}
        aria-invalid={error ? true : undefined}
        aria-describedby={error ? `${id}-error` : undefined}
        onChange={(e) => setText(e.target.value)}
        onBlur={() => commit()}
        onKeyDown={(e) => e.key === "Enter" && commit(e)}
      />
      <label htmlFor={id}>{label}</label>
      {error ? (
        <span id={`${id}-error`} className="error">
          {error}
        </span>
      ) : null}
    </div>
  );
}

export { NO_FILTERS };
