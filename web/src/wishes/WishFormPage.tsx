import { useMutation } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";

import { api } from "../api/client";
import { Icon } from "../components/Icon";
import { parseReais, reaisText } from "../lib/format";
import { useInvalidateWishes, useWish } from "./hooks";
import type { Wish } from "./types";

interface Values {
  name: string;
  required_terms: string;
  excluded_terms: string;
  max_price: string;
}

const lines = (raw: string) =>
  raw
    .split(/\r?\n/)
    .map((l) => l.trim())
    .filter(Boolean);

/** The new-wish form prefilled from the query string (the feed's "Acompanhar" link); only a valid price is kept. */
function prefill(params: URLSearchParams): Values {
  const terms = (key: string) =>
    params
      .getAll(key)
      .map((t) => t.trim())
      .filter(Boolean)
      .join("\n");
  const price = (params.get("max_price") ?? "").trim();
  return {
    name: (params.get("name") ?? "").trim(),
    required_terms: terms("required"),
    excluded_terms: terms("excluded"),
    max_price: parseReais(price) !== null ? price : "",
  };
}

function fromWish(w: Wish): Values {
  return {
    name: w.name,
    required_terms: w.required_terms.join("\n"),
    excluded_terms: w.excluded_terms.join("\n"),
    max_price: reaisText(w.max_price_cents),
  };
}

function WishForm({ id, initial }: { id: number | null; initial: Values }) {
  const [values, setValues] = useState(initial);
  const [error, setError] = useState<string | null>(null);
  const navigate = useNavigate();
  const invalidate = useInvalidateWishes();
  const save = useMutation({
    mutationFn: (body: object) =>
      id === null ? api.post<Wish>("/wishes", body) : api.put<Wish>(`/wishes/${id}`, body),
    onSuccess: async () => {
      await invalidate();
      navigate("/wishes");
    },
    onError: (e) => setError(e.message),
  });
  const set = (key: keyof Values) => (e: { target: { value: string } }) =>
    setValues((v) => ({ ...v, [key]: e.target.value }));

  function submit(e: FormEvent) {
    e.preventDefault();
    const cents = parseReais(values.max_price);
    if (cents === null) {
      setError("Preço inválido");
      return;
    }
    setError(null);
    save.mutate({
      name: values.name.trim(),
      required_terms: lines(values.required_terms),
      excluded_terms: lines(values.excluded_terms),
      max_price_cents: cents,
    });
  }

  return (
    <div className="form-page">
      <h1>{id === null ? "Novo desejo" : "Editar desejo"}</h1>
      {error ? (
        <p className="error" role="alert">
          <Icon name="error" /> {error}
        </p>
      ) : null}
      <form className="stack" onSubmit={submit}>
        <div className="field label border">
          <input id="name" type="text" name="name" value={values.name} onChange={set("name")} placeholder=" " required />
          <label htmlFor="name">Nome</label>
        </div>
        <div className="field label textarea border">
          <textarea
            id="required_terms"
            name="required_terms"
            rows={4}
            placeholder=" "
            aria-describedby="required-help"
            value={values.required_terms}
            onChange={set("required_terms")}
          />
          <label htmlFor="required_terms">Termos obrigatórios</label>
          <span id="required-help" className="helper">
            Um por linha; use | para alternativas.
          </span>
        </div>
        <div className="field label textarea border">
          <textarea
            id="excluded_terms"
            name="excluded_terms"
            rows={3}
            placeholder=" "
            value={values.excluded_terms}
            onChange={set("excluded_terms")}
          />
          <label htmlFor="excluded_terms">Termos proibidos</label>
          <span className="helper">Ofertas com qualquer um destes termos são ignoradas.</span>
        </div>
        <div className="field label border">
          <input
            id="max_price"
            type="text"
            name="max_price"
            value={values.max_price}
            onChange={set("max_price")}
            inputMode="decimal"
            placeholder=" "
            required
          />
          <label htmlFor="max_price">Preço máximo (R$)</label>
        </div>
        <div className="form-actions">
          <button type="submit" disabled={save.isPending}>
            <Icon name="check" />
            <span>Salvar</span>
          </button>
          <Link className="button border" to="/wishes">
            Cancelar
          </Link>
        </div>
      </form>
    </div>
  );
}

export function NewWishPage() {
  const [params] = useSearchParams();
  const [initial] = useState(() => prefill(params));
  return <WishForm id={null} initial={initial} />;
}

export function EditWishPage() {
  const { id } = useParams();
  const wish = useWish(id);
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
  if (!wish.data) {
    return (
      <p role="status" className="sr-only">
        Carregando desejo…
      </p>
    );
  }
  return <WishForm key={wish.data.id} id={wish.data.id} initial={fromWish(wish.data)} />;
}
