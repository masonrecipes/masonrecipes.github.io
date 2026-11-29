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
  use: {
    baseURL: "http://127.0.0.1:8000",
    browserName: "chromium",
  },
  webServer: {
    command: "zensical serve --dev-addr 127.0.0.1:8000",
    cwd: root,
    env: { ...process.env, PATH: pathValue, PYTHONPATH: pythonPath },
    url: "http://127.0.0.1:8000/",
    reuseExistingServer: !process.env.CI,
    timeout: 120_000,
  },
});
