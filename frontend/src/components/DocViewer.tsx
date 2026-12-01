import { useEffect, useMemo, useRef, useState } from "react";
import type { Chunk, ParsedDoc } from "../types";

export interface Focus {
  chunkIds: string[];
  quote: string | null;
  nonce: number;
}

interface Props {
  sid?: string;
  docs: ParsedDoc[];
  pendingFiles: string[]; // uploaded but not parsed yet
  active: number; // doc index
  setActive: (i: number) => void;
  focus: Focus | null;
  cited: Set<string>; // all chunk ids cited by some field
  onChunkClick: (chunkId: string) => void;
  onAddFiles: (files: File[]) => void;
}

const norm = (s: string) => s.toLowerCase().replace(/\s+/g, " ").trim();

export function Mark({ text, quote }: { text: string; quote: string | null }) {
  if (!quote) return <>{text}</>;
  const q = quote.trim();
  const i = text.toLowerCase().indexOf(q.toLowerCase());
  if (i < 0 || !q) return <>{text}</>;
  return (
    <>
      {text.slice(0, i)}
      <mark>{text.slice(i, i + q.length)}</mark>
      {text.slice(i + q.length)}
    </>
  );
}

export function DocViewer(p: Props) {
  const doc = p.docs.find((d) => d.index === p.active) ?? p.docs[0];
  const scroller = useRef<HTMLDivElement>(null);
  const addInput = useRef<HTMLInputElement>(null);

  // jump to the focused chunk
  useEffect(() => {
    if (!p.focus?.chunkIds.length) return;
    const t = window.setTimeout(() => {
      const el = scroller.current?.querySelector(`[data-chunk="${p.focus!.chunkIds[0]}"]`);
      el?.scrollIntoView({ behavior: "smooth", block: "center" });
    }, 60);
    return () => window.clearTimeout(t);
  }, [p.focus?.nonce, p.active]);

  const cls = (c: Chunk) =>
    p.focus?.chunkIds.includes(c.id) ? "hl-active" : p.cited.has(c.id) ? "hl-cited" : "";
  const quoteFor = (c: Chunk) => (p.focus?.chunkIds.includes(c.id) ? p.focus.quote : null);
  const common = { cls, quoteFor, onClick: p.onChunkClick };

  return (
    <div className="viewer">
      <div className="viewer-tabs">
        {p.docs.map((d) => (
          <button key={d.index} className={`vtab ${d.index === doc?.index ? "on" : ""}`} onClick={() => p.setActive(d.index)}>
            <span className={`file-ext ext-${d.file_type}`}>{d.file_type}</span>
            <span className="vtab-name">{d.file}</span>
          </button>
        ))}
        {p.pendingFiles.map((n) => (
          <span key={n} className="vtab loading">
            <span className="mini-spin" /> {n}
          </span>
        ))}
        <button className="vtab add" onClick={() => addInput.current?.click()} title="Add more files">
          + Add files
        </button>
        <input
          ref={addInput}
          type="file"
          multiple
          hidden
          accept=".xlsx,.xlsm,.xls,.pptx,.docx,.pdf,.txt,.csv,.md"
          onChange={(e) => {
            if (e.target.files?.length) p.onAddFiles(Array.from(e.target.files));
            e.target.value = "";
          }}
        />
      </div>
      <div className="viewer-body" ref={scroller}>
        {!doc ? (
          <div className="viewer-empty">
            <div className="spinner" />
            <div className="muted">Opening your files…</div>
          </div>
        ) : (
          <>
            {doc.warnings.length > 0 && <div className="banner warn small">{doc.warnings.join(" ")}</div>}
            {doc.file_type === "pdf" ? (
              <PdfView sid={p.sid} doc={doc} {...common} />
            ) : doc.file_type === "xlsx" || doc.file_type === "xlsm" || doc.file_type === "xls" ? (
              <SheetView doc={doc} focus={p.focus} {...common} />
            ) : doc.file_type === "pptx" ? (
              <SlidesView doc={doc} {...common} />
            ) : doc.file_type === "docx" ? (
              <DocxView doc={doc} {...common} />
            ) : (
              <TextView doc={doc} {...common} />
            )}
          </>
        )}
      </div>
    </div>
  );
}

