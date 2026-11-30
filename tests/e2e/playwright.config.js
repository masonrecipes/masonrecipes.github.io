const path = require("node:path");
const { defineConfig } = require("@playwright/test");

const root = path.resolve(__dirname, "../..");
const binPath = path.join(root, ".pydeps", "bin");
const pythonPath = [path.join(root, ".pydeps"), process.env.PYTHONPATH]
  .filter(Boolean)
  .join(path.delimiter);
const pathValue = [binPath, process.env.PATH].filter(Boolean).join(path.delimiter);

module.exports = defineConfig({
  testDir: __dirname,
  globalTeardown: require.resolve("./cleanup-fixture.js"),
  use: {
    baseURL: "http://127.0.0.1:8000",
    browserName: "chromium",
  },
  webServer: {
    command: "python3 tests/e2e/serve-with-nutrition-fixture.py",
    cwd: root,
    env: { ...process.env, PATH: pathValue, PYTHONPATH: pythonPath },
    url: "http://127.0.0.1:8000/",
    timeout: 120_000,
  },
});
