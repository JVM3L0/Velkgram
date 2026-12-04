import type { RouteObject } from "react-router-dom";

import { EditWishPage, NewWishPage } from "../wishes/WishFormPage";
import { WishPage } from "../wishes/WishPage";
import { WishesPage } from "../wishes/WishesPage";

export const wishRoutes: RouteObject[] = [
  { path: "/wishes", element: <WishesPage />, handle: { title: "Desejos" } },
  { path: "/wishes/new", element: <NewWishPage />, handle: { title: "Novo desejo" } },
  { path: "/wishes/:id", element: <WishPage />, handle: { title: "Desejo" } },
  { path: "/wishes/:id/edit", element: <EditWishPage />, handle: { title: "Editar desejo" } },
];
