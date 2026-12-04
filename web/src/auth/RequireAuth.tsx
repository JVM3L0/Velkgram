import { Navigate, Outlet, useLocation } from "react-router-dom";

import { Unauthenticated } from "../api/errors";
import { useApplyTheme } from "./theme";
import { useMe } from "./useMe";

/** Routes below need a session: a 401 sends the user to the login and back to this page after. */
export function RequireAuth() {
  const me = useMe();
  const location = useLocation();
  useApplyTheme(me.data?.theme);

  if (me.error instanceof Unauthenticated) {
    return <Navigate to="/login" replace state={{ from: location.pathname + location.search }} />;
  }
  if (me.isPending) {
    return <div role="status" aria-label="Carregando" className="grid min-h-dvh place-items-center" />;
  }
  if (me.isError) {
    return (
      <p role="alert" className="p-6">
        Não foi possível carregar a sua conta. Tente novamente em instantes.
      </p>
    );
  }
  return <Outlet />;
}
