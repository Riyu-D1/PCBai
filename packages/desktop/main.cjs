const { app, BrowserWindow, Menu, dialog, ipcMain, safeStorage, shell } = require("electron");
const crypto = require("node:crypto");
const fs = require("node:fs");
const net = require("node:net");
const path = require("node:path");
const { spawn } = require("node:child_process");

let mainWindow = null;
let apiProcess = null;
let apiBase = null;
let apiToken = null;
let quitting = false;
const pendingOpenPaths = [];

function repoRoot() {
  return path.resolve(__dirname, "..", "..");
}

function resourceRoot() {
  return app.isPackaged ? path.join(process.resourcesPath, "pcbai-resources") : repoRoot();
}

function rendererIndex() {
  // The staged copy rewrites Vite's root-relative asset URLs for file://
  // loading in both development and packaged builds.
  return path.join(__dirname, "renderer", "index.html");
}

function settingsFile() {
  return path.join(app.getPath("userData"), "desktop-settings.json");
}

function readSettings() {
  try {
    return JSON.parse(fs.readFileSync(settingsFile(), "utf8"));
  } catch {
    return {};
  }
}

function writeSettings(next) {
  fs.mkdirSync(path.dirname(settingsFile()), { recursive: true });
  fs.writeFileSync(settingsFile(), JSON.stringify(next, null, 2), "utf8");
}

function secretFile() {
  return path.join(app.getPath("userData"), "llm-api-key.safe");
}

function secretAvailable() {
  return safeStorage.isEncryptionAvailable() && fs.existsSync(secretFile());
}

function readSecret() {
  if (!secretAvailable()) return "";
  try {
    return safeStorage.decryptString(Buffer.from(fs.readFileSync(secretFile(), "utf8"), "base64"));
  } catch {
    return "";
  }
}

function writeSecret(secret) {
  if (!safeStorage.isEncryptionAvailable()) throw new Error("OS-backed secret encryption is unavailable");
  fs.mkdirSync(path.dirname(secretFile()), { recursive: true });
  fs.writeFileSync(secretFile(), safeStorage.encryptString(secret).toString("base64"), { encoding: "utf8", mode: 0o600 });
}

function clearSecret() {
  try {
    fs.rmSync(secretFile(), { force: true });
  } catch {
    // absence is already the desired state
  }
}

function freePort() {
  return new Promise((resolve, reject) => {
    const server = net.createServer();
    server.once("error", reject);
    server.listen(0, "127.0.0.1", () => {
      const address = server.address();
      const port = typeof address === "object" && address ? address.port : 0;
      server.close(() => resolve(port));
    });
  });
}

function sidecarCommand() {
  if (app.isPackaged) {
    const executable = process.platform === "win32" ? "pcbai-api.exe" : "pcbai-api";
    return { command: path.join(process.resourcesPath, "sidecar", executable), args: [] };
  }
  const python = process.env.PCBAI_PYTHON || (process.platform === "win32" ? "python" : "python3");
  return { command: python, args: ["-m", "pcbai_api.sidecar"] };
}

async function waitForApi(base, attempts = 120) {
  for (let index = 0; index < attempts; index += 1) {
    try {
      const response = await fetch(`${base}/health`);
      if (response.ok) return;
    } catch {
      // sidecar is still starting
    }
    await new Promise((resolve) => setTimeout(resolve, 250));
  }
  throw new Error("PCBai API sidecar did not become healthy");
}

