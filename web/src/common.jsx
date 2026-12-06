import { cn } from "./ui.jsx";

// names, number formats, API calls and the small pieces used on every tab
export const LABEL = { Country: "Quốc gia", Person: "Người", Organization: "Tổ chức", Agreement: "Thỏa thuận", Event: "Sự kiện", Any: "Nút bất kỳ" };
export const REL = {
  MET_WITH: "gặp, hội đàm", PHONE_CALL: "điện đàm", VISITED: "thăm", SIGNED_AGREEMENT: "ký kết", UPGRADED_PARTNERSHIP: "nâng cấp quan hệ",
  MILITARY_AID: "viện trợ quân sự", ECONOMIC_AID: "viện trợ kinh tế", SANCTIONED: "trừng phạt", EXPELLED_DIPLOMAT: "trục xuất nhà ngoại giao",
  CONDEMNED: "lên án", SUPPORTED: "ủng hộ", LEADER_OF: "chức vụ", AMBASSADOR_OF: "đại sứ", MEMBER_OF: "thành viên",
  PARTY_TO: "bên ký thỏa thuận", ATTENDED: "tham dự sự kiện",
};
export const SYMMETRIC = new Set(["MET_WITH", "PHONE_CALL", "SIGNED_AGREEMENT", "UPGRADED_PARTNERSHIP"]);
export const ROLE = { head_of_state: "nguyên thủ", head_of_government: "đứng đầu chính phủ", foreign_minister: "ngoại trưởng", defence_minister: "bộ trưởng quốc phòng", vice_president: "phó nguyên thủ", org_head: "đứng đầu tổ chức" };
export const METRIC = { pagerank: "PageRank", degree: "số kết nối", betweenness: "vai trò cầu nối" };

export const num = (x, d = 0) => Number(x).toLocaleString("vi-VN", { minimumFractionDigits: d, maximumFractionDigits: d });
export const shorten = (s, n) => (s.length > n ? s.slice(0, n - 1) + "…" : s);

export async function api(url) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(r.status);
  return r.json();
}

export async function* askStream(question) {
  const res = await fetch("/api/ask", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ question }) });
  if (!res.ok) throw new Error(res.status);
  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
  for (let buf = ""; ;) {
    const { done, value } = await reader.read();
    if (done) return;
    const parts = (buf + value).split("\n");
    buf = parts.pop();
    for (const p of parts) if (p) yield JSON.parse(p);
  }
}

// colour of a node type; organizations are squares, so the type does not depend on colour alone
export const Dot = ({ label, className }) => (
  <i className={cn("inline-block size-2.5 shrink-0", label === "Organization" ? "rounded-[2px]" : "rounded-full", label, className)} style={{ background: "var(--c)" }} aria-hidden="true" />
);
export const Legend = ({ labels, className }) => (
  <div className={cn("flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground", className)}>
    {labels.map((l) => <span key={l} className="inline-flex items-center gap-1.5"><Dot label={l} />{LABEL[l]}</span>)}
  </div>
);
export const NodeLink = ({ node, open, max = 99, className }) => (
  <button type="button" className={cn("text-left decoration-primary/40 underline-offset-[3px] hover:text-primary-ink hover:underline", className)} onClick={() => open(node.id)}>{shorten(node.name, max)}</button>
);

export function Source({ x }) {
  const cls = "text-xs whitespace-nowrap text-primary-ink underline decoration-primary/30 underline-offset-[3px] hover:decoration-primary";
  let u;
  try { u = new URL(x.url); } catch { return <span className="text-xs text-muted-foreground">{x.date}</span>; }
  if (!/^https?:$/.test(u.protocol)) return <span className="text-xs text-muted-foreground">{x.date}</span>;
  return <a className={cls} href={u.href} target="_blank" rel="noopener">{u.hostname.replace("www.", "")} · {x.date}</a>;
}

// rows: {key, name (node), value, text?, label?}; a bar takes the colour of its node type
export function Bars({ rows, className }) {
  const max = Math.max(...rows.map((r) => r.value));
  return (
    <div className={cn("grid grid-cols-[fit-content(55%)_minmax(40px,1fr)_max-content] items-center gap-x-3 gap-y-2 text-sm", className)}>
      {rows.map((r, i) => (
        <div key={r.key} className="contents">
          <span className="min-w-0 truncate">{r.name}</span>
          <span className="block h-2.5 rounded-full bg-muted">
            <i className={cn("block h-full min-w-1 origin-left animate-grow rounded-full", r.label ?? "plain")}
              style={{ width: `${(r.value / max) * 100}%`, background: r.label ? "var(--c)" : "#6f9bd8", animationDelay: `${i * 30}ms` }} />
          </span>
          <span className="text-right text-muted-foreground tabular-nums">{r.text ?? num(r.value)}</span>
        </div>
      ))}
    </div>
  );
}
