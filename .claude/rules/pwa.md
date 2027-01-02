---
paths:
  - "config/pwa.py"
  - "templates/pwa/**"
  - "static/js/pwa.js"
  - "templates/cotton/instalar.html"
  - "design/icones.py"
  - "static/img/icone*"
  - "mesas/tests/test_pwa.py"
---

# PWA: the app on the phone

- **PWA (`config/pwa.py`, `test_pwa.py`):**
  - `/manifest.webmanifest` and `/sw.js` are views at the root, because a service worker only sees the pages below its own path. It opens on the home page, in `standalone`.
  - The service worker also shows the notices (above). Otherwise it does one thing: a page (GET navigation) that fails for lack of network gets `pwa/sem_internet.html`, at the address the person asked for, so reloading is trying again. It carries that page inside itself (no `caches`), so a change to the page updates it. Never cache the site's pages: an old agenda would show seats already taken.
  - It also runs in development: with `runserver` stopped, `127.0.0.1:8000` shows "Você está sem internet".
  - `<c-instalar />` ("Adicionar à tela inicial", at the end of the home page and of Seu perfil) comes `hidden`, and `static/js/pwa.js` shows it only where it works: on Android it keeps Chrome's `beforeinstallprompt` and opens the phone's own question on tap; on iPhone and in Firefox for Android, where the site cannot install itself, it opens that browser's steps (`data-passos`); never on a computer, inside the installed app or in an in-app browser. Nothing pops up by itself (note 05). It stays last on the page because it shows up a moment later and would push what is below it.
  - The PNG icons come from `design/logo/vai-rolar-aplicativo.svg` with `python design/icones.py`; run it again when the drawing changes.