interface ViewProps {
  doc: ParsedDoc;
  cls: (c: Chunk) => string;
  quoteFor: (c: Chunk) => string | null;
  onClick: (id: string) => void;
}

// ---------------------------------------------------------------- PDF
function PdfView({ sid, doc, cls, onClick }: ViewProps & { sid?: string }) {
  const pages = Array.from({ length: doc.page_count }, (_, i) => i + 1);
  return (
    <div className="pdf">
      {pages.map((n) => {
        const onPage = doc.chunks.filter((c) => c.ref.page === n && c.ref.bbox);
        const first = onPage[0];
        const ratio = first?.ref.pw && first?.ref.ph ? first.ref.ph / first.ref.pw : 1.414;
        return (
          <div key={n} className="pdf-page" style={{ aspectRatio: `1 / ${ratio}` }}>
            {sid && <img src={`/api/submissions/${sid}/docs/${doc.index}/pages/${n}.png`} alt={`Page ${n}`} loading="lazy" />}
            {onPage.map((c) => {
              const [x0, y0, x1, y1] = c.ref.bbox!;
              const pw = c.ref.pw!, ph = c.ref.ph!;
              const k = cls(c);
              return (
                <div
                  key={c.id}
                  data-chunk={c.id}
                  className={`pdf-box ${k}`}
                  style={{
                    left: `${(100 * x0) / pw}%`,
                    top: `${(100 * y0) / ph}%`,
                    width: `${(100 * (x1 - x0)) / pw}%`,
                    height: `${(100 * (y1 - y0)) / ph}%`,
                  }}
                  title={k ? c.text.slice(0, 200) : undefined}
                  onClick={() => k && onClick(c.id)}
                />
              );
            })}
            <div className="page-num">{n}</div>
          </div>
        );
      })}
    </div>
  );
}

// ---------------------------------------------------------------- Excel
const colNum = (c: string) => c.split("").reduce((n, ch) => n * 26 + ch.charCodeAt(0) - 64, 0);

