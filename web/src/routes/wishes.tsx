import type { RouteObject } from "react-router-dom";

// Placeholder until this screen is built; the real routes replace this array.
function Soon({ title }: { title: string }) {
  return <p className="muted">{title}: em construção.</p>;
}

export const wishRoutes: RouteObject[] = [
  { path: "/wishes", element: <Soon title="Desejos" />, handle: { title: "Desejos" } },
  { path: "/wishes/new", element: <Soon title="Novo desejo" />, handle: { title: "Novo desejo" } },
  { path: "/wishes/:id", element: <Soon title="Desejo" />, handle: { title: "Desejo" } },
  { path: "/wishes/:id/edit", element: <Soon title="Editar desejo" />, handle: { title: "Editar desejo" } },
];
