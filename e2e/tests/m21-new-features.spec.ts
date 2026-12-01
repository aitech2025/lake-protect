/**
 * D-073 to D-075 through the UI, each persona doing what it may: directions on locations, incidents
 * and reports; the latest and past months of satellite images asked for on an incident (the satellite
 * worker answers out of band, so the test checks the request and its place on the page); the Bhoonidhi
 * panel on the Satellites page; and Analysis and reports with its filters and downloads. Writes an
 * image-series request: run on the preview or QA stack, not the live one.
 */
import { expect, test, type Page } from "@playwright/test";
import { login, logout, shot } from "./helpers";

async function as(page: Page, user: string): Promise<void> {
  await page.goto("/login");
  await logout(page);
  await page.evaluate(() => localStorage.setItem("lp.lang", "en"));
  await login(page, user);
}

async function firstIncident(page: Page): Promise<number> {
  return page.evaluate(async () => {
    const r = await fetch("/api/alerts", { headers: { Authorization: `Bearer ${localStorage.getItem("lp.token")}` } });
    const items = (await r.json()).items as { id: number; state: string }[];
    return (items.find((i) => i.state !== "CLOSED") ?? items[0]).id;
  });
}

test("directions, image series, Bhoonidhi and analysis are on the pages that need them", async ({ page }) => {
  test.setTimeout(120_000);
  await page.route(/openfreemap|\/api\/tiles\//, (r) => r.abort());

  // Directions to a location, from its page.
  await as(page, "demo.district");
  await page.goto("/assets");
  await page.locator(".asset-list .row").first().click();
  await expect(page.getByTestId("asset360")).toBeVisible();
  const assetLink = page.getByTestId("asset-navigate-link");
  await expect(assetLink).toHaveAttribute("href", /^https:\/\/www\.google\.com\/maps\/dir\/\?api=1&destination=1\d\.\d{6},7\d\.\d{6}$/);
  await expect(assetLink).toHaveAttribute("target", "_blank");
  await page.getByRole("tab", { name: "Imagery timeline" }).click();
  await expect(page.getByTestId("location-image-series")).toBeVisible();

  // An incident: directions, and the latest and past months of images asked for by its district officer.
  const id = await firstIncident(page);
  await page.goto(`/alerts/${id}`);
  await expect(page.getByTestId("incident-navigate-link")).toHaveAttribute("href", /google\.com\/maps\/dir\//);
  const panel = page.getByTestId("image-series");
  await expect(panel).toBeVisible();
  const form = panel.getByTestId("series-form");
  if (await form.isVisible()) {
    await form.getByTestId("series-months").selectOption("3");
    await form.getByTestId("series-reason").fill("Browser check: compare the bund before and after");
    await form.getByTestId("series-submit").click();
  }
  await expect(panel.locator('[data-testid^="series-"] [data-testid="series-status"]').first()).toBeVisible();
  await page.screenshot({ path: shot("m21-01-image-series"), fullPage: true });

  // Analysis and reports: totals, charts, filters in the address, a table view and a CSV download.
  await page.getByRole("link", { name: "Analysis and reports" }).first().click();
  await expect(page.getByTestId("analytics-totals")).toBeVisible();
  await expect(page.getByTestId("chart-incidents")).toBeVisible();
  await page.getByTestId("analytics-month").click();
  await expect(page).toHaveURL(/g=month/);
  await page.getByTestId("chart-incidents").getByRole("button", { name: "Show as a table" }).click();
  await expect(page.getByTestId("chart-incidents").locator("table")).toBeVisible();
  const download = page.waitForEvent("download");
  await page.getByTestId("report-csv").click();
  expect((await download).suggestedFilename()).toMatch(/^geoguard-report-.*-month\.csv$/);
  await page.screenshot({ path: shot("m21-02-analytics"), fullPage: true });

  // The field officer has no Analysis page; the admin does, and sees the Bhoonidhi panel.
  await as(page, "demo.field");
  await expect(page.getByRole("link", { name: "Analysis and reports" })).toHaveCount(0);
  await as(page, "demo.admin");
  await page.goto("/satellites");
  await expect(page.getByTestId("bhoonidhi")).toBeVisible();
  await expect(page.getByTestId("bhoonidhi")).not.toContainText(/password\s*[:=]/i);

  // Phone width: the incident page keeps directions and the image panel without sideways scrolling.
  await as(page, "demo.district");
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`/alerts/${id}`);
  await expect(page.getByTestId("incident-navigate-link")).toBeVisible();
  await expect(page.getByTestId("image-series")).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBeTruthy();
  await page.screenshot({ path: shot("m21-03-phone"), fullPage: true });
});
