import type { RouteObject } from "react-router-dom";

// Placeholder until this screen is built; the real routes replace this array.
function Soon({ title }: { title: string }) {
  return <p className="muted">{title}: em construção.</p>;
}

export const couponRoutes: RouteObject[] = [
  { path: "/cupons", element: <Soon title="Cupons" />, handle: { title: "Cupons" } },
];
