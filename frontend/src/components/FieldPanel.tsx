import { Fragment, useMemo, useState } from "react";
import type { Band, Chunk, FieldDef, FieldResult, FieldType } from "../types";

export type Action = "pending" | "accepted" | "edited";
export interface FieldState {
  value: string;
  action: Action;
}

export const BAND_LABEL: Record<Band, string> = { high: "High", medium: "Medium", low: "Low", missing: "Not found" };

interface Props {
  fields: FieldDef[];
  library: FieldDef[];
  results: Record<string, FieldResult>;
  pending: Set<string>;
  waiting: boolean; // no files yet
  state: Record<string, FieldState>;
  selected: string | null;
  chunks: Record<string, Chunk>;
  onSelect: (key: string) => void;
  onChange: (key: string, value: string) => void;
  onAccept: (key: string) => void;
  onAdd: (f: FieldDef) => void;
  onRemove: (key: string) => void;
  onSaveDefaults: () => void;
  onShowSource: (key: string, chunkId: string) => void;
}

export function FieldPanel(p: Props) {
  const [picker, setPicker] = useState(false);
  const groups: [string, FieldDef[]][] = [];
  p.fields.forEach((f) => {
    const g = groups.find(([n]) => n === f.group);
    if (g) g[1].push(f);
    else groups.push([f.group, [f]]);
  });
  return (
    <div className="field-panel">
      <div className="fp-scroll">
        {groups.map(([g, fs]) => (
          <Fragment key={g}>
            <div className="group-title">{g}</div>
            {fs.map((f) => (
              <FieldCard key={f.key} f={f} {...p} />
            ))}
          </Fragment>
        ))}
        <div className="fp-footer">
          <button className="add-field-btn" onClick={() => setPicker(true)}>
            + Add field
          </button>
          <button className="link-btn" onClick={p.onSaveDefaults} title="Start future uploads with this field list">
            Save as my default fields
          </button>
        </div>
      </div>
      {picker && (
        <AddFieldPicker
          library={p.library.filter((l) => !p.fields.some((f) => f.key === l.key))}
          existing={p.fields}
          onAdd={(f) => {
            p.onAdd(f);
            setPicker(false);
          }}
          onClose={() => setPicker(false)}
        />
      )}
    </div>
  );
}

