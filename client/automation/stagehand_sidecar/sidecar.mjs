#!/usr/bin/env node
/**
 * Stagehand sidecar: runs the real Stagehand library, CDP-attached to
 * the same Chromium instance Python's BrowserManager already launched
 * (see automation/browser_manager.py's `enable_cdp` and
 * automation/stagehand_client.py, which spawns this process and talks
 * to it over stdio as newline-delimited JSON).
 *
 * Deliberately thin: this process only ever *observes* the page and
 * reports back candidate element(s) (xpath + a best-guess widget
 * "kind" + a heuristic confidence). It never performs the actual click
 * /fill - that stays Python's job via the existing
 * interaction_engine/executor.py, executed against the very same
 * browser this process is attached to. See engines.py's module
 * docstring for the full rationale.
 *
 * Stagehand API surface used here (verified against
 * https://docs.stagehand.dev/v3 as of writing):
 *   new Stagehand({ env: "LOCAL", localBrowserLaunchOptions: { cdpUrl }, model | llmClient })
 *   await stagehand.init()
 *   await stagehand.observe(instruction) -> Array<{ description, method, arguments, selector }>
 * `observe()` does not return a confidence score - CONFIDENCE below is
 * this sidecar's own heuristic, not a Stagehand-provided value.
 */

import { createInterface } from "node:readline";
import { Stagehand } from "@browserbasehq/stagehand";
import { chromium } from "playwright";

let stagehand = null;
// Stagehand wraps Playwright's Page/Locator with its own classes that
// only implement a subset of the native API - confirmed live: its
// Locator has no .evaluate(), its Page has no .setContent(). Element
// classification below needs the REAL Playwright objects, so this
// sidecar keeps a second, independent Playwright connection to the
// exact same CDP endpoint purely for that - both connections attach to
// the one browser Python's BrowserManager launched, so this never
// creates a second browser.
let rawBrowser = null;

function send(message) {
  process.stdout.write(JSON.stringify(message) + "\n");
}

function reply(id, result) {
  send({ id, result });
}

function replyError(id, error) {
  send({ id, error: error?.message || String(error) });
}

/** Maps a provider/model config from Python's automation_engine.stagehand
 * settings onto a Stagehand `model` (or `llmClient`) constructor option. */
function buildModelOption(params) {
  const provider = params.provider || "openai";
  switch (provider) {
    case "openai":
      return { modelName: `openai/${params.model || "gpt-4o-mini"}`, apiKey: params.openaiApiKey };
    case "claude":
      return { modelName: `anthropic/${params.model || "claude-haiku-4-5"}`, apiKey: params.claudeApiKey };
    case "gemini":
      return { modelName: `google/${params.model || "gemini-2.5-flash"}`, apiKey: params.geminiApiKey };
    case "grok":
      return { modelName: `xai/${params.model || "grok-4-fast-reasoning"}`, apiKey: params.grokApiKey };
    case "ollama":
      // Stagehand routes the "ollama/" modelName prefix through the
      // `ollama-ai-provider-v2` package, which talks to Ollama's NATIVE
      // API (POST /api/chat), not its OpenAI-compatible /v1 surface -
      // confirmed live: baseURL=".../v1" 404s at ".../v1/chat" (that
      // package appends "/chat" itself), while ".../api" correctly
      // reaches Ollama's real chat endpoint. See that package's README.
      return {
        modelName: `ollama/${params.ollamaModel || params.model || "qwen2.5-vl:7b"}`,
        apiKey: "ollama", // required by the client shape, unused by Ollama
        baseURL: `${(params.ollamaHost || "http://localhost:11434").replace(/\/$/, "")}/api`,
      };
    default:
      throw new Error(`Unsupported Stagehand provider: ${provider}`);
  }
}

async function handleInit(params) {
  if (!params.cdpEndpoint) {
    throw new Error("cdpEndpoint is required (BrowserManager must be started with enable_cdp=True)");
  }
  stagehand = new Stagehand({
    env: "LOCAL",
    localBrowserLaunchOptions: { cdpUrl: params.cdpEndpoint },
    model: buildModelOption(params),
  });
  await stagehand.init();
  rawBrowser = await chromium.connectOverCDP(params.cdpEndpoint);
  return { ready: true };
}

async function getActivePage() {
  const pages = rawBrowser.contexts()[0].pages();
  // The apply flow's page is whichever tab most recently navigated -
  // approximate that as the last page Chromium reports, since the
  // sidecar has no direct notion of "which tab is the apply tab".
  return pages[pages.length - 1];
}

