import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import "./styles.css";
import { api } from "./api";
import { Workspace } from "./pages/Workspace";
import { History } from "./pages/History";
import { FormEditor } from "./pages/FormEditor";

function useHashRoute() {
  const [hash, setHash] = useState(window.location.hash || "#/");
  useEffect(() => {
    const on = () => setHash(window.location.hash || "#/");
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return hash.replace(/^#/, "");
}

function App() {
  const route = useHashRoute();
  const [keyOk, setKeyOk] = useState(true);
  useEffect(() => {
    api.health().then((h) => setKeyOk(h.api_key_configured)).catch(() => setKeyOk(false));
  }, []);

  let page: React.ReactNode;
  const sub = route.match(/^\/s\/([\w-]+)/);
  const form = route.match(/^\/forms\/([\w-]+)/);
  const full = !form && route !== "/history";
  if (sub) page = <Workspace key={sub[1]} id={sub[1]} />;
  else if (form) page = <FormEditor id={form[1]} />;
  else if (route === "/history") page = <History />;
  else page = <Workspace key="new" />;

  return (
    <div className="app">
      <header className="topbar">
        <a href="#/" className="brand">
          <span className="logo">◆</span> CarbonTrail
        </a>
        <nav>
          <a href="#/">New upload</a>
          <a href="#/history">History</a>
          <a href="#/forms/supplier_emissions">Field library</a>
        </nav>
      </header>
      {!keyOk && (
        <div className="banner warn">
          No model provider configured. Add an API key for any provider (Anthropic, OpenAI, Gemini…) to{" "}
          <code>.env</code> and restart. See <code>.env.example</code>.
        </div>
      )}
      <main className={full ? "full" : ""}>{page}</main>
    </div>
  );
}

createRoot(document.getElementById("root")!).render(<App />);
