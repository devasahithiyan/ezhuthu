# Ezhuthu for macOS (Electron wrapper)

Wraps the FastAPI + plain-JS Ezhuthu app. A relocatable Python and a copy of `app/`, `static/` and `data/` are bundled into the app. Apple Silicon only.

- Build: `npm install && npm run dist`
- Run: `open dist/mac-arm64/Ezhuthu.app`
- Dev: `npm run prep && npm start` (uses `desktop/build/*`)
- Data folder: `~/Library/Application Support/Ezhuthu/data` (server log: `server.log`, saved teacher address: `config.json`)
- Keys: put `KEY=value` lines in `~/Library/Application Support/Ezhuthu/.env` (for example `GROQ_API_KEY`, `ANTHROPIC_API_KEY`, the Sarvam key). They are passed to the server as environment variables and are never bundled. Without `GROQ_API_KEY` the Esc speech fallback is switched off.
- Port: the app serves on `127.0.0.1:3210` (3211-3219 if busy). This is separate from the dev server on port 3000, which it never touches.
- Wi-Fi: the launcher switch restarts the server on `0.0.0.0` so student laptops can open `http://<ip>:3210/join`.
- A student Mac enters the teacher's address in the launcher; it is saved and the app relaunches so the mic works over plain http.
