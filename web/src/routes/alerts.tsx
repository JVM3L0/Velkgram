import type { RouteObject } from "react-router-dom";

// Placeholder until this screen is built; the real routes replace this array.
function Soon({ title }: { title: string }) {
  return <p className="muted">{title}: em construção.</p>;
}

export const alertRoutes: RouteObject[] = [
  { path: "/alerts", element: <Soon title="Alertas" />, handle: { title: "Alertas" } },
];
