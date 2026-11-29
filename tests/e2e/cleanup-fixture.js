const fs = require("node:fs");
const path = require("node:path");

module.exports = async function cleanupNutritionFixture() {
  const root = path.resolve(__dirname, "../..");
  fs.rmSync(path.join(root, "docs/recipes/breakfast/e2e_nutrition_sample.md"), { force: true });
};
