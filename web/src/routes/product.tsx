import type { RouteObject } from "react-router-dom";

import { ProductPage } from "../offers/ProductPage";

export const productRoutes: RouteObject[] = [
  { path: "/produto/:channelId/:messageId", element: <ProductPage />, handle: { title: "Produto" } },
];
