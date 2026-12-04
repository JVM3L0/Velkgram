import type { RouteObject } from "react-router-dom";

// Placeholder until this screen is built; the real routes replace this array.
function Soon({ title }: { title: string }) {
  return <p className="muted">{title}: em construção.</p>;
}

export const adminRoutes: RouteObject[] = [
  { path: "/channels", element: <Soon title="Canais" />, handle: { title: "Canais" } },
  { path: "/status", element: <Soon title="Status" />, handle: { title: "Status" } },
  { path: "/usuarios", element: <Soon title="Usuários" />, handle: { title: "Usuários" } },
];
