const { expect, test } = require("@playwright/test");

test("whole-dish nutrition includes foods required by the directions", async ({ page }) => {
  for (const [recipe, food] of [
    ["tatanya_with_everything", /pasta/i],
    ["stephanies_super_slow_sloppy_joes", /hamburger buns/i],
    ["chicken_tikka_masala", /basmati rice/i],
    ["cindys_shrimp_and_grits", /french bread/i],
  ]) {
    await page.goto(`/recipes/main_courses/${recipe}/`);
    await page.getByText("Ingredient breakdown", { exact: true }).click();
    const row = page.locator("details table tbody tr").filter({ hasText: food });
    await expect.soft(row, `${recipe} includes ${food}`).toHaveCount(1);
  }
});

test("Red Velvet Cake ingredient breakdown fits a narrow phone", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 844 });
  await page.goto("/recipes/desserts/red_velvet_cake_with_ermine_frosting/");
  await page.getByText("Ingredient breakdown", { exact: true }).click();
  await page.evaluate(() => document.fonts.ready);
  const table = page.locator("details table");
  await expect(table).toBeVisible();
  const { used, available } = await table.evaluate((element) => ({
    used: element.getBoundingClientRect().width,
    available: element.closest(".md-typeset__scrollwrap").getBoundingClientRect().width,
  }));
  expect(used).toBeLessThanOrEqual(available);
});

test("a family member can read a recipe page", async ({ page }) => {
  await page.goto("/recipes/breakfast/egg_and_cottage_cheese_casserole/");

  await expect(
    page.getByRole("heading", {
      level: 1,
      name: "Egg and Cottage Cheese Casserole",
    }),
  ).toBeVisible();
  await expect(page.getByRole("heading", { level: 2, name: "Ingredients" })).toBeVisible();
  await expect(
    page.getByRole("listitem").filter({ hasText: /^10 large eggs, beaten$/ }),
  ).toBeVisible();
});

test("nutrition tables fit from phone to small tablet widths without wrapping values or styling later tables", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/recipes/breakfast/e2e_nutrition_sample/");

  await expect(page.getByRole("heading", { level: 2, name: "Nutrition (estimated, 2 servings)" })).toBeVisible();
  const headers = await page.locator(".md-typeset th").allTextContents();
  for (const header of ["Calories (kcal)", "Protein (g)", "Fat (g)", "Carbs (g)"]) {
    expect.soft(headers.filter((value) => value === header)).toHaveLength(2);
  }
  const summaryRows = await page.locator(".md-typeset table").first().locator("tr").allTextContents();
  expect.soft(summaryRows.join(" ").replace(/\s+/g, " ").trim()).toContain("Whole dish 2331 47.4 15.7 27.6");

  await page.getByText("Ingredient breakdown").click();
  const breakdownRows = await page.locator(".md-typeset table").last().locator("tr").allTextContents();
  expect.soft(breakdownRows.join(" ").replace(/\s+/g, " ").trim()).toContain("1 cup slow-roasted tomato and roasted red pepper enchilada sauce, divided 1950 10 3 4");

  const nutritionTables = page.locator([
    ".md-typeset h2[id^=nutrition] ~ .md-typeset__scrollwrap table:not([class])",
    ".md-typeset h2[id^=nutrition] ~ details table:not([class])",
    ".md-typeset h2[id^=nutrition] ~ .md-typeset__table table:not([class])",
  ].join(", "));
  const tables = await nutritionTables.all();
  expect.soft(tables).toHaveLength(2);
  const layoutFailures = [];
  for (const width of [320, 360, 390, 481, 600]) {
    await page.setViewportSize({ width, height: 844 });
    for (const table of tables) {
      const { scrollWidth, clientWidth, valueCells } = await table.evaluate((element) => ({
        scrollWidth: element.closest(".md-typeset__scrollwrap").scrollWidth,
        clientWidth: element.closest(".md-typeset__scrollwrap").clientWidth,
        valueCells: Array.from(element.querySelectorAll("tbody td:not(:first-child)"), (cell) => {
          const range = document.createRange();
          range.selectNodeContents(cell);
          return {
            lineCount: range.getClientRects().length,
            whiteSpace: getComputedStyle(cell).whiteSpace,
          };
        }),
      }));
      if (scrollWidth > clientWidth) layoutFailures.push(`table overflow at ${width}px: ${scrollWidth}/${clientWidth}`);
      for (const cell of valueCells) {
        if (cell.lineCount !== 1) layoutFailures.push(`value cell wraps at ${width}px`);
        if (cell.whiteSpace !== "nowrap") layoutFailures.push(`value cell does not use nowrap at ${width}px`);
      }
    }
  }

  await page.setViewportSize({ width: 390, height: 844 });
  const { beforePadding, laterPadding } = await page.evaluate(() => {
    const article = document.querySelector("article.md-typeset");
    const nutritionHeading = article.querySelector("h2[id^=nutrition]");
    const makeTable = () => {
      const wrapper = document.createElement("div");
      wrapper.className = "md-typeset__scrollwrap";
      const table = document.createElement("table");
      const cell = document.createElement("th");
      cell.textContent = "Probe";
      table.append(document.createElement("thead"));
      table.tHead.append(document.createElement("tr"));
      table.tHead.rows[0].append(cell);
      wrapper.append(table);
      return { wrapper, cell };
    };
    const before = makeTable();
    article.insertBefore(before.wrapper, nutritionHeading);
    const notes = document.createElement("h2");
    notes.id = "notes";
    notes.textContent = "Notes";
    const later = makeTable();
    article.append(notes, later.wrapper);
    return {
      beforePadding: getComputedStyle(before.cell).paddingLeft,
      laterPadding: getComputedStyle(later.cell).paddingLeft,
    };
  });
  if (laterPadding !== beforePadding) layoutFailures.push(`later Notes table padding differs: ${beforePadding} vs ${laterPadding}`);
  expect.soft(layoutFailures).toEqual([]);
});

