"use strict";

/**
 * Johnflix (NOVA) — macOS desktop wrapper.
 *
 * Loads the NOVA web app (default: http://localhost:3000) inside a hardened
 * BrowserWindow with:
 *   - persisted window state, dark background, no white flash on startup
 *   - crash / hang recovery (render-process-gone, unresponsive)
 *   - offline screen with automatic retry + backoff
 *   - display sleep blocked only while media is actually playing
 *   - full macOS application menu, single instance, external links in browser
 *
 * Env overrides:
 *   APP_URL=http://localhost:5173   point the app at a local instance
 *   APP_SMOKE=1                     smoke test: screenshot then auto-quit (~8s)
 *   APP_SMOKE_OUT=/path/shot.png    where the smoke screenshot is written
 */

const {
  app,
  BrowserWindow,
  Menu,
  dialog,
  screen,
  session,
  shell,
  powerSaveBlocker,
} = require("electron");
const fs = require("fs");
const path = require("path");

// ---------------------------------------------------------------------------
// Configuration
// ---------------------------------------------------------------------------

const DEFAULT_URL = "http://localhost:3000";
const APP_URL = process.env.APP_URL || DEFAULT_URL;
const BACKGROUND_COLOR = "#0b0d12"; // deep-space, matches the NOVA theme
const AUTH_STORAGE_KEYS = [
  "jf_access_token",
  "jf_refresh_token",
  "jf_token_timestamp",
  "access_token",
  "refresh_token",
  "token_timestamp",
  "accessToken",
  "refreshToken",
  "tokenTimestamp",
];
const STARTUP_WATCHDOG_MS = 45000;
const MEDIA_CACHE_SCHEMA_VERSION = "2";
const MEDIA_HOSTS = new Set(["s3.us-west-004.backblazeb2.com"]);

let APP_HOST;
let APP_ORIGIN;
let LOGIN_URL;
try {
  const appUrl = new URL(APP_URL);
  APP_HOST = appUrl.host;
  APP_ORIGIN = appUrl.origin;
  LOGIN_URL = new URL("/login", APP_URL).toString();
} catch (_err) {
  console.error(`Invalid APP_URL: ${APP_URL}`);
  app.exit(1);
}

const IS_SMOKE = process.env.APP_SMOKE === "1";
const SMOKE_OUT =
  process.env.APP_SMOKE_OUT || path.join(process.cwd(), "electron-smoke.png");
const SMOKE_WAIT_MS = Number(process.env.APP_SMOKE_WAIT_MS || 5000);
const SMOKE_QUIT_MS = Number(
  process.env.APP_SMOKE_QUIT_MS || Math.max(SMOKE_WAIT_MS + 3000, 8000)
);

// Hardware HEVC decode on Apple Silicon / recent Intel Macs.
app.commandLine.appendSwitch("enable-features", "PlatformHEVCDecoderSupport");

// NOTE: no custom User-Agent on purpose — some players misbehave with one.
// NOTE: no 'certificate-error' handler on purpose — invalid TLS must fail.

// ---------------------------------------------------------------------------
// Single instance
// ---------------------------------------------------------------------------

if (!app.requestSingleInstanceLock()) {
  app.quit();
}

app.on("second-instance", () => {
  const win = BrowserWindow.getAllWindows()[0];
  if (win) {
    if (win.isMinimized()) win.restore();
    win.show();
    win.focus();
  }
});

// ---------------------------------------------------------------------------
// Window state persistence (no extra dependencies)
// ---------------------------------------------------------------------------

const stateFile = () => path.join(app.getPath("userData"), "window-state.json");

function loadWindowState() {
  try {
    const state = JSON.parse(fs.readFileSync(stateFile(), "utf8"));
    if (state && typeof state === "object") return state;
  } catch (_err) {
    /* first run or corrupt file — use defaults */
  }
  return {};
}

function saveWindowState(win) {
  if (!win || win.isDestroyed()) return;
  try {
    const state = {
      bounds: win.getNormalBounds(),
      isMaximized: win.isMaximized(),
      isFullScreen: win.isFullScreen(),
    };
    fs.writeFileSync(stateFile(), JSON.stringify(state));
  } catch (_err) {
    /* best effort */
  }
}

