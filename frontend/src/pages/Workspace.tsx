import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api";
import { DocViewer, type Focus } from "../components/DocViewer";
import { BAND_LABEL, FieldPanel, type FieldState } from "../components/FieldPanel";
import type { Band, Chunk, FieldDef, FormDef, ModelOption, Submission } from "../types";

const FORM_ID = "supplier_emissions";
const ACCEPT = ".xlsx,.xlsm,.xls,.pptx,.docx,.pdf,.txt,.csv,.md";

export function Workspace({ id }: { id?: string }) {
  const [form, setForm] = useState<FormDef | null>(null);
  const [localFields, setLocalFields] = useState<FieldDef[]>([]);
  const [sub, setSub] = useState<Submission | null>(null);
  const [uploading, setUploading] = useState<string[]>([]);
  const [error, setError] = useState("");
  const [toast, setToast] = useState("");
  const [state, setState] = useState<Record<string, FieldState>>({});
  const applied = useRef<Record<string, string>>({}); // last extracted value shown per field
  const [selected, setSelected] = useState<string | null>(null);
  const [activeDoc, setActiveDoc] = useState(1);
  const [focus, setFocus] = useState<Focus | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const pollKey = useRef(0);
  const [models, setModels] = useState<ModelOption[]>([]);
  const [model, setModel] = useState<string | null>(null);

  useEffect(() => {
    api
      .models()
      .then((m) => {
        setModels(m.models);
        let saved: string | null = null;
        try {
          saved = localStorage.getItem("mc.model");
        } catch {
          /* storage unavailable */
        }
        const ok = (x: string | null) => !!x && m.models.some((o) => o.id === x && o.available);
        setModel(ok(saved) ? saved : m.default);
      })
      .catch(() => {});
  }, []);
  const pickModel = (m: string) => {
    setModel(m);
    try {
      localStorage.setItem("mc.model", m);
    } catch {
      /* ignore */
    }
  };

  useEffect(() => {
    api.form(FORM_ID).then((f) => {
      setForm(f);
      setLocalFields(f.defaults.length ? f.fields.filter((x) => f.defaults.includes(x.key)) : f.fields);
    });
  }, []);

  // reset when switching uploads
  useEffect(() => {
    setSub(null);
    setState({});
    applied.current = {};
    setSelected(null);
    setFocus(null);
    setActiveDoc(1);
    setError("");
  }, [id]);

  const load = useCallback(async () => {
    if (!id) return;
    const myKey = ++pollKey.current;
    try {
      const s = await api.submission(id);
      if (myKey !== pollKey.current) return;
      setSub(s);
      setUploading([]);
    } catch (e) {
      setError((e as Error).message);
    }
  }, [id]);

  // poll while anything is running
  useEffect(() => {
    if (!id) return;
    load();
  }, [id, load]);
  const running = !!sub && (sub.status === "queued" || sub.status === "extracting" || sub.pending.length > 0);
  useEffect(() => {
    if (!running) return;
    const t = window.setInterval(load, 1200);
    return () => window.clearInterval(t);
  }, [running, load]);

  const fields = sub ? sub.fields : localFields;
  const results = sub?.extraction?.results ?? {};

  // fill untouched fields with new extraction results; never overwrite the user's own edits
  useEffect(() => {
    if (!sub) return;
    setState((prev) => {
      const next = { ...prev };
      for (const f of sub.fields) {
        const v = results[f.key]?.value ?? "";
        const cur = next[f.key];
        if (!cur) next[f.key] = { value: v, action: "pending" };
        else if (cur.action === "pending" && cur.value === (applied.current[f.key] ?? "")) next[f.key] = { ...cur, value: v };
        applied.current[f.key] = v;
      }
      return next;
    });
  }, [sub]); // eslint-disable-line react-hooks/exhaustive-deps

  const chunks = useMemo(() => {
    const m: Record<string, Chunk> = {};
    sub?.docs?.forEach((d) => d.chunks.forEach((c) => (m[c.id] = c)));
    return m;
  }, [sub?.docs]);
  const cited = useMemo(() => new Set(Object.values(results).flatMap((r) => r.source_chunk_ids)), [results]);

  const focusOn = (key: string, chunkId?: string) => {
    const r = results[key];
    const ids = chunkId ? [chunkId] : r?.source_chunk_ids ?? [];
    const c = chunks[ids[0]];
    if (c) setActiveDoc(c.doc_index);
    const alt = chunkId ? r?.alternatives.find((a) => a.chunk_id === chunkId) : undefined;
    setFocus({ chunkIds: ids, quote: alt?.quote ?? r?.quote ?? null, nonce: Date.now() });
  };

  // when the selected field's result arrives after selection (e.g. a just-added field), jump to its source
  const focusedWithResult = useRef<string | null>(null);
  useEffect(() => {
    if (!selected) return;
    const r = results[selected];
    const sig = r ? `${selected}:${r.source_chunk_ids.join(",")}` : null;
    if (sig && focusedWithResult.current !== sig && Object.keys(chunks).length) {
      focusedWithResult.current = sig;
      focusOn(selected);
    }
  }, [selected, results, chunks]); // eslint-disable-line react-hooks/exhaustive-deps

  const select = (key: string) => {
    if (selected !== key) {
      setSelected(key);
      focusOn(key);
    }
  };

  // ---------------------------------------------------------------- actions
  const startUpload = async (files: File[]) => {
    if (!files.length) return;
    setError("");
    setUploading(files.map((f) => f.name));
    try {
      if (id) {
        await api.addFiles(id, files);
        await load();
      } else {
        const { id: newId } = await api.createSubmission(FORM_ID, files, localFields, model);
        window.location.hash = `#/s/${newId}`;
      }
    } catch (e) {
      setError((e as Error).message);
      setUploading([]);
    }
  };

  const addField = async (f: FieldDef) => {
    if (fields.some((x) => x.key === f.key)) return;
    if (id) {
      try {
        const added = await api.addField(id, f);
        setSelected(added.key);
        await load();
      } catch (e) {
        setError((e as Error).message);
      }
    } else {
      setLocalFields([...localFields, f]);
    }
  };

  const removeField = async (key: string) => {
    if (fields.length <= 1) return;
    if (id) {
      await api.removeField(id, key);
      await load();
    } else setLocalFields(localFields.filter((f) => f.key !== key));
    if (selected === key) setSelected(null);
  };

  const saveDefaults = async () => {
    try {
      const f = await api.saveDefaults(FORM_ID, fields);
      setForm(f);
      setToast(`Saved ${fields.length} fields as your default`);
      window.setTimeout(() => setToast(""), 2500);
    } catch (e) {
      setError((e as Error).message);
    }
  };

  const setField = (key: string, patch: Partial<FieldState>) =>
    setState((s) => ({ ...s, [key]: { ...(s[key] ?? { value: "", action: "pending" }), ...patch } }));

  const counts = { high: 0, medium: 0, low: 0, missing: 0 } as Record<Band, number>;
  fields.forEach((f) => results[f.key] && counts[results[f.key].band]++);
  const toReview = fields.filter((f) => state[f.key]?.action === "pending" && state[f.key]?.value);
  const missingReq = fields.filter((f) => f.required && !state[f.key]?.value?.trim());
  const done = fields.length - toReview.length;

  const acceptAllHigh = () =>
    setState((s) => {
      const n = { ...s };
      fields.forEach((f) => {
        if (results[f.key]?.band === "high" && n[f.key]?.action === "pending") n[f.key] = { ...n[f.key], action: "accepted" };
      });
      return n;
    });

  const submit = async () => {
    if (!id) return;
    setSubmitting(true);
    try {
      const values: Record<string, { value: string | null; action: string }> = {};
      fields.forEach((f) => {
        const st = state[f.key] ?? { value: "", action: "pending" };
        const v = st.value.trim();
        values[f.key] = { value: v || null, action: !v ? "left_blank" : st.action === "edited" ? "edited" : "accepted" };
      });
      await api.submit(id, values);
      await load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSubmitting(false);
    }
  };

  if (sub?.status === "submitted") return <Submitted sub={sub} />;

  const statusText = !id
    ? "Add files to start"
    : sub?.status === "failed"
      ? "Extraction failed"
      : running
        ? sub?.progress || "Reading files…"
        : "Ready for review";

  return (
    <div className="workspace">
      <div className="ws-head">
        <div className="ws-title">
          <h2>{form?.name ?? "…"}</h2>
          <span className={`status-chip ${running ? "busy" : sub?.status === "failed" ? "fail" : id ? "ready" : ""}`}>
            {running && <span className="mini-spin" />} {statusText}
          </span>
        </div>
        {id && sub?.extraction && (
          <div className="stats">
            {(["high", "medium", "low", "missing"] as Band[]).map((b) => (
              <span key={b} className={`stat band-${b}`}>
                <b>{counts[b]}</b> {BAND_LABEL[b]}
              </span>
            ))}
          </div>
        )}
        <div className="head-actions">
          {!id && <ModelPicker models={models} value={model} onChange={pickModel} />}
          {id && sub?.model && (
            <span className="model-tag" title="Model used for this upload">
              {models.find((m) => m.id === sub.model)?.label ?? sub.model}
            </span>
          )}
          {id && (
            <>
              <span className="small muted">
                {done}/{fields.length} reviewed
              </span>
              <button onClick={acceptAllHigh} disabled={!counts.high}>
                ✓ Accept all high
              </button>
              <button
                className="primary"
                disabled={submitting || running || !!toReview.length || !!missingReq.length}
                title={
                  running
                    ? "Still reading"
                    : missingReq.length
                      ? `Required: ${missingReq.map((f) => f.label).join(", ")}`
                      : toReview.length
                        ? `${toReview.length} field(s) to review`
                        : "Submit"
                }
                onClick={submit}
              >
                {submitting ? "Submitting…" : "Submit"}
              </button>
            </>
          )}
        </div>
      </div>
      {error && (
        <div className="banner error" onClick={() => setError("")}>
          {error}
        </div>
      )}
      {sub?.error && sub.status !== "failed" && <div className="banner warn small">{sub.error}</div>}
      {toast && <div className="toast">{toast}</div>}

      <div className="ws-split">
        <section className="ws-left">
          {!id && !uploading.length ? (
            <DropZone onFiles={startUpload} />
          ) : (
            <DocViewer
              sid={id}
              docs={sub?.docs ?? []}
              pendingFiles={uploading}
              active={activeDoc}
              setActive={setActiveDoc}
              focus={focus}
              cited={cited}
              onChunkClick={(cid) => {
                const k = fields.find((f) => results[f.key]?.source_chunk_ids.includes(cid))?.key;
                if (k) {
                  setSelected(k);
                  setFocus({ chunkIds: [cid], quote: results[k].quote, nonce: Date.now() });
                }
              }}
              onAddFiles={startUpload}
            />
          )}
          {sub?.status === "failed" && <div className="banner error">{sub.error}</div>}
        </section>
        <section className="ws-right">
          <div className="fp-head">
            <b>Fields</b> <span className="muted small">({fields.length})</span>
            {!id && <span className="muted small"> · they fill in automatically once you add files</span>}
          </div>
          <FieldPanel
            fields={fields}
            library={form?.fields ?? []}
            results={results}
            pending={new Set(sub?.pending ?? [])}
            waiting={!id}
            state={state}
            selected={selected}
            chunks={chunks}
            onSelect={select}
            onChange={(k, v) => setField(k, { value: v, action: v === (results[k]?.value ?? "") ? "pending" : "edited" })}
            onAccept={(k) => setField(k, { action: "accepted" })}
            onAdd={addField}
            onRemove={removeField}
            onSaveDefaults={saveDefaults}
            onShowSource={(k, cid) => {
              setSelected(k);
              focusOn(k, cid);
            }}
          />
        </section>
      </div>
    </div>
  );
}

