# Reused components

The Codex app-server, Claude Agent SDK and Antigravity ACP transports in
`holdview/transports/`, and Tailscale support in `holdview/remote.py`, are copied
from Ari Saif's Proseview under the MIT license (see LICENSE). Holdview supplies
its own investment context and bounded review/group orchestration.

The agent dock and Group chat adapt Proseview's component markup and styles
(`static/proseview-agents.css`). The shared model and reasoning-effort renderer
in `static/proseview-model-picker.js` is copied from Proseview's
`69-group-composer.js` and `68-discuss.js`. The host adapter in `agents-ui.js`
connects those components to Holdview's research jobs and saved conversations.

The editor uses Proseview's vendored ProseMirror ESM modules and copies its
`12-lossless-markdown.js` into `static/proseview-markdown.js`. File menus adapt
Proseview's row-action and clipboard patterns. Manuscript-specific analysis and
scene orchestration are not included.

The visual tokens and CSS start from the supplied Holdview mock.

Vendored browser libraries, served locally without a CDN:

- PDF.js 6.4.299, from Proseview: Apache 2.0; license in `static/vendor/pdfjs/`.
- Mermaid 12.4.0: MIT; upstream https://github.com/mermaid-js/mermaid;
  license in `static/vendor/mermaid-LICENSE`. Loaded locally only for diagrams.
- marked 14.1.4, from Proseview: MIT (upstream license in the source header).
- ProseMirror and its Markdown/parser dependencies, from Proseview, are in
  `static/vendor/pm/`; component licenses are collected in `LICENSES.txt` there.
- TradingView Lightweight Charts v5, from the supplied mock: Apache 2.0;
  attribution links remain visible beside charts.

Private broker research PDFs are not distributed with the application or tests.

PDF figure clipping uses the installed pypdfium2/PDFium renderer and Pillow.
Their upstream licenses and PDFium dependency notices ship with those packages;
no broker images or private PDF crops are distributed with Holdview.
