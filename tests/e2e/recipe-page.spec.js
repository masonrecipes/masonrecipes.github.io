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

for (const width of [320, 390]) {
  test(`a family member can read the nutrition table and ingredient breakdown at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 844 });
    await page.goto("/recipes/breakfast/e2e_nutrition_sample/");

    await expect(page.getByRole("heading", { level: 2, name: "Nutrition (estimated, 2 servings)" })).toBeVisible();
    await expect(page.getByRole("row", { name: "Per serving 190 kcal 18.7 g 6.4 g 11.8 g" })).toBeVisible();
    await expect(page.getByRole("row", { name: "Whole dish 381 kcal 37.4 g 12.7 g 23.6 g" })).toBeVisible();

    await page.getByText("Ingredient breakdown").click();
    await expect(page.getByRole("row", { name: "2 lb ground beef 243 kcal 30.3 g 12.3 g 0 g" })).toBeVisible();
    await expect(page.getByRole("row", { name: "1 can beans (15 oz) 137 kcal 7.2 g 0.5 g 23.6 g" })).toBeVisible();

    const nutritionTables = page.locator([
      ".md-typeset h2[id^=nutrition] ~ .md-typeset__scrollwrap table:not([class])",
      ".md-typeset h2[id^=nutrition] ~ details table:not([class])",
      ".md-typeset h2[id^=nutrition] ~ .md-typeset__table table:not([class])",
    ].join(", "));
    await expect(nutritionTables).toHaveCount(2);
    for (const table of await nutritionTables.all()) {
      const { scrollWidth, clientWidth } = await table.evaluate((element) => {
        const scrollContainer = element.closest(".md-typeset__scrollwrap");
        return {
          scrollWidth: scrollContainer.scrollWidth,
          clientWidth: scrollContainer.clientWidth,
        };
      });
      expect(scrollWidth).toBeLessThanOrEqual(clientWidth);
    }
  });
}