function SheetView({ doc, focus, cls, quoteFor, onClick }: ViewProps & { focus: Focus | null }) {
  const sheets = useMemo(() => [...new Set(doc.chunks.map((c) => c.ref.sheet ?? "Sheet"))], [doc]);
  const focusSheet = doc.chunks.find((c) => focus?.chunkIds.includes(c.id))?.ref.sheet;
  const [sheet, setSheet] = useState(sheets[0]);
  useEffect(() => {
    if (focusSheet) setSheet(focusSheet);
  }, [focusSheet, focus?.nonce]);
  useEffect(() => {
    if (!sheets.includes(sheet)) setSheet(sheets[0]);
  }, [sheets, sheet]);

  const rows = doc.chunks.filter((c) => (c.ref.sheet ?? "Sheet") === sheet);
  const cols = [...new Set(rows.flatMap((r) => Object.keys((r.ref.cells as Record<string, string>) ?? {})))].sort(
    (a, b) => colNum(a) - colNum(b),
  );
  const isHit = (c: Chunk, v: string) => {
    const q = quoteFor(c);
    if (!q || !v) return false;
    const nq = norm(q).replace(/,/g, "");
    const nv = norm(v).replace(/,/g, "");
    return nv.length > 0 && nq.includes(nv);
  };
  return (
    <div className="sheet">
      <div className="sheet-wrap">
        <table>
          <thead>
            <tr>
              <th className="rownum" />
              {cols.map((c) => (
                <th key={c}>{c}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => {
              const cells = (r.ref.cells as Record<string, string>) ?? {};
              const k = cls(r);
              const hits = cols.filter((c) => isHit(r, cells[c] ?? ""));
              // prefer numeric cells when the quote spans label + number
              const numHits = hits.filter((c) => /\d/.test(cells[c]));
              const strong = new Set(numHits.length ? numHits : hits);
              return (
                <tr key={r.id} data-chunk={r.id} className={k} onClick={() => k && onClick(r.id)}>
                  <td className="rownum">{r.ref.row}</td>
                  {cols.map((c) => (
                    <td key={c} className={strong.has(c) ? "cell-hit" : ""}>
                      {cells[c] ?? ""}
                    </td>
                  ))}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <div className="sheet-tabs">
        {sheets.map((s) => (
          <button key={s} className={s === sheet ? "on" : ""} onClick={() => setSheet(s)}>
            {s}
          </button>
        ))}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- PowerPoint
function SlidesView({ doc, cls, quoteFor, onClick }: ViewProps) {
  const n = Math.max(doc.page_count, ...doc.chunks.map((c) => c.ref.slide ?? 0));
  return (
    <div className="slides">
      {Array.from({ length: n }, (_, i) => i + 1).map((s) => {
        const cs = doc.chunks.filter((c) => c.ref.slide === s);
        const title = cs.find((c) => c.ref.role === "title");
        const tables = groupTables(cs.filter((c) => c.ref.role === "table"));
        return (
          <div key={s} className="slide-wrap">
            <div className="slide">
              {title && (
                <h2 data-chunk={title.id} className={cls(title)} onClick={() => cls(title) && onClick(title.id)}>
                  <Mark text={title.text} quote={quoteFor(title)} />
                </h2>
              )}
              {cs
                .filter((c) => c.ref.role === "body")
                .map((c) => (
                  <p
                    key={c.id}
                    data-chunk={c.id}
                    className={`bullet ${cls(c)}`}
                    style={{ marginLeft: (c.ref.level ?? 0) * 18 }}
                    onClick={() => cls(c) && onClick(c.id)}
                  >
                    <Mark text={c.text} quote={quoteFor(c)} />
                  </p>
                ))}
              {tables.map((rows, ti) => (
                <TableBlock key={ti} rows={rows} cls={cls} quoteFor={quoteFor} onClick={onClick} />
              ))}
              {cs
                .filter((c) => c.ref.role === "chart")
                .map((c) => (
                  <div key={c.id} data-chunk={c.id} className={`chart-block ${cls(c)}`} onClick={() => cls(c) && onClick(c.id)}>
                    <BarChart chart={c.ref.chart!} quote={quoteFor(c)} />
                  </div>
                ))}
            </div>
            {cs
              .filter((c) => c.ref.role === "notes")
              .map((c) => (
                <div key={c.id} data-chunk={c.id} className={`notes ${cls(c)}`}>
                  Notes: <Mark text={c.text} quote={quoteFor(c)} />
                </div>
              ))}
            <div className="slide-num">Slide {s}</div>
          </div>
        );
      })}
    </div>
  );
}

function groupTables(cs: Chunk[]): Chunk[][] {
  const m = new Map<number, Chunk[]>();
  cs.forEach((c) => {
    const k = c.ref.table ?? 0;
    m.set(k, [...(m.get(k) ?? []), c]);
  });
  return [...m.values()];
}

function TableBlock({ rows, cls, quoteFor, onClick }: { rows: Chunk[] } & Omit<ViewProps, "doc">) {
  return (
    <table className="doc-table">
      <tbody>
        {rows.map((r, i) => {
          const cells = (r.ref.cells as string[]) ?? r.text.split(" | ");
          const Cell = i === 0 ? "th" : "td";
          const q = quoteFor(r);
          return (
            <tr key={r.id} data-chunk={r.id} className={cls(r)} onClick={() => cls(r) && onClick(r.id)}>
              {cells.map((c, j) => (
                <Cell key={j} className={q && c && norm(q).includes(norm(c)) && /\d/.test(c) ? "cell-hit" : ""}>
                  {c}
                </Cell>
              ))}
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

const PALETTE = ["#2f5bea", "#13a37a", "#e8913a", "#a855f7", "#e2445c"];

function BarChart({ chart, quote }: { chart: NonNullable<Chunk["ref"]["chart"]>; quote: string | null }) {
  const vals = chart.series.flatMap((s) => s.values.map((v) => v ?? 0));
  const max = Math.max(1, ...vals);
  const W = 520, H = 200, pad = 28;
  const groupW = (W - pad) / Math.max(1, chart.categories.length);
  const barW = Math.min(36, (groupW - 16) / Math.max(1, chart.series.length));
  const qn = quote ? norm(quote).replace(/,/g, "") : "";
  return (
    <div>
      {chart.title && <div className="chart-title">{chart.title}</div>}
      <svg viewBox={`0 0 ${W} ${H + 36}`} className="bars" role="img" aria-label={chart.title || "chart"}>
        <line x1={pad} y1={H} x2={W} y2={H} stroke="currentColor" opacity={0.25} />
        {chart.categories.map((cat, ci) => (
          <g key={cat}>
            {chart.series.map((s, si) => {
              const v = s.values[ci] ?? 0;
              const h = (v / max) * (H - 24);
              const x = pad + ci * groupW + 8 + si * barW;
              const hit = qn && qn.includes(`${cat}=${String(v)}`.toLowerCase());
              return (
                <g key={s.name}>
                  <rect x={x} y={H - h} width={barW - 4} height={h} rx={3} fill={PALETTE[si % PALETTE.length]}
                    opacity={qn && !hit ? 0.45 : 1} stroke={hit ? "#f5b400" : "none"} strokeWidth={hit ? 3 : 0} />
                  <text x={x + (barW - 4) / 2} y={H - h - 4} textAnchor="middle" fontSize="10" fill="currentColor">
                    {v.toLocaleString()}
                  </text>
                </g>
              );
            })}
            <text x={pad + ci * groupW + groupW / 2} y={H + 16} textAnchor="middle" fontSize="11" fill="currentColor">
              {cat}
            </text>
          </g>
        ))}
      </svg>
      <div className="legend">
        {chart.series.map((s, i) => (
          <span key={s.name}>
            <i style={{ background: PALETTE[i % PALETTE.length] }} /> {s.name}
          </span>
        ))}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- Word
function DocxView({ doc, cls, quoteFor, onClick }: ViewProps) {
  const blocks: (Chunk | Chunk[])[] = [];
  doc.chunks.forEach((c) => {
    if (c.ref.table !== undefined) {
      const last = blocks[blocks.length - 1];
      if (Array.isArray(last) && last[0].ref.table === c.ref.table) last.push(c);
      else blocks.push([c]);
    } else blocks.push(c);
  });
  return (
    <div className="paper">
      {blocks.map((b, i) =>
        Array.isArray(b) ? (
          <TableBlock key={i} rows={b} cls={cls} quoteFor={quoteFor} onClick={onClick} />
        ) : (
          (() => {
            const Tag = b.ref.role === "title" ? "h1" : b.ref.role === "heading" ? "h3" : "p";
            return (
              <Tag key={b.id} data-chunk={b.id} className={cls(b)} onClick={() => cls(b) && onClick(b.id)}>
                <Mark text={b.text} quote={quoteFor(b)} />
              </Tag>
            );
          })()
        ),
      )}
    </div>
  );
}

function TextView({ doc, cls, quoteFor, onClick }: ViewProps) {
  return (
    <div className="paper mono">
      {doc.chunks.map((c) => (
        <div key={c.id} data-chunk={c.id} className={cls(c)} onClick={() => cls(c) && onClick(c.id)}>
          <span className="lineno">{c.ref.line}</span>
          <Mark text={c.text} quote={quoteFor(c)} />
        </div>
      ))}
    </div>
  );
}