/** Drop a saved position that no longer intersects any connected display. */
function sanitizeBounds(bounds) {
  if (
    !bounds ||
    ![bounds.x, bounds.y, bounds.width, bounds.height].every(Number.isFinite)
  ) {
    return null;
  }
  const visible = screen.getAllDisplays().some(({ workArea: wa }) => {
    return (
      bounds.x < wa.x + wa.width &&
      bounds.x + bounds.width > wa.x &&
      bounds.y < wa.y + wa.height &&
      bounds.y + bounds.height > wa.y
    );
  });
  return visible ? bounds : null;
}

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function isAppUrl(url) {
  try {
    return new URL(url).host === APP_HOST;
  } catch (_err) {
    return false;
  }
}

function openExternally(url) {
  try {
    const protocol = new URL(url).protocol;
    if (protocol === "https:" || protocol === "http:") {
      shell.openExternal(url);
    }
  } catch (_err) {
    /* not a URL — ignore */
  }
}

function writeDiagnostic(event, details = {}) {
  try {
    const logPath = path.join(app.getPath("userData"), "desktop.log");
    if (fs.existsSync(logPath) && fs.statSync(logPath).size > 1024 * 1024) {
      fs.renameSync(logPath, `${logPath}.1`);
    }
    const entry = JSON.stringify({
      timestamp: new Date().toISOString(),
      event,
      ...details,
    });
    fs.appendFileSync(logPath, `${entry}\n`);
  } catch (_error) {
    /* Diagnostics must never affect startup. */
  }
}

function mediaCacheMarkerFile() {
  return path.join(app.getPath("userData"), "media-cache-schema.json");
}

async function clearMediaCache(reason) {
  await session.defaultSession.clearCache();
  writeDiagnostic("media-cache-cleared", { reason });
}

async function prepareMediaCache() {
  const cacheKey = `${MEDIA_CACHE_SCHEMA_VERSION}:${app.getVersion()}`;
  try {
    const marker = JSON.parse(fs.readFileSync(mediaCacheMarkerFile(), "utf8"));
    if (marker.cacheKey === cacheKey) return;
  } catch (_error) {
    /* First run, app upgrade, or invalid marker: refresh the HTTP cache. */
  }

  await clearMediaCache("app-upgrade");
  fs.writeFileSync(
    mediaCacheMarkerFile(),
    JSON.stringify({ cacheKey, clearedAt: new Date().toISOString() })
  );
}

function isTrustedMediaUrl(rawUrl) {
  try {
    const url = new URL(rawUrl);
    return url.protocol === "https:" && MEDIA_HOSTS.has(url.host);
  } catch (_error) {
    return false;
  }
}

let authRecoveryInProgress = false;

function recoverAuthentication(reason) {
  if (
    authRecoveryInProgress ||
    !mainWindow ||
    mainWindow.isDestroyed() ||
    !isAppUrl(mainWindow.webContents.getURL())
  ) {
    return;
  }

  authRecoveryInProgress = true;
  writeDiagnostic("auth-recovery", { reason });
  const script = `(() => {
    const keys = ${JSON.stringify(AUTH_STORAGE_KEYS)};
    keys.forEach((key) => localStorage.removeItem(key));
    localStorage.removeItem("is_superuser");
    localStorage.setItem("hidden", "false");
    location.replace(${JSON.stringify(LOGIN_URL)});
  })()`;

  mainWindow.webContents
    .executeJavaScript(script, true)
    .catch((error) => {
      writeDiagnostic("auth-recovery-failed", { message: error.message });
      if (mainWindow && !mainWindow.isDestroyed()) {
        mainWindow.loadURL(LOGIN_URL).catch(() => {});
      }
    })
    .finally(() => {
      setTimeout(() => {
        authRecoveryInProgress = false;
      }, 1000);
    });
}

async function recoverStuckStartup(webContents) {
  if (!webContents || webContents.isDestroyed() || !isAppUrl(webContents.getURL())) {
    return;
  }
  try {
    const state = await webContents.executeJavaScript(`(() => ({
      pathname: location.pathname,
      hasSplash: Boolean(document.querySelector(".nova-splash-star")),
      hasAuth: ${JSON.stringify(AUTH_STORAGE_KEYS)}.some((key) => Boolean(localStorage.getItem(key)))
    }))()`, true);
    if (state.pathname !== "/login" && state.hasSplash && state.hasAuth) {
      recoverAuthentication("startup-watchdog");
    } else if (state.hasSplash) {
      writeDiagnostic("startup-still-loading", {
        pathname: state.pathname,
        hasAuth: state.hasAuth,
      });
    }
  } catch (error) {
    writeDiagnostic("startup-watchdog-failed", { message: error.message });
  }
}