async function startApi() {
  if (apiBase) return;
  const port = await freePort();
  apiToken = crypto.randomBytes(32).toString("hex");
  apiBase = `http://127.0.0.1:${port}`;
  const { command, args } = sidecarCommand();
  const settings = readSettings();
  const llmKey = readSecret();
  const childEnv = {
    ...process.env,
    PCBAI_API_TOKEN: apiToken,
    PCBAI_SIDECAR_HOST: "127.0.0.1",
    PCBAI_SIDECAR_PORT: String(port),
    PCBAI_RESOURCE_ROOT: resourceRoot(),
    PCBAI_ROUTER_BRIDGE_DIR: path.join(resourceRoot(), "packages", "router-bridge"),
    PCBAI_NODE: process.execPath,
    PCBAI_NODE_IS_ELECTRON: "1",
    PCBAI_WEB_DIST: path.join(resourceRoot(), "packages", "web", "dist"),
  };
  if (settings.llmBaseUrl) childEnv.PCBAI_LLM_BASE_URL = settings.llmBaseUrl;
  if (settings.llmModel) childEnv.PCBAI_LLM_MODEL = settings.llmModel;
  if (llmKey) childEnv.PCBAI_LLM_API_KEY = llmKey;

  apiProcess = spawn(command, args, {
    env: childEnv,
    stdio: ["ignore", "pipe", "pipe"],
    windowsHide: true,
  });
  apiProcess.once("exit", (code, signal) => {
    if (!quitting) console.error(`PCBai API sidecar exited early: code=${code} signal=${signal}`);
    apiProcess = null;
  });
  apiProcess.stderr.on("data", (chunk) => console.error(`[pcbai-api] ${String(chunk).trimEnd()}`));
  await waitForApi(apiBase);
}

function sendOpenPath(filePath) {
  if (!filePath || !filePath.toLowerCase().endsWith(".kicad_pro")) return;
  if (mainWindow) {
    mainWindow.webContents.send("pcbai:open-project-file", filePath);
    mainWindow.focus();
  } else {
    pendingOpenPaths.push(filePath);
  }
}

function createMenu() {
  const template = [
    ...(process.platform === "darwin"
      ? [{ role: "appMenu" }]
      : []),
    {
      label: "File",
      submenu: [
        {
          label: "Open KiCad Project…",
          accelerator: "CmdOrCtrl+O",
          click: async () => {
            if (!mainWindow) return;
            const result = await dialog.showOpenDialog(mainWindow, {
              title: "Open KiCad project",
              properties: ["openFile"],
              filters: [{ name: "KiCad project", extensions: ["kicad_pro"] }],
            });
            if (!result.canceled) sendOpenPath(result.filePaths[0]);
          },
        },
        { type: "separator" },
        process.platform === "darwin" ? { role: "close" } : { role: "quit" },
      ],
    },
    { role: "editMenu" },
    {
      label: "Workspace",
      submenu: [
        { label: "Schematic", accelerator: "1", click: () => mainWindow?.webContents.send("pcbai:workspace", "schematic") },
        { label: "PCB", accelerator: "2", click: () => mainWindow?.webContents.send("pcbai:workspace", "board") },
        { label: "3D", accelerator: "3", click: () => mainWindow?.webContents.send("pcbai:workspace", "3d") },
        { label: "Parts", accelerator: "4", click: () => mainWindow?.webContents.send("pcbai:workspace", "bom") },
        { label: "Manufacture", accelerator: "5", click: () => mainWindow?.webContents.send("pcbai:workspace", "gate") },
      ],
    },
    { role: "viewMenu" },
    { role: "windowMenu" },
    {
      role: "help",
      submenu: [
        {
          label: "PCBai documentation",
          click: () => shell.openExternal("https://github.com/Riyu-D1/PCBai"),
        },
      ],
    },
  ];
  Menu.setApplicationMenu(Menu.buildFromTemplate(template));
}

async function createWindow() {
  await startApi();
  mainWindow = new BrowserWindow({
    width: 1440,
    height: 960,
    minWidth: 1100,
    minHeight: 720,
    show: false,
    title: "PCBai",
    backgroundColor: "#101418",
    webPreferences: {
      preload: path.join(__dirname, "preload.cjs"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: false,
      additionalArguments: [`--pcbai-api-base=${apiBase}`],
    },
  });
  mainWindow.once("ready-to-show", () => {
    mainWindow.show();
    for (const pending of pendingOpenPaths.splice(0)) sendOpenPath(pending);
  });
  mainWindow.on("closed", () => {
    mainWindow = null;
  });
  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    if (/^https?:\/\//.test(url)) shell.openExternal(url);
    return { action: "deny" };
  });
  await mainWindow.loadFile(rendererIndex());
}

