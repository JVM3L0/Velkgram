import { RouterProvider } from "react-router-dom";
import { useState } from "react";

import { router } from "./app/router";
import { Providers, makeQueryClient } from "./app/providers";

export function App() {
  const [client] = useState(makeQueryClient);
  const [r] = useState(router);
  return (
    <Providers client={client}>
      <RouterProvider router={r} />
    </Providers>
  );
}