/** Deep-space themed offline screen, self-retries after `retrySeconds`. */
function offlinePageUrl(retrySeconds) {
  const html = `<!doctype html>
<meta charset="utf-8">
<title>Johnflix</title>
<style>
  html, body {
    margin: 0; height: 100%;
    background: radial-gradient(120% 90% at 50% 0%, #141a2b 0%, ${BACKGROUND_COLOR} 55%, #06070b 100%);
    color: #e8ecf6;
    font-family: -apple-system, BlinkMacSystemFont, "SF Pro Text", sans-serif;
    display: flex; align-items: center; justify-content: center;
    -webkit-user-select: none; user-select: none;
  }
  .card { text-align: center; max-width: 420px; padding: 0 24px; }
  .orb {
    width: 72px; height: 72px; margin: 0 auto 28px; border-radius: 50%;
    background: radial-gradient(circle at 32% 30%, #6d8dff 0%, #3350c9 45%, #10173a 100%);
    box-shadow: 0 0 42px rgba(90, 120, 255, .35);
    animation: pulse 2.4s ease-in-out infinite;
  }
  @keyframes pulse { 50% { transform: scale(1.07); box-shadow: 0 0 64px rgba(90,120,255,.5); } }
  h1 { font-size: 21px; font-weight: 600; margin: 0 0 10px; letter-spacing: .2px; }
  p  { font-size: 14px; line-height: 1.55; color: #9aa4bf; margin: 0 0 26px; }
  button {
    font: inherit; font-size: 14px; font-weight: 600; color: #fff;
    background: linear-gradient(180deg, #4a67e8, #3350c9);
    border: 0; border-radius: 999px; padding: 11px 30px; cursor: pointer;
  }
  button:hover { filter: brightness(1.12); }
  .hint { margin-top: 18px; font-size: 12px; color: #5d667f; }
</style>
<div class="card">
  <div class="orb"></div>
  <h1>Sem conex&atilde;o com o Johnflix</h1>
  <p>N&atilde;o foi poss&iacute;vel alcan&ccedil;ar o servidor. Verifique sua internet &mdash; a reconex&atilde;o &eacute; autom&aacute;tica.</p>
  <button onclick="retry()">Tentar novamente</button>
  <div class="hint">Nova tentativa em <span id="s">${retrySeconds}</span>s</div>
</div>
<script>
  var appUrl = ${JSON.stringify(APP_URL)};
  var left = ${retrySeconds};
  function retry() { location.replace(appUrl); }
  setInterval(function () {
    left -= 1;
    if (left <= 0) retry();
    else document.getElementById("s").textContent = left;
  }, 1000);
</script>`;
  return "data:text/html;charset=utf-8," + encodeURIComponent(html);
}

// ---------------------------------------------------------------------------
// Main window
// ---------------------------------------------------------------------------

let mainWindow = null;

