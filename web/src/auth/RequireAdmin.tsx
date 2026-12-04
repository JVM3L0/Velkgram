import { Navigate, Outlet } from "react-router-dom";

import { useMe } from "./useMe";

/** Routes below are for administrators: anyone else goes back to the feed. */
export function RequireAdmin() {
  const me = useMe();
  if (me.data && me.data.user.role !== "admin") return <Navigate to="/" replace />;
  return <Outlet />;
}
