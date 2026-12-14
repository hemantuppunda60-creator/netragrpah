const { app, BrowserWindow, Menu, ipcMain, shell, dialog } = require("electron");
const path = require("path");
const http = require("http");
const { spawn } = require("child_process");
const fs = require("fs");

const APP_URL = process.env.NETRAGRAPH_URL || "http://localhost:8080";
const REPO_ROOT = findRepoRoot();

let mainWindow = null;
let startedStackThisSession = false;

function findRepoRoot() {
  const candidates = [
    process.env.NETRAGRAPH_ROOT,
    path.resolve(__dirname, ".."),
    path.resolve(process.resourcesPath || "", ".."),
    process.cwd(),
  ].filter(Boolean);
  for (const dir of candidates) {
    if (fs.existsSync(path.join(dir, "docker-compose.yml"))) {
      return dir;
    }
  }
  return path.resolve(__dirname, "..");
}

function checkHealth(timeoutMs = 2000) {
  return new Promise((resolve) => {
    const req = http.get(`${APP_URL}/api/health`, { timeout: timeoutMs }, (res) => {
      res.resume();
      resolve(res.statusCode >= 200 && res.statusCode < 500);
    });
    req.on("error", () => resolve(false));
    req.on("timeout", () => {
      req.destroy();
      resolve(false);
    });
  });
}

function runCompose(args) {
  return new Promise((resolve) => {
    const child = spawn("docker", ["compose", ...args], {
      cwd: REPO_ROOT,
      windowsHide: true,
      stdio: ["ignore", "pipe", "pipe"],
    });
    let stderr = "";
    child.stderr.on("data", (d) => {
      stderr += d.toString();
    });
    child.on("error", (err) => resolve({ ok: false, stderr: err.message }));
    child.on("close", (code) => resolve({ ok: code === 0, stderr }));
  });
}

function sendStatus(message, error = false) {
  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.webContents.send("desktop-status", { message, error });
  }
}

async function bootAndLoad() {
  sendStatus("Checking local NetraGraph services...");
  let healthy = await checkHealth();

  if (!healthy) {
    sendStatus("Starting local NetraGraph Docker stack...");
    const up = await runCompose(["up", "-d"]);
    if (!up.ok) {
      sendStatus(
        "Could not reach NetraGraph or start Docker Compose. Make sure Docker Desktop is running, then click Retry.",
        true
      );
      return;
    }
    startedStackThisSession = true;

    for (let i = 0; i < 45; i++) {
      sendStatus(`Waiting for NetraGraph backend (${i + 1}/45)...`);
      healthy = await checkHealth();
      if (healthy) break;
      await new Promise((r) => setTimeout(r, 2000));
    }
  }

  if (!healthy) {
    sendStatus("NetraGraph backend did not become ready in time. Check Docker Desktop and click Retry.", true);
    return;
  }

  if (mainWindow && !mainWindow.isDestroyed()) {
    await mainWindow.loadURL(APP_URL);
  }
}

function buildMenu() {
  const template = [
    {
      label: "File",
      submenu: [
        { role: "quit", label: "Exit NetraGraph" },
      ],
    },
    {
      label: "View",
      submenu: [
        { role: "reload" },
        { role: "forceReload" },
        { type: "separator" },
        { role: "resetZoom" },
        { role: "zoomIn" },
        { role: "zoomOut" },
        { type: "separator" },
        { role: "togglefullscreen" },
        { role: "toggleDevTools" },
      ],
    },
    {
      label: "Server",
      submenu: [
        {
          label: "Open Home",
          click: () => mainWindow && mainWindow.loadURL(APP_URL),
        },
        {
          label: "Restart Local Backend",
          click: async () => {
            if (!mainWindow) return;
            await mainWindow.loadFile(path.join(__dirname, "splash.html"));
            sendStatus("Restarting local NetraGraph services...");
            await runCompose(["restart", "backend", "worker", "gateway"]);
            await bootAndLoad();
          },
        },
        {
          label: "Stop Local Backend",
          click: async () => {
            const ans = await dialog.showMessageBox(mainWindow, {
              type: "question",
              buttons: ["Stop Services", "Cancel"],
              defaultId: 1,
              title: "Stop NetraGraph Backend",
              message: "Stop all local NetraGraph Docker containers?",
            });
            if (ans.response === 0) {
              await runCompose(["stop"]);
              app.quit();
            }
          },
        },
      ],
    },
  ];
  Menu.setApplicationMenu(Menu.buildFromTemplate(template));
}

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1400,
    height: 900,
    minWidth: 1024,
    minHeight: 700,
    title: "NetraGraph",
    icon: path.join(__dirname, "assets", "icon.png"),
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });

  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    if (url.startsWith(APP_URL)) {
      return { action: "allow" };
    }
    shell.openExternal(url);
    return { action: "deny" };
  });

  mainWindow.loadFile(path.join(__dirname, "splash.html")).then(() => {
    bootAndLoad();
  });

  mainWindow.on("closed", () => {
    mainWindow = null;
  });
}

ipcMain.on("desktop-retry", () => {
  bootAndLoad();
});

ipcMain.on("desktop-open-external", (_ev, url) => {
  shell.openExternal(url);
});

app.whenReady().then(() => {
  buildMenu();
  createWindow();

  app.on("activate", () => {
    if (BrowserWindow.getAllWindows().length === 0) {
      createWindow();
    }
  });
});

app.on("window-all-closed", async () => {
  if (startedStackThisSession) {
    await runCompose(["stop"]);
  }
  if (process.platform !== "darwin") {
    app.quit();
  }
});
