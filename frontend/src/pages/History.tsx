import { useEffect, useState } from "react";
import { api } from "../api";
import type { SubmissionSummary } from "../types";

export function History() {
  const [subs, setSubs] = useState<SubmissionSummary[] | null>(null);
  useEffect(() => {
    api.submissions().then(setSubs);
  }, []);
  return (
    <div className="card narrow">
      <h2>Uploads</h2>
      {!subs ? (
        <div className="muted">Loading…</div>
      ) : !subs.length ? (
        <div className="muted">
          Nothing yet. <a href="#/">Start an upload</a>.
        </div>
      ) : (
        <table className="list">
          <tbody>
            {subs.map((s) => (
              <tr key={s.id} onClick={() => (window.location.hash = `#/s/${s.id}`)}>
                <td>{s.files.map((f) => f.name).join(", ") || "—"}</td>
                <td className="mono small muted">{s.model ?? "—"}</td>
                <td>
                  <span className={`pill status-${s.status}`}>{s.status}</span>
                </td>
                <td className="muted small">{new Date(s.created_at * 1000).toLocaleString()}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
