import type { RouteObject } from "react-router-dom";

import { ChannelsPage } from "../admin/ChannelsPage";
import { StatusPage } from "../admin/StatusPage";
import { UsersPage } from "../admin/UsersPage";

export const adminRoutes: RouteObject[] = [
  { path: "/channels", element: <ChannelsPage />, handle: { title: "Canais" } },
  { path: "/status", element: <StatusPage />, handle: { title: "Status" } },
  { path: "/usuarios", element: <UsersPage />, handle: { title: "Usuários" } },
];
