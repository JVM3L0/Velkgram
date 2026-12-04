import type { RouteObject } from "react-router-dom";

import { AlertsPage } from "../alerts/AlertsPage";

export const alertRoutes: RouteObject[] = [
  { path: "/alerts", element: <AlertsPage />, handle: { title: "Alertas" } },
];
