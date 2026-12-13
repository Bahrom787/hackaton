import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import "@fontsource-variable/inter";
import "@fontsource-variable/manrope";
import "./styles/app.css";
import App from "./App";

// главный экран: запрос данных стартует параллельно с загрузкой кода страницы
if (location.pathname === "/") {
  window.__cgDashboard = fetch("/api/dashboard").then(async (r) => {
    if (!r.ok) { const e = new Error((await r.json().catch(() => ({}))).detail || r.statusText); e.status = r.status; throw e; }
    return r.json();
  });
  window.__cgDashboard.catch(() => {});
}

createRoot(document.getElementById("root")).render(
  <StrictMode>
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </StrictMode>
);
