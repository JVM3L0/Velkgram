import { createBrowserRouter } from "react-router-dom";

import { RequireAuth } from "../auth/RequireAuth";
import { AppShell } from "../components/AppShell";
import { FeedPage } from "../feed/FeedPage";
import { Login } from "../pages/Login";

export const routes = [
  { path: "/login", element: <Login /> },
  {
    element: <RequireAuth />,
    children: [{ element: <AppShell />, children: [{ index: true, element: <FeedPage />, handle: { title: "Ofertas" } }] }],
  },
];

export const router = () => createBrowserRouter(routes, { basename: "/app" });