function ModelPicker({
  models,
  value,
  onChange,
}: {
  models: ModelOption[];
  value: string | null;
  onChange: (m: string) => void;
}) {
  if (!models.length) return null;
  const providers = [...new Set(models.map((m) => m.provider))];
  const known = models.some((m) => m.id === value);
  return (
    <label className="model-picker" title="Model used to read the files. Providers appear once their key is in .env.">
      <span>Model</span>
      <select value={value ?? ""} onChange={(e) => onChange(e.target.value)}>
        {!value && <option value="">No provider configured</option>}
        {value && !known && <option value={value}>{value}</option>}
        {providers.map((p) => {
          const ms = models.filter((m) => m.provider === p);
          return (
            <optgroup key={p} label={ms[0].provider_label + (ms.some((m) => m.available) ? "" : ` (${ms[0].missing})`)}>
              {ms.map((m) => (
                <option key={m.id} value={m.id} disabled={!m.available}>
                  {m.label}
                </option>
              ))}
            </optgroup>
          );
        })}
      </select>
    </label>
  );
}

function DropZone({ onFiles }: { onFiles: (f: File[]) => void }) {
  const [drag, setDrag] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  return (
    <div
      className={`big-drop ${drag ? "drag" : ""}`}
      onDragOver={(e) => {
        e.preventDefault();
        setDrag(true);
      }}
      onDragLeave={() => setDrag(false)}
      onDrop={(e) => {
        e.preventDefault();
        setDrag(false);
        onFiles(Array.from(e.dataTransfer.files));
      }}
      onClick={() => input.current?.click()}
      role="button"
      tabIndex={0}
    >
      <input ref={input} type="file" multiple hidden accept={ACCEPT} onChange={(e) => onFiles(Array.from(e.target.files ?? []))} />
      <div className="drop-art">
        <span className="doc-ic xlsx">XLS</span>
        <span className="doc-ic pptx">PPT</span>
        <span className="doc-ic pdf">PDF</span>
        <span className="doc-ic docx">DOC</span>
      </div>
      <div className="drop-eyebrow">Supplier emissions</div>
      <h2>Drop your files here</h2>
      <p className="muted">
        Sustainability reports, GHG inventories, customer decks, methodology notes.
        <br />
        Several files at once is fine; we combine them.
      </p>
      <button className="primary">Browse files</button>
      <p className="small muted">Excel · PowerPoint · Word · PDF</p>
    </div>
  );
}

function Submitted({ sub }: { sub: Submission }) {
  const audit = sub.audit;
  const n = (a: string) => audit.filter((x) => x.action === a).length;
  return (
    <div className="card submitted">
      <h2>✓ Submitted</h2>
      <p className="muted">
        {n("accepted")} accepted as extracted · {n("edited")} edited · {n("left_blank")} left blank
      </p>
      <table className="list">
        <thead>
          <tr>
            <th>Field</th>
            <th>Submitted value</th>
            <th>Extracted</th>
            <th>Action</th>
          </tr>
        </thead>
        <tbody>
          {sub.fields.map((f) => {
            const fin = sub.final?.[f.key];
            const a = audit.find((x) => x.field_key === f.key);
            return (
              <tr key={f.key}>
                <td>{f.label}</td>
                <td>
                  <b>{fin?.value ?? "—"}</b> {fin?.value && f.unit}
                </td>
                <td className="muted">{a?.extracted_value ?? "—"}</td>
                <td>
                  <span className={`pill ${a?.action === "edited" ? "edited" : a?.action === "accepted" ? "ok" : ""}`}>{a?.action}</span>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <a href="#/">← New upload</a>
    </div>
  );
}