function createWindow() {
  const state = loadWindowState();
  const bounds = sanitizeBounds(state.bounds);

  mainWindow = new BrowserWindow({
    width: bounds ? bounds.width : 1440,
    height: bounds ? bounds.height : 900,
    ...(bounds ? { x: bounds.x, y: bounds.y } : {}),
    minWidth: 1024,
    minHeight: 640,
    show: false, // shown on ready-to-show: no white/blank flash
    backgroundColor: BACKGROUND_COLOR,
    title: "Johnflix",
    fullscreenable: true,
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      webSecurity: true,
      backgroundThrottling: false, // video must not stutter in background
      autoplayPolicy: "no-user-gesture-required",
      devTools: !app.isPackaged,
      spellcheck: false,
    },
  });

  const wc = mainWindow.webContents;
  let startupWatchdog = null;
  const scheduleStartupWatchdog = () => {
    clearTimeout(startupWatchdog);
    startupWatchdog = setTimeout(
      () => recoverStuckStartup(wc),
      STARTUP_WATCHDOG_MS
    );
  };

  // -- first paint ----------------------------------------------------------
  if (state.isMaximized) mainWindow.maximize();
  mainWindow.once("ready-to-show", () => {
    if (!mainWindow || mainWindow.isDestroyed()) return;
    mainWindow.show();
    if (state.isFullScreen) mainWindow.setFullScreen(true);
  });
  // Failsafe: never leave the user with an invisible window.
  setTimeout(() => {
    if (mainWindow && !mainWindow.isDestroyed() && !mainWindow.isVisible()) {
      mainWindow.show();
    }
  }, 10000);

  // -- window state ---------------------------------------------------------
  let saveTimer = null;
  const queueSave = () => {
    clearTimeout(saveTimer);
    saveTimer = setTimeout(() => saveWindowState(mainWindow), 400);
  };
  mainWindow.on("resize", queueSave);
  mainWindow.on("move", queueSave);
  mainWindow.on("close", () => {
    clearTimeout(saveTimer);
    clearTimeout(startupWatchdog);
    saveWindowState(mainWindow);
  });
  mainWindow.on("closed", () => {
    mainWindow = null;
    stopPowerSaveBlocker();
  });

  // -- keep the app inside its host; everything else goes to the browser ----
  wc.setWindowOpenHandler(({ url }) => {
    if (isAppUrl(url)) {
      mainWindow.loadURL(url); // no popups: open in the main window
    } else {
      openExternally(url);
    }
    return { action: "deny" };
  });

  wc.on("will-navigate", (event, url) => {
    if (!isAppUrl(url) && !url.startsWith("data:")) {
      event.preventDefault();
      openExternally(url);
    }
  });

  // -- display sleep: blocked only while media is playing -------------------
  wc.on("media-started-playing", startPowerSaveBlocker);
  wc.on("media-paused", stopPowerSaveBlocker);

  wc.on("console-message", (details) => {
    if (
      !["warning", "error"].includes(details.level) ||
      !/(HLS|CORS|media)/i.test(details.message)
    ) {
      return;
    }
    writeDiagnostic("renderer-media-message", {
      level: details.level,
      message: details.message,
      line: details.lineNumber,
      sourceId: details.sourceId,
    });
  });

  // -- crash / hang recovery -------------------------------------------------
  let recentCrashes = 0;
  wc.on("render-process-gone", (_event, details) => {
    if (details.reason === "clean-exit") return;
    console.error(`Renderer gone (${details.reason}), recovering…`);
    writeDiagnostic("renderer-gone", {
      reason: details.reason,
      exitCode: details.exitCode,
    });
    recentCrashes += 1;
    setTimeout(() => (recentCrashes = Math.max(0, recentCrashes - 1)), 60000);

    if (recentCrashes >= 3) {
      dialog
        .showMessageBox(mainWindow, {
          type: "error",
          title: "Johnflix",
          message: "O Johnflix travou repetidamente.",
          detail: "Você pode tentar recarregar ou fechar o aplicativo.",
          buttons: ["Recarregar", "Fechar"],
          defaultId: 0,
        })
        .then(({ response }) => {
          if (response === 0) {
            recentCrashes = 0;
            wc.reload();
          } else {
            app.quit();
          }
        });
    } else {
      wc.reload();
    }
  });

  let hangDialogOpen = false;
  mainWindow.on("unresponsive", () => {
    if (hangDialogOpen || !mainWindow || mainWindow.isDestroyed()) return;
    hangDialogOpen = true;
    dialog
      .showMessageBox(mainWindow, {
        type: "warning",
        title: "Johnflix",
        message: "O Johnflix não está respondendo.",
        detail: "Aguarde alguns segundos ou recarregue a página.",
        buttons: ["Aguardar", "Recarregar"],
        defaultId: 1,
      })
      .then(({ response }) => {
        hangDialogOpen = false;
        if (response === 1) wc.forcefullyCrashRenderer(); // recovered above
      });
  });
  mainWindow.on("responsive", () => {
    hangDialogOpen = false;
  });

  // -- offline screen with retry backoff -------------------------------------
  let retryDelay = 3; // seconds; doubles up to 30
  wc.on("did-fail-load", (_e, errorCode, errorDescription, url, isMainFrame) => {
    if (!isMainFrame || errorCode === -3 /* ERR_ABORTED */) return;
    console.error(`Load failed (${errorCode} ${errorDescription}) for ${url}`);
    writeDiagnostic("load-failed", {
      errorCode,
      errorDescription,
      url,
    });
    wc.loadURL(offlinePageUrl(retryDelay)).catch(() => {});
    retryDelay = Math.min(retryDelay * 2, 30);
  });
  wc.on("did-navigate", (_e, url) => {
    if (isAppUrl(url)) {
      retryDelay = 3; // healthy again
      scheduleStartupWatchdog();
    }
  });
  wc.on("did-finish-load", scheduleStartupWatchdog);

  mainWindow.loadURL(APP_URL).catch(() => {
    /* handled by did-fail-load */
  });

  // -- smoke test hook (APP_SMOKE=1): screenshot then quit -------------------
  if (IS_SMOKE) {
    wc.once("did-finish-load", () => {
      setTimeout(async () => {
        try {
          const image = await wc.capturePage();
          fs.mkdirSync(path.dirname(SMOKE_OUT), { recursive: true });
          fs.writeFileSync(SMOKE_OUT, image.toPNG());
          console.log(`[smoke] screenshot: ${SMOKE_OUT}`);
        } catch (err) {
          console.error(`[smoke] capture failed: ${err.message}`);
        }
      }, SMOKE_WAIT_MS);
    });
    setTimeout(() => {
      console.log("[smoke] done, exiting");
      app.exit(0);
    }, SMOKE_QUIT_MS);
  }

  return mainWindow;
}