function stopApi() {
  quitting = true;
  if (apiProcess) {
    apiProcess.kill();
    apiProcess = null;
  }
}

const lock = app.requestSingleInstanceLock();
if (!lock) {
  app.quit();
} else {
  app.on("second-instance", (_event, argv) => {
    const candidate = argv.find((arg) => arg.toLowerCase().endsWith(".kicad_pro"));
    if (candidate) sendOpenPath(candidate);
    if (mainWindow) {
      if (mainWindow.isMinimized()) mainWindow.restore();
      mainWindow.focus();
    }
  });

  app.on("open-file", (event, filePath) => {
    event.preventDefault();
    sendOpenPath(filePath);
  });

  app.whenReady().then(async () => {
    createMenu();

    ipcMain.on("pcbai:get-api-token", (event) => {
      event.returnValue = apiToken;
    });
    ipcMain.handle("pcbai:desktop-config", () => ({
      apiBase,
      version: app.getVersion(),
      platform: process.platform,
      resourceRoot: resourceRoot(),
    }));
    ipcMain.handle("pcbai:open-project-dialog", async () => {
      if (!mainWindow) return null;
      const result = await dialog.showOpenDialog(mainWindow, {
        title: "Open KiCad project",
        properties: ["openFile"],
        filters: [{ name: "KiCad project", extensions: ["kicad_pro"] }],
      });
      return result.canceled ? null : result.filePaths[0];
    });
    ipcMain.handle("pcbai:secret-status", () => ({
      available: safeStorage.isEncryptionAvailable(),
      configured: secretAvailable(),
      storage: "OS-backed safeStorage",
    }));
    ipcMain.handle("pcbai:set-llm-secret", (_event, secret) => {
      if (typeof secret !== "string" || !secret.trim()) throw new Error("API key is empty");
      writeSecret(secret.trim());
      return { configured: true };
    });
    ipcMain.handle("pcbai:clear-llm-secret", () => {
      clearSecret();
      return { configured: false };
    });
    ipcMain.handle("pcbai:get-llm-settings", () => {
      const settings = readSettings();
      return {
        baseUrl: settings.llmBaseUrl || "",
        model: settings.llmModel || "",
        configured: secretAvailable(),
        encryptionAvailable: safeStorage.isEncryptionAvailable(),
      };
    });
    ipcMain.handle("pcbai:set-llm-settings", (_event, settings) => {
      const next = {
        ...readSettings(),
        llmBaseUrl: typeof settings?.baseUrl === "string" ? settings.baseUrl.trim() : "",
        llmModel: typeof settings?.model === "string" ? settings.model.trim() : "",
      };
      writeSettings(next);
      return { saved: true, restartRequired: true };
    });
    ipcMain.handle("pcbai:reveal-path", (_event, target) => {
      if (typeof target === "string" && target) shell.showItemInFolder(target);
    });

    if (app.isPackaged && process.env.PCBAI_UPDATE_FEED) {
      // Unsigned development builds do not enable updates. When a trusted HTTPS
      // feed and signed release process exist, this hook is the only activation point.
      const { autoUpdater } = require("electron-updater");
      autoUpdater.setFeedURL({ provider: "generic", url: process.env.PCBAI_UPDATE_FEED });
      void autoUpdater.checkForUpdatesAndNotify();
    }

    const initial = process.argv.find((arg) => arg.toLowerCase().endsWith(".kicad_pro"));
    if (initial) pendingOpenPaths.push(initial);
    await createWindow();

    app.on("activate", () => {
      if (BrowserWindow.getAllWindows().length === 0) void createWindow();
    });
  }).catch((error) => {
    console.error(error);
    app.quit();
  });

  app.on("window-all-closed", () => {
    stopApi();
    if (process.platform !== "darwin") app.quit();
  });

  app.on("before-quit", stopApi);
}
