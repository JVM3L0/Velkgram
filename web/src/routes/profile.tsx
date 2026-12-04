import type { RouteObject } from "react-router-dom";

import { ProfilePage } from "../profile/ProfilePage";

export const profileRoutes: RouteObject[] = [
  { path: "/perfil", element: <ProfilePage />, handle: { title: "Perfil" } },
];