// ---------------------------------------------------------------------------
// Power save blocker (display sleep) — active only during playback
// ---------------------------------------------------------------------------

let powerSaveId = null;

function startPowerSaveBlocker() {
  if (powerSaveId === null || !powerSaveBlocker.isStarted(powerSaveId)) {
    powerSaveId = powerSaveBlocker.start("prevent-display-sleep");
  }
}

function stopPowerSaveBlocker() {
  if (powerSaveId !== null && powerSaveBlocker.isStarted(powerSaveId)) {
    powerSaveBlocker.stop(powerSaveId);
  }
  powerSaveId = null;
}

// ---------------------------------------------------------------------------
// macOS application menu
// ---------------------------------------------------------------------------

function buildMenu() {
  const nav = (direction) => () => {
    const wc = mainWindow && !mainWindow.isDestroyed() ? mainWindow.webContents : null;
    if (!wc) return;
    const history = wc.navigationHistory;
    if (direction === "back" && history.canGoBack()) history.goBack();
    if (direction === "forward" && history.canGoForward()) history.goForward();
  };

  const template = [
    {
      label: app.name,
      submenu: [
        { role: "about" },
        { type: "separator" },
        {
          label: "Redefinir sessão e entrar novamente…",
          click: async () => {
            if (!mainWindow || mainWindow.isDestroyed()) return;
            const { response } = await dialog.showMessageBox(mainWindow, {
              type: "question",
              title: "Johnflix",
              message: "Redefinir a sessão deste aplicativo?",
              detail:
                "Suas preferências de reprodução serão mantidas, mas será necessário entrar novamente.",
              buttons: ["Cancelar", "Redefinir sessão"],
              defaultId: 1,
              cancelId: 0,
            });
            if (response === 1) recoverAuthentication("manual-menu");
          },
        },
        {
          label: "Reparar reprodução de mídia…",
          click: async () => {
            if (!mainWindow || mainWindow.isDestroyed()) return;
            await clearMediaCache("manual-menu");
            mainWindow.webContents.reloadIgnoringCache();
          },
        },
        { type: "separator" },
        { role: "services" },
        { type: "separator" },
        { role: "hide" },
        { role: "hideOthers" },
        { role: "unhide" },
        { type: "separator" },
        { role: "quit" },
      ],
    },
    { role: "editMenu" }, // Undo/Redo/Cut/Copy/Paste/Select All (Cmd+C/V/X/A)
    {
      label: "Visualizar",
      submenu: [
        { role: "reload" }, // Cmd+R
        { role: "forceReload" },
        ...(app.isPackaged ? [] : [{ role: "toggleDevTools" }]),
        { type: "separator" },
        { role: "resetZoom" },
        { role: "zoomIn" },
        { role: "zoomOut" },
        { type: "separator" },
        { role: "togglefullscreen" },
      ],
    },
    {
      label: "Histórico",
      submenu: [
        { label: "Voltar", accelerator: "CmdOrCtrl+[", click: nav("back") },
        { label: "Avançar", accelerator: "CmdOrCtrl+]", click: nav("forward") },
      ],
    },
    { role: "windowMenu" },
  ];

  Menu.setApplicationMenu(Menu.buildFromTemplate(template));
}

// ---------------------------------------------------------------------------
// Permissions: deny everything the app does not need
// ---------------------------------------------------------------------------

