import type { FieldDef, FormDef, FormSummary, ModelOption, Submission, SubmissionSummary } from "./types";

async function req<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  if (!res.ok) {
    let msg = `${res.status} ${res.statusText}`;
    try {
      const body = await res.json();
      if (body.detail) msg = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {
      /* not json */
    }
    throw new Error(msg);
  }
  return res.json();
}

const json = (body: unknown, method = "POST"): RequestInit => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export const api = {
  health: () => req<{ ok: boolean; api_key_configured: boolean; default_model: string | null }>("/api/health"),
  models: () => req<{ default: string | null; models: ModelOption[] }>("/api/models"),
  forms: () => req<FormSummary[]>("/api/forms"),
  form: (id: string) => req<FormDef>(`/api/forms/${id}`),
  saveForm: (f: FormDef) => req<FormDef>(`/api/forms/${f.id}`, json(f, "PUT")),
  deleteForm: (id: string) => req(`/api/forms/${id}`, { method: "DELETE" }),
  submissions: () => req<SubmissionSummary[]>("/api/submissions"),
  submission: (id: string) => req<Submission>(`/api/submissions/${id}`),
  createSubmission: (formId: string, files: File[], fields: FieldDef[], model: string | null) => {
    const fd = new FormData();
    fd.append("form_id", formId);
    if (model) fd.append("model", model);
    fd.append("fields", JSON.stringify(fields));
    files.forEach((f) => fd.append("files", f));
    return req<{ id: string }>("/api/submissions", { method: "POST", body: fd });
  },
  addFiles: (id: string, files: File[]) => {
    const fd = new FormData();
    files.forEach((f) => fd.append("files", f));
    return req(`/api/submissions/${id}/files`, { method: "POST", body: fd });
  },
  addField: (id: string, f: FieldDef) => req<FieldDef>(`/api/submissions/${id}/fields`, json(f)),
  removeField: (id: string, key: string) => req(`/api/submissions/${id}/fields/${key}`, { method: "DELETE" }),
  saveDefaults: (formId: string, fields: FieldDef[]) => req<FormDef>(`/api/forms/${formId}/defaults`, json({ fields }, "PUT")),
  submit: (id: string, values: Record<string, { value: string | null; action: string }>) =>
    req(`/api/submissions/${id}/submit`, json({ values })),
};
