import { expect, test } from "@playwright/test";

// The "done when" path from the spec: open the site, click a demo invoice, see fields with
// colored confidence, edit one, approve, and view the evals page.
test("demo invoice: review, edit, approve; evals page loads", async ({
  page,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(String(e)));

  await page.goto("/");
  await expect(
    page.getByRole("heading", { name: /clean data/i }),
  ).toBeVisible();
  await page.getByTestId("demo-invoice_001").click();

  await page.waitForURL(/\/jobs\/\d+$/);
  await expect(page.getByTestId("job-status")).toHaveAttribute(
    "data-status",
    "needs_review",
    {
      timeout: 120_000,
    },
  );
  const vendor = page.getByTestId("field-vendor_name");
  await expect(vendor).toBeVisible();
  await expect(vendor.locator("[data-level]")).toBeVisible(); // confidence badge

  await vendor.getByRole("button").first().click();
  await page.getByLabel("Vendor name").fill("Acme Test Vendor");
  await page.getByLabel("Vendor name").press("Enter");
  await expect(vendor).toContainText("Acme Test Vendor");
  await expect(vendor.locator("[data-level]")).toHaveText("1.00"); // reviewer-set

  await page.getByTestId("approve").click();
  await expect(page.getByTestId("job-status")).toHaveAttribute(
    "data-status",
    "approved",
  );
  await expect(page.getByText(/Approved with 1 correction/)).toBeVisible();

  await page.getByRole("link", { name: "Evals" }).click();
  await expect(
    page.getByRole("heading", { name: "How accurate is it?" }),
  ).toBeVisible();
  await expect(
    page.getByText("Before and after the one improvement"),
  ).toBeVisible();

  expect(errors).toEqual([]);
});

test("upload rejects a non-document with a readable message", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByTestId("file-input").setInputFiles({
    name: "notes.pdf",
    mimeType: "application/pdf",
    buffer: Buffer.from("this is not really a pdf"),
  });
  await page.getByRole("button", { name: "Extract data" }).click();
  await expect(page.getByText(/unsupported|not a pdf|file type/i)).toBeVisible({
    timeout: 90_000,
  });
});
