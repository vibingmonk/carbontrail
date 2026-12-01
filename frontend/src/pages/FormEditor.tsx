import { useEffect, useState } from "react";
import { api } from "../api";
import type { FieldDef, FieldType, FormDef, FormSummary } from "../types";

const TYPES: FieldType[] = ["text", "longtext", "number", "percent", "year", "date", "enum", "boolean"];

const slug = (s: string) =>
  s.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "").replace(/^(\d)/, "f_$1") || "field";

const blankField = (n: number): FieldDef => ({
  key: `new_field_${n}`,
  label: "New field",
  description: "",
  type: "text",
  unit: null,
  options: [],
  group: "General",
  required: false,
  hints: "",
});

export function FormEditor({ id }: { id: string }) {
  const [forms, setForms] = useState<FormSummary[]>([]);
  const [form, setForm] = useState<FormDef | null>(null);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");

  useEffect(() => {
    api.forms().then(setForms);
    api.form(id).then(setForm).catch((e) => setErr(e.message));
  }, [id]);

  if (err && !form) return <div className="banner error">{err}</div>;
  if (!form) return <div className="muted pad">Loading…</div>;

  const upd = (i: number, patch: Partial<FieldDef>) =>
    setForm({ ...form, fields: form.fields.map((f, j) => (j === i ? { ...f, ...patch } : f)) });

  const save = async () => {
    setErr("");
    try {
      await api.saveForm(form);
      setMsg("Saved. New uploads will use these fields.");
      setTimeout(() => setMsg(""), 3000);
      api.forms().then(setForms);
    } catch (e) {
      setErr((e as Error).message);
    }
  };

  const duplicate = async () => {
    const name = prompt("Name for the new form", `${form.name} (copy)`);
    if (!name) return;
    const copy = { ...form, id: slug(name), name };
    try {
      await api.saveForm(copy);
      window.location.hash = `#/forms/${copy.id}`;
    } catch (e) {
      setErr((e as Error).message);
    }
  };

  const blank = async () => {
    const name = prompt("Name for the new form");
    if (!name) return;
    const f: FormDef = { id: slug(name), name, description: "", instructions: "", fields: [blankField(1)], defaults: [], rules: [] };
    try {
      await api.saveForm(f);
      window.location.hash = `#/forms/${f.id}`;
    } catch (e) {
      setErr((e as Error).message);
    }
  };

  return (
    <div className="editor">
      <div className="card">
        <div className="row gap wrap">
          <select value={id} onChange={(e) => (window.location.hash = `#/forms/${e.target.value}`)}>
            {forms.map((f) => (
              <option key={f.id} value={f.id}>
                {f.name}
              </option>
            ))}
          </select>
          <button onClick={duplicate}>Duplicate</button>
          <button onClick={blank}>New blank form</button>
          <span className="grow" />
          {msg && <span className="ok-text">{msg}</span>}
          <button className="primary" onClick={save}>
            Save fields
          </button>
        </div>
        {err && <div className="banner error">{err}</div>}
        <label className="field-label">Form name</label>
        <input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
        <label className="field-label">Context for the extractor</label>
        <textarea
          rows={3}
          value={form.instructions}
          placeholder="What kind of documents are these? Any domain rules (e.g. which year to use, terminology)?"
          onChange={(e) => setForm({ ...form, instructions: e.target.value })}
        />
      </div>

      <div className="card">
        <h3>
          Field library ({form.fields.length}) · {form.defaults.length || form.fields.length} shown by default
        </h3>
        <p className="muted small">
          Fields marked <b>Default</b> appear on every new upload; the rest can be added from “+ Add field”. Describe each
          field the way you would to a new analyst. Good descriptions are the biggest lever on accuracy.
        </p>
        {form.fields.map((f, i) => (
          <div key={i} className="field-edit">
            <div className="fe-grid">
              <div>
                <label>Label</label>
                <input
                  value={f.label}
                  onChange={(e) => upd(i, { label: e.target.value })}
                  onBlur={() => f.key.startsWith("new_field") && upd(i, { key: slug(f.label) })}
                />
              </div>
              <div>
                <label>Key</label>
                <input value={f.key} onChange={(e) => upd(i, { key: slug(e.target.value) })} />
              </div>
              <div>
                <label>Type</label>
                <select value={f.type} onChange={(e) => upd(i, { type: e.target.value as FieldType })}>
                  {TYPES.map((t) => (
                    <option key={t}>{t}</option>
                  ))}
                </select>
              </div>
              <div>
                <label>Unit</label>
                <input
                  value={f.unit ?? ""}
                  placeholder={f.type === "number" ? "e.g. tCO2e" : ""}
                  onChange={(e) => upd(i, { unit: e.target.value || null })}
                />
              </div>
              <div>
                <label>Group</label>
                <input value={f.group} onChange={(e) => upd(i, { group: e.target.value })} />
              </div>
              <div className="fe-check">
                <label>
                  <input type="checkbox" checked={f.required} onChange={(e) => upd(i, { required: e.target.checked })} />{" "}
                  Required
                </label>
                <label title="New uploads start with this field">
                  <input
                    type="checkbox"
                    checked={form.defaults.includes(f.key)}
                    onChange={(e) =>
                      setForm({
                        ...form,
                        defaults: e.target.checked ? [...form.defaults, f.key] : form.defaults.filter((k) => k !== f.key),
                      })
                    }
                  />{" "}
                  Default
                </label>
              </div>
            </div>
            <div className="fe-grid2">
              <div>
                <label>Description</label>
                <textarea rows={2} value={f.description} onChange={(e) => upd(i, { description: e.target.value })} />
              </div>
              <div>
                <label>Hints (synonyms, where it usually appears)</label>
                <textarea rows={2} value={f.hints} onChange={(e) => upd(i, { hints: e.target.value })} />
              </div>
            </div>
            {f.type === "enum" && (
              <div>
                <label>Options (comma separated)</label>
                <input
                  value={f.options.join(", ")}
                  onChange={(e) => upd(i, { options: e.target.value.split(",").map((s) => s.trim()).filter(Boolean) })}
                />
              </div>
            )}
            <div className="row gap fe-actions">
              <button
                className="small-btn"
                disabled={i === 0}
                onClick={() => {
                  const fs = [...form.fields];
                  [fs[i - 1], fs[i]] = [fs[i], fs[i - 1]];
                  setForm({ ...form, fields: fs });
                }}
              >
                ↑
              </button>
              <button
                className="small-btn"
                disabled={i === form.fields.length - 1}
                onClick={() => {
                  const fs = [...form.fields];
                  [fs[i + 1], fs[i]] = [fs[i], fs[i + 1]];
                  setForm({ ...form, fields: fs });
                }}
              >
                ↓
              </button>
              <button
                className="small-btn danger"
                onClick={() => setForm({ ...form, fields: form.fields.filter((_, j) => j !== i) })}
              >
                Remove
              </button>
            </div>
          </div>
        ))}
        <button
          onClick={() =>
            setForm({
              ...form,
              fields: [...form.fields, { ...blankField(form.fields.length + 1), group: form.fields.at(-1)?.group ?? "General" }],
            })
          }
        >
          + Add field
        </button>
      </div>
    </div>
  );
}
