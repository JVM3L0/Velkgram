import { AnimatePresence, motion } from "motion/react";
import { useEffect, useRef, useState } from "react";

import type { Filters } from "../api/types";
import { Button } from "../components/Button";
import { Chip } from "../components/Chip";
import { Field } from "../components/Field";
import { parseReais, reaisText } from "../lib/format";
import { useMotion } from "../motion/useMotion";
import { type FeedFilters, NO_FILTERS } from "./filters";

interface Props {
  open: boolean;
  filters: FeedFilters;
  options: Filters | undefined;
  onApply: (next: FeedFilters) => void;
  onClose: () => void;
}

/** A bottom sheet on small screens: a scrim on the effects spring, the panel on the spatial one. */
export function FilterSheet({ open, filters, options, onApply, onClose }: Props) {
  const { transition, distance } = useMotion();
  return (
    <AnimatePresence>
      {open ? (
        <motion.div key="sheet" className="fixed inset-0 z-30">
          <motion.div
            className="absolute inset-0 bg-black/40"
            onClick={onClose}
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={transition("effects", "default")}
          />
          <motion.div
            role="dialog"
            aria-modal="true"
            aria-label="Filtros"
            className="absolute inset-x-0 bottom-0 mx-auto max-h-[85dvh] max-w-xl overflow-y-auto rounded-t-[var(--shape-xl)] bg-surface-container-high p-6"
            initial={{ y: distance(480), opacity: distance(1) ? 1 : 0 }}
            animate={{ y: 0, opacity: 1 }}
            exit={{ y: distance(480), opacity: distance(1) ? 1 : 0 }}
            transition={transition("spatial", "default")}
          >
            <SheetBody filters={filters} options={options} onApply={onApply} onClose={onClose} />
          </motion.div>
        </motion.div>
      ) : null}
    </AnimatePresence>
  );
}

function SheetBody({ filters, options, onApply, onClose }: Omit<Props, "open">) {
  const [draft, setDraft] = useState(filters);
  const [min, setMin] = useState(reaisText(filters.min));
  const [max, setMax] = useState(reaisText(filters.max));
  const first = useRef<HTMLInputElement>(null);

  useEffect(() => {
    first.current?.focus();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const toggleStore = (key: string) =>
    setDraft((d) => ({
      ...d,
      stores: d.stores.includes(key) ? d.stores.filter((s) => s !== key) : [...d.stores, key],
    }));

  const apply = () => onApply({ ...draft, min: parseReais(min), max: parseReais(max) });

  return (
    <div className="grid gap-5">
      <h2 className="text-[length:var(--type-title-lg)] font-medium">Filtros</h2>
      <div className="grid grid-cols-[minmax(0,1fr)_minmax(0,1fr)] gap-3">
        <Field ref={first} label="Preço mínimo (R$)" inputMode="decimal" value={min} onChange={(e) => setMin(e.target.value)} />
        <Field label="Preço máximo (R$)" inputMode="decimal" value={max} onChange={(e) => setMax(e.target.value)} />
      </div>
      <Chip selected={draft.priced} onClick={() => setDraft((d) => ({ ...d, priced: !d.priced }))}>
        Só com preço
      </Chip>
      {options && options.stores.length > 0 ? (
        <fieldset className="grid gap-2">
          <legend className="mb-1 text-[length:var(--type-label-lg)] text-on-surface-variant">Lojas</legend>
          <div className="flex flex-wrap gap-2">
            {options.stores.map((s) => (
              <Chip key={s.key} selected={draft.stores.includes(s.key)} onClick={() => toggleStore(s.key)}>
                {s.name}
              </Chip>
            ))}
          </div>
        </fieldset>
      ) : null}
      {options && options.channels.length > 0 ? (
        <label className="grid gap-1 text-[length:var(--type-label-lg)] text-on-surface-variant">
          Canal
          <select
            className="min-h-12 rounded-[var(--shape-sm)] border border-outline bg-transparent px-3 text-on-surface"
            value={draft.channel ?? ""}
            onChange={(e) => setDraft((d) => ({ ...d, channel: e.target.value || null }))}
          >
            <option value="">Todos</option>
            {options.channels.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>
        </label>
      ) : null}
      <div className="flex justify-between gap-3">
        <Button variant="text" onClick={() => onApply({ ...NO_FILTERS, q: filters.q })}>
          Limpar
        </Button>
        <Button onClick={apply}>Aplicar</Button>
      </div>
    </div>
  );
}
