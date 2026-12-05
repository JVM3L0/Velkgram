import { createBrowserRouter, type RouteObject } from "react-router-dom";

import { RequireAdmin } from "../auth/RequireAdmin";
import { RequireAuth } from "../auth/RequireAuth";
import { AppShell } from "../components/AppShell";
import { FeedPage } from "../feed/FeedPage";
import { Login } from "../pages/Login";
import { NotFound } from "../pages/NotFound";
import { alertRoutes } from "../routes/alerts";
import { adminRoutes } from "../routes/admin";
import { couponRoutes } from "../routes/coupons";
import { productRoutes } from "../routes/product";
import { profileRoutes } from "../routes/profile";
import { wishRoutes } from "../routes/wishes";

/**
 * Every screen, at the paths the old server-rendered pages had (bookmarks keep working). A `handle.title` names
 * the page in the app bar on compact screens. Each group of screens lives in `src/routes/`.
 */
export const routes: RouteObject[] = [
  { path: "/login", element: <Login /> },
  {
    element: <RequireAuth />,
    children: [
      {
        element: <AppShell />,
        children: [
          { index: true, element: <FeedPage />, handle: { title: "Ofertas" } },
          ...couponRoutes,
          ...productRoutes,
          ...wishRoutes,
          ...alertRoutes,
          ...profileRoutes,
          { element: <RequireAdmin />, children: adminRoutes },
          { path: "*", element: <NotFound />, handle: { title: "Não encontrada" } },
        ],
      },
    ],
  },
];

export const router = () => createBrowserRouter(routes);
