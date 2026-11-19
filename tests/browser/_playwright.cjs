/* Portable Playwright loader and browser launcher for Windows local and Linux CI runs. */
const fs = require('node:fs');

const FALLBACK_PATHS = [
  'playwright',
  'C:/Users/ardak/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright',
];

function loadPlaywright() {
  if (process.env.PLAYWRIGHT_MODULE) {
    return require(process.env.PLAYWRIGHT_MODULE);
  }
  for (const candidate of FALLBACK_PATHS) {
    try {
      return require(candidate);
    } catch {
      // Try next Playwright module location.
    }
  }
  if (fs.existsSync(FALLBACK_PATHS[1])) {
    return require(FALLBACK_PATHS[1]);
  }
  throw new Error('Playwright module not found. Set PLAYWRIGHT_MODULE or install playwright.');
}

async function launchBrowser() {
  const { chromium } = loadPlaywright();
  const explicitChannel = process.env.PLAYWRIGHT_CHANNEL;
  const channel = explicitChannel !== undefined
    ? (explicitChannel || undefined)
    : (process.env.CI ? undefined : 'chrome');
  return chromium.launch({ ...(channel ? { channel } : {}), headless: true });
}

module.exports = { loadPlaywright, launchBrowser };
