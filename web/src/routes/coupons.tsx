import type { RouteObject } from "react-router-dom";

import { CouponsPage } from "../offers/CouponsPage";

export const couponRoutes: RouteObject[] = [{ path: "/cupons", element: <CouponsPage />, handle: { title: "Cupons" } }];
