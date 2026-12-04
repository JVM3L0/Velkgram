import { expect, test, type Page } from "@playwright/test";

const VIEWPORTS = [
  { name: "320", width: 320, height: 700 },
  { name: "768", width: 768, height: 900 },
  { name: "1440", width: 1440, height: 900 },
];

async function login(page: Page) {
  await page.goto("login");
  await page.getByLabel("Usuário", { exact: true }).fill("admin");
  await page.getByLabel("Senha", { exact: true }).fill("secret");
  await page.getByRole("button", { name: "Entrar" }).click();
  await expect(page.getByLabel("Buscar ofertas")).toBeVisible();
}

test("an anonymous visit lands on the login, and a wrong password is explained", async ({ page }) => {
  await page.goto("");
  await expect(page).toHaveURL(/\/login$/);
  await page.getByLabel("Usuário", { exact: true }).fill("admin");
  await page.getByLabel("Senha", { exact: true }).fill("errada");
  await page.getByRole("button", { name: "Entrar" }).click();
  await expect(page.getByRole("alert")).toContainText("Usuário ou senha incorretos");
});

test("the eye shows the password and a selection does not bring the dots back", async ({ page }) => {
  await page.goto("login");
  const field = page.getByLabel("Senha", { exact: true });
  await field.click();
  await page.keyboard.type("minhasenha");
  await page.getByRole("button", { name: "Mostrar senha" }).click();
  await expect(field).toHaveAttribute("type", "text");
  await expect(field).toHaveValue("minhasenha");
  const shown = await field.evaluate((el) => getComputedStyle(el).color);
  expect(shown).not.toBe("rgba(0, 0, 0, 0)"); // the text is visible, not the transparent one
  await page.getByRole("button", { name: "Ocultar senha" }).click();
  await field.click();
  await page.keyboard.press("Control+A");
  const hidden = await field.evaluate((el) => getComputedStyle(el, "::selection").color);
  expect(hidden === "rgba(0, 0, 0, 0)" || hidden === "transparent").toBe(true);
});

test("the selection covers the shapes, not the width of the hidden dots", async ({ page }) => {
  await page.goto("login");
  await page.getByLabel("Senha", { exact: true }).click();
  await page.keyboard.type("minhasenha");
  await page.keyboard.press("Control+A");
  await expect(page.locator(".pw-shape[data-selected]")).toHaveCount(10);
  await page.keyboard.press("End");
  await page.keyboard.down("Shift");
  await page.keyboard.press("ArrowLeft");
  await page.keyboard.press("ArrowLeft");
  await page.keyboard.up("Shift");
  await expect(page.locator(".pw-shape[data-selected]")).toHaveCount(2);
  await expect(page.locator(".pw-caret")).toHaveCount(0); // a range has no caret
  await page.keyboard.press("ArrowLeft");
  await expect(page.locator(".pw-shape[data-selected]")).toHaveCount(0);
  await expect(page.locator(".pw-caret")).toHaveCount(1);
});

test("typing takes turns pressing the keycaps", async ({ page }) => {
  await page.goto("login");
  await page.waitForTimeout(1500); // the keys have dropped in
  await page.getByLabel("Usuário", { exact: true }).click();
  const sunk = () =>
    page.evaluate(() =>
      [...document.querySelectorAll(".login-keys g")].map((g) => {
        const cap = g.querySelectorAll("rect")[1] as SVGElement;
        return /translate/.test(getComputedStyle(cap).transform) || getComputedStyle(cap).transform !== "none";
      }),
    );
  await page.keyboard.down("a");
  await page.keyboard.down("b");
  await page.keyboard.down("c");
  await page.waitForTimeout(500);
  expect((await sunk()).filter(Boolean)).toHaveLength(3); // three different keys, not the first one thrice
  await page.keyboard.up("a");
  await page.keyboard.up("b");
  await page.keyboard.up("c");
  await page.waitForTimeout(500);
  expect((await sunk()).filter(Boolean)).toHaveLength(0);
  await page.keyboard.press("d");
  await page.keyboard.down("e");
  await page.waitForTimeout(400);
  const second = await sunk();
  expect(second.indexOf(true)).toBe(4); // a, b, c took keys 0-2 and d key 3: the turns go on, e takes key 4
  await page.keyboard.up("e");
});

