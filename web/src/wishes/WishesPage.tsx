import { Link } from "react-router-dom";

import { Icon } from "../components/Icon";
import { useWishes } from "./hooks";
import { WishCard } from "./WishCard";

export function WishesPage() {
  const wishes = useWishes();
  const items = wishes.data ?? [];
  return (
    <div className="wishes-page">
      <div className="page-head">
        <h1>Desejos</h1>
        <Link className="button page-action" to="/wishes/new">
          <Icon name="add" />
          <span>Novo desejo</span>
        </Link>
      </div>
      <section id="wishes" className="feed wish-grid" aria-label="Desejos">
        {wishes.isPending ? (
          <p role="status" className="sr-only">
            Carregando desejos…
          </p>
        ) : wishes.isError ? (
          <div className="empty" role="alert">
            <Icon name="error" />
            <p className="empty-title">Não foi possível carregar os desejos.</p>
            <button type="button" className="border" onClick={() => void wishes.refetch()}>
              Tentar de novo
            </button>
          </div>
        ) : items.length === 0 ? (
          <div className="empty">
            <Icon name="favorite" />
            <p className="empty-title">Nenhum desejo ainda</p>
            <p className="muted">
              Cadastre o que você procura e o Velkgram avisa quando aparecer uma oferta abaixo do seu limite.
            </p>
          </div>
        ) : (
          items.map((wish, i) => <WishCard key={wish.id} wish={wish} stagger={i} />)
        )}
      </section>
      <Link className="button fab" to="/wishes/new">
        <Icon name="add" />
        <span>Novo desejo</span>
      </Link>
    </div>
  );
}
