import { render, screen } from "@testing-library/react";

import { Linkified } from "./Linkified";

test("an http link becomes an anchor and the rest stays text", () => {
  render(<p><Linkified text={"Oferta https://x.test/p?a=1 acabou"} /></p>);
  const link = screen.getByRole("link", { name: "https://x.test/p?a=1" });
  expect(link).toHaveAttribute("rel", "noopener noreferrer");
  expect(screen.getByText(/Oferta/)).toBeInTheDocument();
});

test("a script or markup in the text is only text", () => {
  const { container } = render(<p><Linkified text={'<img src=x onerror=alert(1)> javascript:alert(1)'} /></p>);
  expect(container.querySelector("img")).toBeNull();
  expect(screen.queryByRole("link")).toBeNull();
});
