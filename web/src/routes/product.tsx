import type { RouteObject } from "react-router-dom";

// Placeholder until this screen is built; the real routes replace this array.
function Soon({ title }: { title: string }) {
  return <p className="muted">{title}: em construção.</p>;
}

export const productRoutes: RouteObject[] = [
  { path: "/produto/:channelId/:messageId", element: <Soon title="Produto" />, handle: { title: "Produto" } },
];