test("login, the feed, a filter and the new-offers banner", async ({ page, request }) => {
  test.setTimeout(90_000); // the banner waits for the 30 s poll
  await login(page);
  const cards = page.locator("article[data-message-id]");
  await expect(cards).toHaveCount(14);
  await expect(page.getByText("R$ 1.899,00")).toBeVisible();

  await page.getByLabel("Buscar ofertas").fill("ssd");
  await expect(cards).toHaveCount(7); // the "SSD Kingston" offers
  await expect(page).toHaveURL(/q=ssd/);
  await page.getByLabel("Buscar ofertas").fill("");
  await expect(cards).toHaveCount(14);

  const before = await request.post("http://127.0.0.1:8765/__e2e/offer", {
    headers: { "X-Requested-With": "velkgram" },
  });
  expect(before.status()).toBe(204);
  await expect(page.getByRole("button", { name: /oferta nova/ })).toBeVisible({ timeout: 45_000 });
  await page.getByRole("button", { name: /oferta nova/ }).click();
  await expect(page.getByRole("link", { name: /Oferta nova 10\d\d/ })).toBeVisible();
  await expect(page.getByRole("button", { name: /oferta nova/ })).toHaveCount(0);
});

for (const vp of VIEWPORTS) {
  test(`layout holds at ${vp.name}px and the screens are captured`, async ({ page }) => {
    await page.setViewportSize({ width: vp.width, height: vp.height });
    await page.goto("login");
    await page.waitForTimeout(1200); // let the entrance springs settle
    await page.screenshot({ path: `screens/login-${vp.name}.png` });
    await login(page);
    await expect(page.locator("article[data-message-id]").first()).toBeVisible();
    await page.waitForTimeout(900); // let the entrance springs settle
    await page.screenshot({ path: `screens/feed-${vp.name}.png` });

    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow).toBeLessThanOrEqual(0);

    const small = await page.evaluate(() =>
      [...document.querySelectorAll("button:not(.small), input:not([type=checkbox]):not([type=radio]), select, nav a")]
        .map((el) => el.getBoundingClientRect())
        .filter((r) => r.width > 0 && (r.height < 40 || r.width < 40))
        .length,
    );
    expect(small).toBe(0);

    // Compact screens open the panel as a bottom sheet; from 600 px it is inline in the page.
    const open = page.getByRole("button", { name: "Filtros" });
    if (await open.isVisible()) {
      await open.click();
      await expect(page.getByRole("dialog", { name: "Filtros" })).toBeVisible();
    }
    await page.waitForTimeout(600);
    await page.screenshot({ path: `screens/filters-${vp.name}.png` });
    const outside = await page.evaluate(
      (width) =>
        [...document.querySelectorAll("#filters-panel *")].filter(
          (el) => el.getBoundingClientRect().right > width + 0.5,
        ).length,
      vp.width,
    );
    expect(outside).toBe(0);
  });
}

test("reduced motion shows the feed without travel", async ({ browser }) => {
  const context = await browser.newContext({ reducedMotion: "reduce", baseURL: "http://127.0.0.1:8765/" });
  const page = await context.newPage();
  await login(page);
  const first = page.locator("article[data-message-id]").first();
  await expect(first).toBeVisible();
  const transform = await first.evaluate((el) => getComputedStyle(el).transform);
  expect(transform === "none" || transform === "matrix(1, 0, 0, 1, 0, 0)").toBe(true);
  await context.close();
});

test.describe("on a phone", () => {
  test.use({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });

  test("pulling down at the top refreshes the feed", async ({ page }) => {
    await login(page);
    await expect(page.locator("article[data-message-id]").first()).toBeVisible();
    let feedRequests = 0;
    page.on("request", (r) => r.url().includes("/api/v1/offers?") && !r.url().includes("/new") && feedRequests++);
    const cdp = await page.context().newCDPSession(page);
    const touch = (type: "touchStart" | "touchMove" | "touchEnd", y: number) =>
      cdp.send("Input.dispatchTouchEvent", {
        type,
        touchPoints: type === "touchEnd" ? [] : [{ x: 195, y }],
      });
    await touch("touchStart", 200);
    for (let y = 230; y <= 520; y += 30) await touch("touchMove", y);
    await expect(page.locator(".pull-indicator")).toBeVisible();
    await touch("touchEnd", 520);
    await expect.poll(() => feedRequests, { timeout: 5000 }).toBeGreaterThan(0);
    await page.screenshot({ path: "screens/pull.png" });
  });

  test("the filter sheet drags down to close", async ({ page }) => {
    await login(page);
    await page.getByRole("button", { name: "Filtros" }).click();
    const sheet = page.getByRole("dialog", { name: "Filtros" });
    await expect(sheet).toBeVisible();
    await page.waitForTimeout(700);
    const grab = await page.locator(".filters-grab").boundingBox();
    expect(grab).not.toBeNull();
    const x = grab!.x + grab!.width / 2;
    const y = grab!.y + grab!.height / 2;
    await page.mouse.move(x, y);
    await page.mouse.down();
    for (let d = 20; d <= 300; d += 40) await page.mouse.move(x, y + d);
    await page.mouse.up();
    await expect(sheet).toBeHidden({ timeout: 3000 });
  });
});
