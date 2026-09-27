# Progressive House Analyzer - app

The UI is `app.html` (React, `src/app/AppShell.tsx`). Its backend is the set of Vite dev-server plugins in
`devserver/`, which run the Python scripts under `scripts/` with the project's virtual environments. The UI itself
does not calculate musical metrics.

Everyday start: double-click `iniciar_pha.bat` at the repository root. It opens http://localhost:5173/app.html;
closing its window stops the app.

Manual start, from this folder:

```powershell
$npm = "..\.tools\node-v24.20.0-win-x64\npm.cmd"   # or plain `npm` if Node.js is installed globally
& $npm install
& $npm run dev
```

Then open http://localhost:5173/app.html. The app only works under the dev server (`npm run dev`), because the API
lives in its plugins.
