# ZIP 321 check: browser extension

A Chrome extension (Manifest V3) that checks Zcash payment links on any web page before you pay:

- **Badges.** Every `zcash:` link on the page gets a small badge after it: **OK**, **WARN** or **BAD**. Hover the
  badge to read why, in Kazakh, Russian or English (the browser's language, or the one chosen in the popup).
  Links added to the page later are checked too.
- **Context menu.** Right-click a link, or select text that contains a `zcash:` link, and choose
  **Check ZIP 321 link**. A window opens with every field decoded (address, amount, memo as text, label, message),
  the findings, and a QR code of exactly that link, drawn by the kit's own QR encoder.
- **Popup.** Click the toolbar icon, paste a link (or a whole message that contains one), and optionally an invoice
  in the kit's JSON format: the link is compared with the invoice line by line, and an amount with the decimal
  point moved (15 ZEC where the invoice says 1.5) is called out by name.

## Install (unpacked)

The extension is not in the Chrome Web Store. Load it from this repository:

1. Get the files: clone the repository, or download `dist/zip321-kit-extension.zip` and unzip it.
2. Open `chrome://extensions` (in Edge: `edge://extensions`).
3. Switch on **Developer mode**.
4. Click **Load unpacked** and choose the folder `dist/extension` (or the unzipped folder).
5. Pin **ZIP 321 check** to the toolbar.

By default nothing runs on a page until you ask: click the icon and **Mark links on this page**, or right-click
the page and choose **Mark ZIP 321 links on this page**. To have every page checked as it loads, tick
**Mark links on every page automatically** in the popup; Chrome then asks for access to all sites. Untick it to
take that access back.

Rebuild after changing `extension/` or `web/`:

```sh
python tools/build_extension.py          # dist/extension/ and dist/zip321-kit-extension.zip
python tools/build_extension.py --check  # exit 1 if the committed build is out of date
```

The build copies `web/zip321.js`, `web/invoice.js`, `web/i18n.js` and `web/qrcodegen.js` byte for byte, so the
extension parses a link exactly as the page and the tests do, and writes the lint warning texts from
`zip321/lint.py` into `kit-warnings.js`. If a `web/guard.js` exists, it is added to the page scanner and the
popup as well. The zip is reproducible: sorted names, fixed timestamps and permissions, LF line endings.

## What it checks

The same lint as `python -m zip321 lint`; `extension/lint.js` is a port of `zip321/lint.py`, and the tests
require the same codes, parameters and details as the Python lint on all 147 conformance vectors.

| Badge | When |
|---|---|
| **BAD** | the link breaks ZIP 321: percent-encoding inside the amount (`amount=1%2E5`), a bad address checksum, a memo on a transparent address, more than 8 decimals, duplicate or unknown `req-` parameters, and every other parser error, each with the ZIP section it breaks |
| **BAD** | network mismatch: a testnet address while the setting is Mainnet (the default), or the reverse |
| **BAD** | misplaced decimal: the link's own text names an amount (`Pay 1.5 ZEC`) and the link asks for 10, 100… times more or less (`amount=15`) |
| **WARN** | memo, label or message with mixed alphabets in one word (Latin `C` + Cyrillic `о`), invisible or zero-width characters, bidirectional controls, a Zcash address or `zcash:` link inside the text, a very long label |
| **WARN** | several recipients in one link |
| **WARN** | the text names a different amount that is not a decimal shift, or an unknown parameter that wallets ignore |
| **OK** | none of the above; the tooltip still notes that a memo is public |

The network setting (Mainnet, Testnet, Any) and the language are in the popup and are kept in `chrome.storage.local`.

## Permissions

| Permission | Why |
|---|---|
| `activeTab` | lets the extension read the current tab only after you click its icon or its menu item, to mark the links on it |
| `scripting` | injects the checker into that tab (on demand), and registers it for every page if you tick that option |
| `contextMenus` | the **Check ZIP 321 link** and **Mark ZIP 321 links on this page** menu items |
| `storage` | remembers the network and language settings, on this device only |
| `<all_urls>` (optional) | asked for only when you tick **Mark links on every page automatically**; without it the extension sees no page you did not click it on |

No `host_permissions` are requested at install. There is no `content_security_policy` entry, so the Manifest V3
default applies (`script-src 'self'`); every script is a file inside the extension, no code is fetched or
evaluated at run time, and nothing is exposed to web pages (`web_accessible_resources`, `externally_connectable`
are absent).

## Privacy

Nothing leaves the browser. The extension makes no network requests at all: there is no `fetch`, no
XMLHttpRequest, no analytics, no remote configuration. Links are parsed by the same JavaScript as the offline
page. The checker runs in the extension's isolated world, so the page cannot read it or tamper with it, and the
page is changed only by adding the badges.

## Tests

`tests/test_extension.py`: the committed build equals a fresh build, two builds give identical zips, the copied
files equal `web/`, `guard.js` is picked up when present; the manifest is MV3 with exactly the permissions above
and no remote code; the lint port gives the same result as the Python lint on all vectors and on multi-problem
links; every message exists in kk/ru/en; and `tools/extension_check.js` loads the unpacked extension in a headless
Chromium, Chrome or Edge (`Extensions.loadUnpacked` over the DevTools pipe) on `tests/data/extension-page.html`
served from 127.0.0.1, then checks every badge and tooltip, the language and network settings, a link added
after load, the popup's fields, findings and QR, the invoice comparison with the misplaced decimal point, and the
context menu handler on a link and on selected text. Any page error or request outside 127.0.0.1 fails it.

A headless browser cannot click Chrome's permission prompt, so that run loads a copy whose manifest grants
`<all_urls>` up front, which stands for the user having ticked the every-page option.

## Limits

- Not in the Chrome Web Store: install it unpacked as above. Chrome shows a developer-mode notice for unpacked
  extensions.
- Tested in Chromium 160 and Edge 159 on Windows 11 (headless). Firefox and Safari were not tested; Firefox would
  need its own manifest keys.
- Only `<a href="zcash:…">` links are badged. A `zcash:` link written as plain text is checked when you select it
  and use the context menu; a QR code in an image is not read.
- The amount next to a link is taken from the link's own text (and its `title`/`aria-label`), not from the rest
  of the page.
- Browser pages (`chrome://`, the Web Store) are closed to all extensions.