function FieldCard(p: Props & { f: FieldDef }) {
  const { f } = p;
  const r = p.results[f.key];
  const st = p.state[f.key] ?? { value: "", action: "pending" as Action };
  const loading = p.pending.has(f.key) && !r;
  const active = p.selected === f.key;
  const band: Band = r?.band ?? "missing";

  let input;
  const change = (v: string) => p.onChange(f.key, v);
  if (f.type === "enum" || f.type === "boolean") {
    const opts = f.type === "boolean" ? ["Yes", "No"] : f.options;
    input = (
      <select value={st.value} onChange={(e) => change(e.target.value)} onFocus={() => p.onSelect(f.key)}>
        <option value="">—</option>
        {opts.map((o) => (
          <option key={o}>{o}</option>
        ))}
        {st.value && !opts.includes(st.value) && <option>{st.value}</option>}
      </select>
    );
  } else if (f.type === "longtext") {
    input = <textarea rows={2} value={st.value} onChange={(e) => change(e.target.value)} onFocus={() => p.onSelect(f.key)} />;
  } else {
    input = (
      <input
        value={st.value}
        inputMode={f.type === "number" || f.type === "percent" ? "decimal" : undefined}
        placeholder={p.waiting ? "Waiting for files" : r && band === "missing" ? "Not in files – type a value" : ""}
        onChange={(e) => change(e.target.value)}
        onFocus={() => p.onSelect(f.key)}
      />
    );
  }

  const ext = (file: string) => file.split(".").pop() ?? "";
  const readAs =
    r?.raw_value && (r.value ?? "").replace(/,/g, "") !== r.raw_value.replace(/,/g, "")
      ? `${r.raw_value}${r.raw_unit ? " " + r.raw_unit : ""}`
      : null;

  return (
    <div className={`fcard ${active ? "active" : ""} st-${st.action}`} onClick={() => p.onSelect(f.key)}>
      <div className="fcard-top">
        <div className="fcard-label">
          {f.label}
          {f.required && <span className="req">*</span>}
        </div>
        {loading ? (
          <span className="badge shimmer-badge">Reading…</span>
        ) : r ? (
          <span className={`badge band-${band}`} title="Confidence, decided by code checks">
            <i className="dot" />
            {BAND_LABEL[band]}
            {band !== "missing" && <span className="pct">{Math.round(r.confidence * 100)}%</span>}
          </span>
        ) : null}
      </div>
      <div className="fcard-input">
        {loading ? (
          <div className="shimmer" />
        ) : (
          <div className={`input-group ${f.unit ? "has-unit" : ""}`}>
            {input}
            {f.unit && <span className="unit">{f.unit}</span>}
          </div>
        )}
        <div className="act-slot">
          {st.action === "accepted" ? (
            <span className="act done" title="Accepted">✓</span>
          ) : st.action === "edited" ? (
            <span className="act edited" title="Edited by you">✎</span>
          ) : st.value && !loading ? (
            <button
              className="act accept"
              title="Accept this value"
              onClick={(e) => {
                e.stopPropagation();
                p.onAccept(f.key);
              }}
            >
              ✓
            </button>
          ) : null}
        </div>
      </div>
      {!active && r && r.issues.length > 0 && (
        <div className="issue-hint" title={r.issues.join("\n")}>
          ⚠ {r.issues[0]}
        </div>
      )}
      {active && (
        <div className="fcard-detail" onClick={(e) => e.stopPropagation()}>
          {f.description && <p className="fd-desc">{f.description}</p>}
          {r && r.status !== "not_found" && (
            <>
              <div className={`fd-status s-${r.status}`}>
                <i className="dot" />
                {r.status === "found" ? "Stated in the files" : r.status === "derived" ? "Calculated from other figures" : "Files disagree"}
                {readAs && <span className="muted"> · read as “{readAs}”</span>}
              </div>
              {r.reasoning && (
                <section>
                  <h4 className="fd-h">Why</h4>
                  <p className="reasoning">{r.reasoning}</p>
                </section>
              )}
              {r.reasons.length + r.issues.length > 0 && (
                <section>
                  <h4 className="fd-h">Checks</h4>
                  <ul className="checks">
                    {r.issues.map((x, i) => (
                      <li key={"i" + i} className="bad">
                        <span className="ic">!</span>
                        {x}
                      </li>
                    ))}
                    {r.reasons.map((x, i) => (
                      <li key={"r" + i} className="ok">
                        <span className="ic">✓</span>
                        {x}
                      </li>
                    ))}
                  </ul>
                </section>
              )}
              {r.source_chunk_ids.some((cid) => p.chunks[cid]) && (
                <section>
                  <h4 className="fd-h">Source{r.source_chunk_ids.length > 1 ? "s" : ""}</h4>
                  <div className="sources">
                    {r.source_chunk_ids.map((cid) => {
                      const c = p.chunks[cid];
                      return c ? (
                        <button key={cid} className="source-chip" onClick={() => p.onShowSource(f.key, cid)}>
                          <span className={`file-ext ext-${ext(c.file)}`}>{ext(c.file)}</span>
                          <span className="src-file">{c.file}</span>
                          <span className="src-loc">{c.location}</span>
                          <span className="src-go">→</span>
                        </button>
                      ) : null;
                    })}
                  </div>
                </section>
              )}
              {r.alternatives.length > 0 && (
                <section>
                  <h4 className="fd-h">Other values found</h4>
                  <div className="alts">
                    {r.alternatives.map((a, i) => {
                      const c = a.chunk_id ? p.chunks[a.chunk_id] : undefined;
                      return (
                        <div key={i} className="alt">
                          <div className="alt-main">
                            <b className="alt-val">
                              {a.value} <span className="unit">{a.unit}</span>
                            </b>
                            {a.value && (
                              <button className="small-btn" onClick={() => p.onChange(f.key, a.value!)}>
                                Use
                              </button>
                            )}
                          </div>
                          {a.note && <div className="alt-note">{a.note}</div>}
                          {c && (
                            <button className="link-btn alt-src" onClick={() => p.onShowSource(f.key, a.chunk_id!)}>
                              {c.file} › {c.location}
                            </button>
                          )}
                        </div>
                      );
                    })}
                  </div>
                </section>
              )}
            </>
          )}
          {r && r.status === "not_found" && (
            <p className="fd-desc">{r.reasoning || "Not found in the uploaded files."} Type a value or leave it blank.</p>
          )}
          <div className="fcard-actions">
            <button className="link-btn danger small" onClick={() => p.onRemove(f.key)}>
              Remove field
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

const slug = (s: string) =>
  s.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "").replace(/^(\d)/, "f_$1") || "field";

const TYPES: { v: FieldType; label: string }[] = [
  { v: "text", label: "Short text" },
  { v: "longtext", label: "Long text" },
  { v: "number", label: "Number" },
  { v: "percent", label: "Percentage" },
  { v: "year", label: "Year" },
  { v: "date", label: "Date" },
  { v: "boolean", label: "Yes / No" },
];

function AddFieldPicker(p: { library: FieldDef[]; existing: FieldDef[]; onAdd: (f: FieldDef) => void; onClose: () => void }) {
  const [tab, setTab] = useState<"library" | "custom">(p.library.length ? "library" : "custom");
  const [q, setQ] = useState("");
  const [name, setName] = useState("");
  const [desc, setDesc] = useState("");
  const [type, setType] = useState<FieldType>("text");
  const [unit, setUnit] = useState("");
  const list = useMemo(
    () => p.library.filter((f) => !q || `${f.label} ${f.group} ${f.description}`.toLowerCase().includes(q.toLowerCase())),
    [p.library, q],
  );
  const addCustom = () => {
    let key = slug(name);
    let n = 2;
    while (p.existing.some((f) => f.key === key)) key = `${slug(name)}_${n++}`;
    p.onAdd({
      key, label: name.trim(), description: desc.trim(), type, unit: unit.trim() || null,
      options: [], group: "Additional", required: false, hints: "",
    });
  };
  return (
    <div className="modal-bg" onClick={p.onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <div className="modal-head">
          <div className="seg">
            <button className={tab === "library" ? "on" : ""} onClick={() => setTab("library")}>
              From library ({p.library.length})
            </button>
            <button className={tab === "custom" ? "on" : ""} onClick={() => setTab("custom")}>
              Custom field
            </button>
          </div>
          <button className="icon" onClick={p.onClose}>✕</button>
        </div>
        {tab === "library" ? (
          <>
            <input autoFocus placeholder="Search fields…" value={q} onChange={(e) => setQ(e.target.value)} />
            <div className="lib-list">
              {list.map((f) => (
                <button key={f.key} className="lib-item" onClick={() => p.onAdd(f)}>
                  <div>
                    <div className="lib-label">{f.label}</div>
                    <div className="small muted">
                      {f.group}
                      {f.unit ? ` · ${f.unit}` : ""}
                      {f.description ? ` · ${f.description}` : ""}
                    </div>
                  </div>
                  <span className="lib-add">+ Add</span>
                </button>
              ))}
              {!list.length && <div className="muted small pad">No matching fields. Try “Custom field”.</div>}
            </div>
          </>
        ) : (
          <div className="custom-form">
            <label>Field name</label>
            <input autoFocus value={name} placeholder="e.g. Water withdrawal" onChange={(e) => setName(e.target.value)} />
            <label>What should we look for?</label>
            <textarea
              rows={3}
              value={desc}
              placeholder="Describe it like you would to an analyst, e.g. 'Total water withdrawn across all sites in the reporting year, in m³.'"
              onChange={(e) => setDesc(e.target.value)}
            />
            <div className="row gap">
              <div className="grow">
                <label>Type</label>
                <select value={type} onChange={(e) => setType(e.target.value as FieldType)}>
                  {TYPES.map((t) => (
                    <option key={t.v} value={t.v}>
                      {t.label}
                    </option>
                  ))}
                </select>
              </div>
              {(type === "number" || type === "percent") && (
                <div className="grow">
                  <label>Unit</label>
                  <input value={unit} placeholder={type === "percent" ? "%" : "e.g. m³"} onChange={(e) => setUnit(e.target.value)} />
                </div>
              )}
            </div>
            <button className="primary" disabled={!name.trim()} onClick={addCustom}>
              Add and extract
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
