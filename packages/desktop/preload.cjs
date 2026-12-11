const { contextBridge, ipcRenderer, webUtils } = require("electron");

function argumentValue(prefix) {
  const match = process.argv.find((arg) => arg.startsWith(prefix));
  return match ? match.slice(prefix.length) : "";
}

const apiBase = argumentValue("--pcbai-api-base=");
const token = ipcRenderer.sendSync("pcbai:get-api-token");

contextBridge.exposeInMainWorld("pcbaiDesktop", {
  apiBase,
  token,
  isDesktop: true,
  getConfig: () => ipcRenderer.invoke("pcbai:desktop-config"),
  openProjectDialog: () => ipcRenderer.invoke("pcbai:open-project-dialog"),
  getPathForFile: (file) => webUtils.getPathForFile(file),
  onOpenProjectFile: (callback) => {
    const listener = (_event, filePath) => callback(filePath);
    ipcRenderer.on("pcbai:open-project-file", listener);
    return () => ipcRenderer.removeListener("pcbai:open-project-file", listener);
  },
  onWorkspace: (callback) => {
    const listener = (_event, workspace) => callback(workspace);
    ipcRenderer.on("pcbai:workspace", listener);
    return () => ipcRenderer.removeListener("pcbai:workspace", listener);
  },
  getLlmSettings: () => ipcRenderer.invoke("pcbai:get-llm-settings"),
  setLlmSettings: (settings) => ipcRenderer.invoke("pcbai:set-llm-settings", settings),
  setLlmSecret: (secret) => ipcRenderer.invoke("pcbai:set-llm-secret", secret),
  clearLlmSecret: () => ipcRenderer.invoke("pcbai:clear-llm-secret"),
  revealPath: (target) => ipcRenderer.invoke("pcbai:reveal-path", target),
});