function hardenSession() {
  const allowed = new Set(["fullscreen", "media", "mediaKeySystem"]);
  const decide = (permission, requestingOrigin) =>
    allowed.has(permission) && isAppUrl(requestingOrigin);

  session.defaultSession.setPermissionRequestHandler(
    (wc, permission, callback, details) => {
      callback(decide(permission, details.requestingUrl || wc.getURL()));
    }
  );
  session.defaultSession.setPermissionCheckHandler(
    (_wc, permission, requestingOrigin) => decide(permission, requestingOrigin)
  );

  /* A rejected refresh used to deadlock the web client's interceptor queue.
   * Recover at the shell boundary even if an older deployed bundle regresses. */
  session.defaultSession.webRequest.onCompleted(
    { urls: ["https://*/auth/refresh/*", "http://*/auth/refresh/*"] },
    (details) => {
      if (
        ![400, 401, 403].includes(details.statusCode) ||
        !mainWindow ||
        mainWindow.isDestroyed() ||
        details.webContentsId !== mainWindow.webContents.id
      ) {
        return;
      }
      writeDiagnostic("refresh-rejected", {
        statusCode: details.statusCode,
        url: details.url,
      });
      recoverAuthentication(`refresh-http-${details.statusCode}`);
    }
  );

  /* Backblaze occasionally serves a cached object without its bucket CORS
   * headers. The bucket explicitly allows APP_ORIGIN, so normalize only this
   * trusted host instead of weakening Chromium's webSecurity globally. */
  session.defaultSession.webRequest.onHeadersReceived(
    { urls: ["https://s3.us-west-004.backblazeb2.com/*"] },
    (details, callback) => {
      const responseHeaders = { ...details.responseHeaders };
      const isMainWindowRequest =
        mainWindow &&
        !mainWindow.isDestroyed() &&
        details.webContentsId === mainWindow.webContents.id;
      const hasAllowOrigin = Object.keys(responseHeaders).some(
        (header) => header.toLowerCase() === "access-control-allow-origin"
      );

      if (
        isMainWindowRequest &&
        isTrustedMediaUrl(details.url) &&
        !hasAllowOrigin
      ) {
        responseHeaders["Access-Control-Allow-Origin"] = [APP_ORIGIN];
        const varyHeader = Object.keys(responseHeaders).find(
          (header) => header.toLowerCase() === "vary"
        );
        const varyValues = varyHeader ? responseHeaders[varyHeader] || [] : [];
        if (!varyValues.some((value) => /(?:^|,)\s*origin\s*(?:,|$)/i.test(value))) {
          responseHeaders[varyHeader || "Vary"] = [...varyValues, "Origin"];
        }
        if (/\.(m3u8|mp4|m4v)(?:$|\?)/i.test(details.url)) {
          writeDiagnostic("media-cors-normalized", { url: details.url });
        }
      }
      callback({ responseHeaders });
    }
  );

  let automaticMediaRecoveryAttempted = false;
  session.defaultSession.webRequest.onErrorOccurred(
    { urls: ["https://s3.us-west-004.backblazeb2.com/*"] },
    (details) => {
      writeDiagnostic("media-request-failed", {
        error: details.error,
        resourceType: details.resourceType,
        url: details.url,
      });
      if (
        automaticMediaRecoveryAttempted ||
        details.error !== "net::ERR_FAILED" ||
        !isTrustedMediaUrl(details.url) ||
        !/\.(m3u8|mp4|m4v)(?:$|\?)/i.test(details.url)
      ) {
        return;
      }

      automaticMediaRecoveryAttempted = true;
      clearMediaCache("media-request-failed")
        .then(() => {
          if (mainWindow && !mainWindow.isDestroyed()) {
            mainWindow.webContents.reloadIgnoringCache();
          }
        })
        .catch((error) => {
          writeDiagnostic("media-cache-recovery-failed", {
            message: error.message,
          });
        });
    }
  );
}

// ---------------------------------------------------------------------------
// App lifecycle (macOS conventions)
// ---------------------------------------------------------------------------

app.whenReady().then(async () => {
  try {
    await prepareMediaCache();
  } catch (error) {
    writeDiagnostic("media-cache-prepare-failed", { message: error.message });
  }
  hardenSession();
  buildMenu();

  // Nice dock icon when running unpackaged (`npm start`).
  if (!app.isPackaged && process.platform === "darwin" && app.dock) {
    const devIcon = path.join(__dirname, "build", "icon.png");
    if (fs.existsSync(devIcon)) app.dock.setIcon(devIcon);
  }

  createWindow();

  app.on("activate", () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow();
  });
});

app.on("window-all-closed", () => {
  stopPowerSaveBlocker();
  if (process.platform !== "darwin") app.quit(); // macOS: stay in the Dock
});
