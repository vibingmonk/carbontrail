export type FieldType = "number" | "percent" | "text" | "longtext" | "date" | "year" | "enum" | "boolean";

export interface FieldDef {
  key: string;
  label: string;
  description: string;
  type: FieldType;
  unit: string | null;
  options: string[];
  group: string;
  required: boolean;
  hints: string;
}

export interface FormDef {
  id: string;
  name: string;
  description: string;
  instructions: string;
  fields: FieldDef[];
  defaults: string[];
  rules: unknown[];
}

export interface FormSummary {
  id: string;
  name: string;
  description: string;
  field_count: number;
}

export interface Chunk {
  id: string;
  doc_index: number;
  file: string;
  location: string;
  text: string;
  kind: "text" | "table_row" | "chart" | "image";
  ref: ChunkRef;
}

export interface ChunkRef {
  // excel
  sheet?: string;
  row?: number;
  cells?: Record<string, string> | string[];
  // pptx / docx
  slide?: number;
  role?: "title" | "body" | "table" | "chart" | "notes" | "heading";
  level?: number;
  table?: number;
  para?: number;
  chart?: { title: string; categories: string[]; series: { name: string; values: (number | null)[] }[] };
  // pdf
  page?: number;
  pw?: number;
  ph?: number;
  bbox?: [number, number, number, number];
  // text
  line?: number;
}

export interface ParsedDoc {
  index: number;
  file: string;
  file_type: string;
  chunks: Chunk[];
  page_count: number;
  warnings: string[];
}

export interface Alternative {
  value: string | null;
  unit: string | null;
  chunk_id: string | null;
  quote: string | null;
  note: string;
}

export type Band = "high" | "medium" | "low" | "missing";

export interface FieldResult {
  key: string;
  status: "found" | "derived" | "conflicting" | "not_found";
  raw_value: string | null;
  raw_unit: string | null;
  value: string | null;
  unit: string | null;
  source_chunk_ids: string[];
  quote: string | null;
  reasoning: string;
  model_confidence: "high" | "medium" | "low";
  alternatives: Alternative[];
  evidence_verified: boolean;
  confidence: number;
  band: Band;
  reasons: string[];
  issues: string[];
}

export interface Submission {
  id: string;
  form_id: string;
  status: "queued" | "extracting" | "review" | "submitted" | "failed";
  progress: string | null;
  files: { name: string; stored: string; size: number }[];
  docs: ParsedDoc[] | null;
  extraction: {
    results: Record<string, FieldResult>;
    usage: Record<string, number>;
    model: string;
    seconds: number;
  } | null;
  final: Record<string, { value: string | null; unit: string | null; action: string }> | null;
  fields: FieldDef[];
  pending: string[];
  model: string | null;
  error: string | null;
  created_at: number;
  form: FormDef;
  audit: { field_key: string; action: string; extracted_value: string | null; final_value: string | null }[];
}

export interface SubmissionSummary {
  id: string;
  form_id: string;
  status: Submission["status"];
  files: { name: string }[];
  model: string | null;
  created_at: number;
}

export interface ModelOption {
  id: string; // "provider:model"
  label: string;
  provider: string;
  provider_label: string;
  available: boolean;
  missing: string; // what to set in .env when not available
}
