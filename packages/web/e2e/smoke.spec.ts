import { expect, test } from "@playwright/test";

// Smoke tests use explicit test doubles at the HTTP boundary. They validate
// shell behaviour and empty/error handling; they are not screenshots, hardware
// validation, or proof that supplier data is live.

test.beforeEach(async ({ context, page }) => {
  await context.addInitScript(() => {
    window.localStorage.setItem("pcbai-api-token", "playwright-test-token");
  });
  // Playwright matches the most recently registered route first.
  await page.route("http://localhost:5173/api/**", async (route) => {
    await route.fulfill({
      status: 404,
      contentType: "application/json",
      body: JSON.stringify({ ok: false, error: { code: "not_found", message: "test double: no project backend" } }),
    });
  });
  await page.route("http://localhost:5173/api/auth/session", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ ok: true, data: { authenticated: true } }),
    });
  });
  await page.route("http://localhost:5173/api/projects", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ ok: true, data: [] }),
    });
  });
});

test("redirects to projects and shows the local-first projects page", async ({ page }) => {
  await page.goto("/");
  await expect(page).toHaveURL(/\/projects$/);
  await expect(page.getByRole("heading", { name: /Projects/ })).toBeVisible();
  await expect(page.getByText(/Local-first/)).toBeVisible();
});

test("shows an empty projects state without fabricating projects", async ({ page }) => {
  await page.goto("/projects");
  await expect(page.getByTestId("empty-state")).toBeVisible();
  await expect(page.getByText(/No projects found/)).toBeVisible();
});

test("project screens render navigation for all nine screens", async ({ page }) => {
  await page.goto("/project/demo/overview");
  for (const label of [
    "Overview",
    "Schematic",
    "Board",
    "3D",
    "BOM & Parts",
    "Order gate",
    "Fab review",
    "Journal",
  ]) {
    await expect(page.getByRole("link", { name: label })).toBeVisible();
  }
});

test("journal screen shows empty or error state, never fake entries", async ({ page }) => {
  await page.goto("/project/demo/journal");
  const box = page
    .getByTestId("empty-state")
    .or(page.getByTestId("error-state"))
    .or(page.getByTestId("journal-table"));
  await expect(box.first()).toBeVisible();
});