const KIND_BY_ROLE_OR_TAG = `
(el) => {
  const tag = el.tagName.toLowerCase();
  const type = (el.getAttribute('type') || '').toLowerCase();
  const role = (el.getAttribute('role') || '').toLowerCase();
  const editable = el.getAttribute('contenteditable') === 'true';
  if (tag === 'input' && type === 'radio') return 'radio';
  if (tag === 'input' && type === 'checkbox') return 'checkbox';
  if (tag === 'select') return 'dropdown';
  if (role === 'switch') return 'toggle';
  if (role === 'combobox' || el.getAttribute('aria-autocomplete')) return 'combobox';
  if (type === 'date') return 'date';
  if (type === 'file') return 'file';
  if (tag === 'textarea') return 'textarea';
  if ((tag === 'input') || editable) return 'text';
  return '';
}
`;

const METHOD_FALLBACK_KIND = {
  fill: "text",
  type: "text",
  check: "checkbox",
  selectOption: "dropdown",
  click: "buttons",
};

async function classifyAction(page, action) {
  try {
    const xpath = (action.selector || "").replace(/^xpath=/, "");
    if (!xpath) return null;
    const locator = page.locator(`xpath=${xpath}`).first();
    if ((await locator.count()) === 0) return null;
    let kind = await locator.evaluate(KIND_BY_ROLE_OR_TAG);
    if (!kind) kind = METHOD_FALLBACK_KIND[action.method] || "";
    if (!kind) return null;
    const label = (action.description || "").trim();
    return { xpath, kind, label };
  } catch {
    return null;
  }
}

async function handleObserve(params) {
  if (!stagehand) throw new Error("Stagehand is not initialized");
  const { selector, question } = params;
  // Ask Stagehand to enumerate every selectable option when relevant
  // (radio/checkbox/chip groups), not just the single best match -
  // `observe()` can return multiple Actions in one call.
  const instruction =
    `Within the element matching the CSS selector "${selector}", find the form control(s) ` +
    `that answer this screening question: "${question}". If there are multiple selectable ` +
    `options (radio buttons, checkboxes, or clickable choice chips), return one action per option.`;

  const actions = await stagehand.observe(instruction);
  const page = await getActivePage();

  const classified = [];
  for (const action of actions || []) {
    const el = await classifyAction(page, action);
    if (el) classified.push(el);
  }

  if (classified.length === 0) {
    return { elements: [], confidence: 0, reasoning: "Stagehand returned no usable elements" };
  }

  // Heuristic confidence (Stagehand itself does not provide one): a
  // single, cleanly classified element is high-confidence; a
  // consistent multi-option group (radio/checkbox/buttons all sharing
  // a kind) is the expected shape for those question types and also
  // scored high; anything else (mixed/ambiguous kinds) is scored low
  // enough to fall through to the DOM-probe fallback tier.
  const kinds = new Set(classified.map((e) => e.kind));
  let confidence;
  if (classified.length === 1) confidence = 0.75;
  else if (kinds.size === 1) confidence = 0.8;
  else confidence = 0.4;

  return { elements: classified, confidence, reasoning: instruction };
}

async function handleShutdown() {
  if (rawBrowser) {
    try {
      // .close() on a connectOverCDP() browser disconnects this client
      // only - it does NOT kill the real browser process, which Python's
      // BrowserManager owns and tears down separately.
      await rawBrowser.close();
    } catch {
      // best-effort
    }
  }
  if (stagehand) {
    try {
      await stagehand.close();
    } catch {
      // best-effort
    }
  }
  return { ok: true };
}

const rl = createInterface({ input: process.stdin, terminal: false });

rl.on("line", async (line) => {
  let message;
  try {
    message = JSON.parse(line);
  } catch {
    return; // ignore malformed input rather than crashing the sidecar
  }
  const { id, method, params } = message;
  try {
    let result;
    if (method === "init") result = await handleInit(params || {});
    else if (method === "observe") result = await handleObserve(params || {});
    else if (method === "shutdown") {
      result = await handleShutdown();
      reply(id, result);
      process.exit(0);
    } else {
      throw new Error(`Unknown method: ${method}`);
    }
    reply(id, result);
  } catch (err) {
    replyError(id, err);
  }
});

process.on("SIGTERM", async () => {
  await handleShutdown();
  process.exit(0);
});
