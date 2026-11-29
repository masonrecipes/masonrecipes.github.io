const { expect, test } = require("@playwright/test");

test("a family member can read a recipe page", async ({ page }) => {
  await page.goto("/recipes/breakfast/egg_and_cottage_cheese_casserole/");

  await expect(
    page.getByRole("heading", {
      level: 1,
      name: "Egg and Cottage Cheese Casserole",
    }),
  ).toBeVisible();
  await expect(page.getByRole("heading", { level: 2, name: "Ingredients" })).toBeVisible();
  await expect(page.getByText("10 large eggs, beaten", { exact: true })).toBeVisible();
});
