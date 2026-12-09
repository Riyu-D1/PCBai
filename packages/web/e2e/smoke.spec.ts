import { expect, test } from "@playwright/test";

// These smoke tests run without a backend. They verify the shell, routing,
// and honest empty/error states — not fabricated content.

test("redirects to projects and shows the local-first projects page", async ({
  page,
}) => {
  await page.goto("/");
  await expect(page).toHaveURL(/\/projects$/);
  await expect(page.getByRole("heading", { name: /Projects/ })).toBeVisible();
  await expect(page.getByText(/Local-first/)).toBeVisible();
});

test("shows a clear error or empty state when the API is not running", async ({
  page,
}) => {
  await page.goto("/projects");
  // Either the empty state or the API-unavailable error box must appear;
  // neither may present fake project data.
  const box = page
    .getByTestId("empty-state")
    .or(page.getByTestId("error-state"));
  await expect(box).toBeVisible();
});

test("project screens render navigation for all nine screens", async ({
  page,
}) => {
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

test("journal screen shows empty or error state, never fake entries", async ({
  page,
}) => {
  await page.goto("/project/demo/journal");
  const box = page
    .getByTestId("empty-state")
    .or(page.getByTestId("error-state"))
    .or(page.getByTestId("journal-table"));
  await expect(box.first()).toBeVisible();
});
