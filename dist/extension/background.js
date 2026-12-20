/*
 * background.js - service worker of the "ZIP 321 check" extension.
 * Context menu items, marking links on the current tab (activeTab), and the
 * optional "every page" mode, which exists only while the user has granted the
 * optional host permission. No network access anywhere.
 */
"use strict";

// The list is filled in by tools/build_extension.py.
const CONTENT_FILES = ["zip321.js", "invoice.js", "i18n.js", "kit-warnings.js", "lint.js", "content.js"];
importScripts(...CONTENT_FILES.filter((f) => f !== "content.js"));

const E = self.Zip321Ext;
const AUTO_ID = "zip321-auto";
const EVERY_PAGE = { origins: ["<all_urls>"] };

async function settings() {
  return chrome.storage.local.get({ network: "main", lang: "auto" });
}
async function currentLang() {
  const s = await settings();
  return s.lang === "auto" ? E.pickLang(chrome.i18n.getUILanguage()) : s.lang;
}

async function setupMenus() {
  const lang = await currentLang();
  await chrome.contextMenus.removeAll();
  chrome.contextMenus.create({ id: "zip321-check", title: E.ui("menuCheck", lang), contexts: ["link", "selection"] });
  chrome.contextMenus.create({ id: "zip321-scan", title: E.ui("menuScan", lang), contexts: ["page"] });
}

/** Mark the zcash: links of one tab. Returns {n, ok, warn, bad}. */
async function scanTab(tabId) {
  const r = await chrome.scripting.executeScript({ target: { tabId }, files: CONTENT_FILES });
  return r && r[0] ? r[0].result : null;
}

/** Register or remove the "every page" content script so it follows the permission. */
async function syncAutoOnce() {
  const has = await chrome.permissions.contains(EVERY_PAGE);
  const registered = (await chrome.scripting.getRegisteredContentScripts({ ids: [AUTO_ID] })).length > 0;
  try {
    if (has && !registered) {
      await chrome.scripting.registerContentScripts([{ id: AUTO_ID, matches: ["<all_urls>"], js: CONTENT_FILES, runAt: "document_idle" }]);
    } else if (!has && registered) {
      await chrome.scripting.unregisterContentScripts({ ids: [AUTO_ID] });
    }
  } catch (e) {
    // Another caller got there first (install, permission and popup events can arrive together).
    if (!/Duplicate script ID|Nonexistent script ID/i.test(String(e && e.message))) throw e;
  }
  return has;
}

// Calls run one after another, so two events in a row cannot both see "not registered" and both register.
let syncQueue = Promise.resolve();
function syncAuto() {
  const run = syncQueue.then(syncAutoOnce, syncAutoOnce);
  syncQueue = run.catch(() => {});
  return run;
}

function findUri(text) {
  const m = /zcash:[^\s"'<>]+/i.exec(text || "");
  return m ? m[0] : null;
}

// The href exactly as written in the page (info.linkUrl is normalised by the browser's URL parser).
async function rawHref(tabId, frameId) {
  try {
    const r = await chrome.scripting.executeScript({ target: { tabId, frameIds: [frameId || 0] }, func: () => globalThis.__zip321LastHref || null });
    return r && r[0] ? r[0].result : null;
  } catch (e) {
    return null;
  }
}

function openCheck(uri) {
  const url = chrome.runtime.getURL("popup.html") + "?uri=" + encodeURIComponent(uri || "");
  return chrome.windows.create({ url, type: "popup", width: 460, height: 720 });
}

async function onMenu(info, tab) {
  if (info.menuItemId === "zip321-scan") return tab ? scanTab(tab.id) : null;
  if (info.menuItemId !== "zip321-check") return null;
  let uri = findUri(info.selectionText);
  if (!uri && info.linkUrl) uri = (tab && (await rawHref(tab.id, info.frameId))) || info.linkUrl;
  return openCheck(uri || (info.selectionText || "").trim());
}

chrome.runtime.onInstalled.addListener(() => { setupMenus(); syncAuto(); });
chrome.runtime.onStartup.addListener(() => { setupMenus(); syncAuto(); });
chrome.storage.onChanged.addListener((changes) => { if (changes.lang) setupMenus(); });
chrome.permissions.onAdded.addListener(syncAuto);
chrome.permissions.onRemoved.addListener(syncAuto);
chrome.contextMenus.onClicked.addListener((info, tab) => { onMenu(info, tab); });

chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  if (msg && msg.type === "scan") {
    scanTab(msg.tabId).then((r) => reply({ ok: true, result: r }), (e) => reply({ ok: false, error: String(e && e.message) }));
    return true;
  }
  if (msg && msg.type === "syncAuto") {
    syncAuto().then((has) => reply({ ok: true, auto: has }), (e) => reply({ ok: false, error: String(e && e.message) }));
    return true;
  }
  return false;
});