test("nutrition tables use the available width and keep the key labels readable", async ({ page }) => {
  await page.goto("/recipes/breakfast/e2e_nutrition_sample/");
  await page.getByText("Ingredient breakdown").click();
  const [summary, breakdown] = await page.getByRole("article").getByRole("table").all();
  await expect(breakdown).toBeVisible();
  await page.evaluate(() => document.fonts.ready);

  const lineCount = (cell) => cell.evaluate((element) => {
    const text = document.createTreeWalker(element, NodeFilter.SHOW_TEXT);
    const lines = new Set();
    for (let node = text.nextNode(); node; node = text.nextNode()) {
      const range = document.createRange();
      range.selectNodeContents(node);
      for (const rect of range.getClientRects()) {
        if (rect.width > 0) lines.add(Math.round(rect.top));
      }
    }
    return lines.size;
  });
  const widths = (table) => table.evaluate((element) => {
    const scrollBox = element.closest(".md-typeset__scrollwrap");
    const inset = getComputedStyle(element.closest(".md-typeset__table"));
    return {
      available: scrollBox.clientWidth,
      content: scrollBox.clientWidth - parseFloat(inset.paddingLeft) - parseFloat(inset.paddingRight),
      used: element.tHead.rows[0].getBoundingClientRect().width,
      scroll: scrollBox.scrollWidth,
    };
  });

  for (const width of [320, 360, 375, 390, 414, 430, 480, 481, 500, 540, 568, 600, 640, 700, 767, 768, 1440]) {
    await page.setViewportSize({ width, height: 844 });
    const summaryWidths = await widths(summary);
    const breakdownWidths = await widths(breakdown);
    expect.soft(summaryWidths.scroll, `summary fits at ${width}px`).toBe(summaryWidths.available);
    expect.soft(breakdownWidths.scroll, `breakdown fits at ${width}px`).toBe(breakdownWidths.available);

    if (width >= 767) {
      const calories = breakdown.getByRole("columnheader", { name: "Calories (kcal)", exact: true });
      expect.soft(await lineCount(calories), `breakdown calories header lines at ${width}px`).toBe(1);
    }
    if (width === 1440) {
      const ingredient = breakdown.getByRole("cell", { name: "2 lb ground beef with Worcestershire sauce", exact: true });
      expect.soft(await lineCount(ingredient), "desktop ingredient uses one line").toBe(1);
    }
    if (width >= 414 && width <= 767) {
      expect.soft(summaryWidths.content - summaryWidths.used, `unused summary width at ${width}px`).toBeLessThanOrEqual(2);
    }
    if (width >= 600 && width <= 767) {
      expect.soft(breakdownWidths.content - breakdownWidths.used, `unused breakdown width at ${width}px`).toBeLessThanOrEqual(2);
    }
    if (width <= 480) {
      const cell = breakdown.getByRole("cell", { name: "1950", exact: true });
      const fontSize = await cell.evaluate((element) => parseFloat(getComputedStyle(element).fontSize));
      expect.soft(fontSize, `breakdown value font size at ${width}px`).toBeGreaterThanOrEqual(11.5);
    }
    if (width <= 390) {
      for (const name of ["Per serving", "Whole dish"]) {
        const label = summary.getByRole("cell", { name, exact: true });
        expect.soft(await lineCount(label), `${name} lines at ${width}px`).toBe(1);
      }
    }
  }
});
