import { Link } from "react-router-dom";

import { Icon } from "../components/Icon";

/** An address that is no screen of the app: a way back, instead of the router's bare error page. */
export function NotFound() {
  return (
    <div className="empty">
      <Icon name="search_off" />
      <p className="empty-title">Página não encontrada</p>
      <p className="muted">O endereço não existe ou mudou de lugar.</p>
      <Link className="button border" to="/">
        Voltar às ofertas
      </Link>
    </div>
  );
}
