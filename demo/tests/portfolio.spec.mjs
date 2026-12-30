import { expect, test } from "@playwright/test";

test("project story is readable without JavaScript and links back to the demo", async ({ browser }) => {
  const context = await browser.newContext({ javaScriptEnabled: false });
  const page = await context.newPage();
  await page.goto("./portfolio.html");
  await expect(page.getByRole("heading", { name: "Project story", exact: true })).toBeVisible();
  await expect(page.getByRole("img", {name:/Isometric rendering/})).toBeVisible();
  await expect(page.getByText("Fitted 20/25", {exact:true})).toBeVisible();
  await expect(page.getByRole("link", {name:"Read the research report and raw evidence"})).toHaveAttribute("href", /github\.com\/joshgarlitos\/generide\/blob\//);
  const imageLoaded = await page.locator(".hero-ride img").evaluate(img => img.complete && img.naturalWidth > 0);
  expect(imageLoaded).toBe(true);
  await page.getByRole("link", { name: "Try the demo", exact: true }).click();
  await expect(page.getByRole("link", { name: "Project story", exact: true })).toHaveAttribute("href", "portfolio.html");
  await context.close();
});

test("project story has no horizontal overflow on a phone", async ({page}) => {
  await page.setViewportSize({width: 375, height: 812});
  await page.goto("./portfolio.html");
  await expect(page.getByRole("heading", {name:"Development journal"})).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await expect(page.getByRole("link", {name:"Evolve a coaster"})).toBeVisible();
});
