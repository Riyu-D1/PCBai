import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter, HashRouter } from "react-router-dom";
import App from "./App";
import "./index.css";

const isDesktop = Boolean(window.pcbaiDesktop?.isDesktop);
const Router = isDesktop ? HashRouter : BrowserRouter;
const basename = !isDesktop && (window.location.pathname === "/app" || window.location.pathname.startsWith("/app/")) ? "/app" : "/";

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <Router basename={basename}>
      <App />
    </Router>
  </React.StrictMode>,
);
