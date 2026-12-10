// Left panel: questions, answers with citations, the result list
import { Fragment, useEffect, useRef, useState } from "react";
import { ArrowRight, ArrowUp, Check, Clock, History, GitBranch, Handshake, Sparkles, Trophy } from "lucide-react";
import { Bars, Dot, LABEL, num } from "./common.jsx";
import { Badge, Button, cn } from "./ui.jsx";

// every sample was run through the chatbot and gives a grounded answer with a reasoning graph
const SAMPLES = [
  ["Suy luận nhiều bước", GitBranch, ["Nước nào vừa trừng phạt Nga vừa viện trợ quân sự cho Ukraine?", "Những nước thành viên NATO nào đã lên án Israel?", "Nước thành viên G7 nào đã nâng cấp quan hệ với Việt Nam?", "Lãnh đạo các nước ASEAN đã đến thăm những nước nào?"]],
  ["Quan hệ ngoại giao", Handshake, ["Quan hệ giữa Việt Nam và Hàn Quốc ra sao?", "Nga và Trung Quốc có quan hệ như thế nào?", "Tổng thống Mỹ đã điện đàm với những ai trong năm 2025?"]],
  ["Xếp hạng trong mạng", Trophy, ["Ai là cầu nối quan trọng nhất?", "Nước nào bị trừng phạt nhiều nhất?"]],
];
const STAGES = [["plan", "Đọc câu hỏi"], ["graph", "Duyệt đồ thị"], ["write", "Viết tóm tắt"]];

const Cite = ({ n, cite, on }) => (
  <button type="button" aria-label={`Xem dữ kiện ${n}`} onClick={() => cite(n)}
    className={cn("ml-1 inline-flex h-5 min-w-5 items-center justify-center rounded-md px-1 align-[1px] text-[11px] font-semibold tabular-nums transition-colors",
      on ? "bg-primary text-primary-foreground shadow-sm" : "bg-primary-soft text-primary-ink hover:bg-primary hover:text-primary-foreground")}>{n}</button>
);
const Cites = ({ list, cite, selected }) => <span className="whitespace-nowrap">{list.map((n) => <Cite key={n} n={n} cite={cite} on={n === selected} />)}</span>;

// **bold** and [1][2]; a full stop stays with the citation before it
function Rich({ text, cite, selected }) {
  return text.split(/(\*\*.+?\*\*|\s*(?:\[[\d,\s]+\])+[.,;:]?)/g).map((s, i) => {
    if (s.startsWith("**")) return <b key={i} className="font-semibold">{s.slice(2, -2)}</b>;
    if (!/^\s*\[\d/.test(s)) return <Fragment key={i}>{s.replace(/\b0\.(\d{3,4})\b/g, "0,$1")}</Fragment>;
    return <span key={i} className="whitespace-nowrap"><Cites list={s.match(/\d+/g).map(Number)} cite={cite} selected={selected} />{/[.,;:]$/.test(s) && s.at(-1)}</span>;
  });
}

// the list comes from the graph as text lines; every result becomes a row with its reasoning steps
function parse(details) {
  const out = { items: [], notes: [], ranks: [] };
  for (const line of details.split("\n")) {
    const cites = (s) => [...s.matchAll(/\[(\d+)\]/g)].map((m) => +m[1]), bare = (s) => s.replace(/\s*\[\d+\]/g, "").trim();
    const rank = line.match(/^\d+\. \*\*(.+?)\*\*: ([\d.]+)(.*)/), item = line.match(/^- (?:\*\*(.+?)\*\*: )?(.*)/);
    if (rank) out.ranks.push({ name: rank[1], value: +rank[2], raw: rank[2], cites: cites(rank[3]) });
    else if (item) {
      out.items.push({ name: item[1], steps: item[2].split(/(?<=\])\s*;\s*/).map((s) => {
        const t = bare(s), m = t.match(/^(.*?)\s*\((\d+ câu tin)[^()]*\)$/);
        return { text: m ? m[1] : t.replace(/\s*\((?:[^()]*;.*|\d+ bước)\)$/, ""), note: m?.[2] ?? t.match(/\((\d+ bước)\)$/)?.[1], full: t, cites: cites(s) };
      }) });
    } else if (line.trim()) out.notes.push(line);
  }
  return out;
}

function Details({ text, cite, selected, table, open }) {
  const [all, setAll] = useState(false), { items, notes, ranks } = parse(text), few = all ? items : items.slice(0, 5);
  const lead = notes.filter((n) => !/^(Ngoài ra|Lưu ý|\()/.test(n)), tail = notes.filter((n) => !lead.includes(n));
  return (
    <div className="mt-5 text-sm">
      {lead.map((n, i) => <p key={i} className="mb-2.5 text-muted-foreground"><Rich text={n} cite={cite} selected={selected} /></p>)}
      {ranks.length > 0 && (
        <div className="rounded-xl border bg-card p-4">
          <Bars rows={ranks.map((r, i) => ({ key: i, value: r.value, text: r.raw.includes(".") ? num(r.value, 4) : num(r.value), label: table[i]?.label,
            name: <><button type="button" className="hover:text-primary-ink hover:underline" onClick={() => open(table[i].id)}>{r.name}</button>{r.cites.length > 0 && <Cites list={r.cites} cite={cite} selected={selected} />}</> }))} />
        </div>
      )}
      {items.length > 0 && (
        <ol className="space-y-2">
          {few.map((it, i) => (
            <li key={i} className="rounded-xl border bg-card px-4 py-3 transition-shadow hover:shadow-sm">
              {it.name && <div className="mb-1.5 flex items-center gap-2 font-semibold text-foreground"><span className="grid size-5 place-items-center rounded-full bg-muted text-[11px] text-muted-foreground tabular-nums">{i + 1}</span>{it.name}</div>}
              {it.steps.map((s, k) => (
                <div key={k} className="flex items-baseline gap-3 py-0.5 text-muted-foreground" title={s.full}>
                  <span className="flex-1">{s.text}</span>
                  {s.note && <span className="text-xs whitespace-nowrap">{s.note}</span>}
                  <span className={cn("text-right", s.cites.length < 2 && "min-w-6")}><Cites list={s.cites} cite={cite} selected={selected} /></span>
                </div>
              ))}
            </li>
          ))}
        </ol>
      )}
      {items.length > 5 && <Button variant="link" size="sm" className="mt-2" onClick={() => setAll(!all)}>{all ? "Thu gọn" : `Xem thêm ${items.length - 5} kết quả`}</Button>}
      {(all || items.length <= 5) && tail.map((n, i) => <p key={i} className="mt-2 text-xs text-muted-foreground">{n}</p>)}
    </div>
  );
}

function Stages({ at }) {
  return (
    <ol className="mt-1 flex flex-wrap items-center gap-1.5 text-xs">
      {STAGES.map(([s, text], i) => (
        <li key={s} className={cn("inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 font-medium",
          i < at ? "bg-primary-soft text-primary-ink" : i === at ? "animate-shimmer bg-[linear-gradient(90deg,var(--primary)_35%,#6aa5f8_50%,var(--primary)_65%)] bg-size-[300%_100%] bg-position-[100%_0] text-primary-foreground" : "bg-muted text-muted-foreground")}>
          {i < at ? <Check className="size-3.5" /> : <span className={cn("size-1.5 rounded-full", i === at ? "bg-white" : "bg-muted-foreground/50")} />}{text}
        </li>
      ))}
    </ol>
  );
}

function Answer({ run, active, cite, selected, open }) {
  const { r, stage } = run, at = STAGES.findIndex(([s]) => s === stage), done = stage === "done", ref = useRef(null);
  useEffect(() => { ref.current.scrollIntoView({ block: "start" }); }, []);
  // without a summary the answer is the list itself
  const listOnly = done && !r.details && /^(- |\d+\. )/m.test(r.answer), t = r?.seconds;
  const pick = (n) => cite(run.id, n), sel = active ? selected : null;
  return (
    <article ref={ref} className="scroll-mt-4 py-6 [overflow-wrap:anywhere] last:min-h-full max-lg:last:min-h-0">
      <div className="flex justify-end">
        <h2 className="max-w-[88%] rounded-2xl rounded-br-md bg-primary px-4 py-2.5 text-[15px] leading-snug font-medium text-primary-foreground shadow-sm">{run.question}</h2>
      </div>
      <div className={cn("mt-4 flex gap-3 rounded-2xl transition-colors", !active && done && "opacity-90")}>
        <span className={cn("mt-0.5 grid size-8 shrink-0 place-items-center rounded-full", active ? "bg-primary-soft text-primary-ink" : "bg-muted text-muted-foreground")}><Sparkles className="size-4" /></span>
        <div className="min-w-0 flex-1">
          {at >= 0 && <Stages at={at} />}
          {stage === "error" && <p className="mt-1 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">Không trả lời được câu này. Kiểm tra Neo4j, Ollama và máy chủ còn chạy, rồi hỏi lại.</p>}
          {done && !listOnly && <div className="animate-rise space-y-2 text-[15.5px] leading-[1.7]">{r.answer.split("\n").filter(Boolean).map((p, i) => <p key={i}><Rich text={p} cite={pick} selected={sel} /></p>)}</div>}
          {r && (r.details || listOnly) && <Details text={r.details || r.answer} cite={pick} selected={sel} table={r.table} open={open} />}
          {done && (
            <footer className="mt-4 flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
              <Badge variant="outline" title={`${r.recorded ? "Khi chạy thật: " : ""}hiểu câu hỏi ${num(t.plan, 1)}, duyệt đồ thị ${num(t.graph, 1)}, viết ${num(t.answer, 1)} giây`}><Clock className="size-3" />{num(t.plan + t.graph + t.answer, 1)} giây</Badge>
              {r.recorded && <Badge variant="outline" className="border-amber-300 bg-amber-50 text-amber-900" title="Câu trả lời này do chính hệ thống tạo ra trước buổi demo và được phát lại; câu hỏi khác vẫn chạy trực tiếp"><History className="size-3" />Đã chạy trước, ngày {r.recorded.split("-").reverse().join("/")}</Badge>}
              {r.writer === "llm" && <span>Tóm tắt do mô hình viết, danh sách lấy từ đồ thị</span>}
              {!active && r.facts.length > 0 && <Button variant="link" size="sm" className="ml-auto text-xs" onClick={() => cite(run.id, null)}>Xem đồ thị<ArrowRight className="size-3.5" /></Button>}
            </footer>
          )}
        </div>
      </div>
    </article>
  );
}

function Intro({ status, ask }) {
  return (
    <div className="animate-rise py-8 lg:py-10">
      <Badge className="rounded-full px-2.5 py-1"><Sparkles className="size-3.5" />GraphRAG · suy luận nhiều bước</Badge>
      <h2 className="mt-4 text-[28px] leading-[1.15] font-semibold tracking-tight text-balance lg:text-[32px]">Ai đã gặp, ủng hộ hay trừng phạt ai?</h2>
      <p className="mt-3 max-w-[56ch] text-muted-foreground">
        {status === null ? "Không kết nối được máy chủ. Hãy chạy lại src/webapp/server.py rồi tải lại trang."
          : status && `Câu trả lời đi theo quan hệ trong đồ thị tri thức, trích từ tin của The Guardian, VnExpress và Báo Quốc tế (${status.from.slice(0, 4)}–${status.to.slice(0, 4)}).`}
      </p>
      {status && !status.model && <p className="mt-3 rounded-xl border border-amber-200 bg-amber-50 px-4 py-2.5 text-sm text-amber-900">Mô hình ngôn ngữ chưa bật, nên câu hỏi nhiều bước có thể bị hiểu sai.</p>}
      <div className="mt-7 space-y-6">
        {SAMPLES.map(([h, Icon, qs]) => (
          <section key={h}>
            <h3 className="mb-2 flex items-center gap-2 text-xs font-semibold tracking-wide text-muted-foreground uppercase"><Icon className="size-3.5" />{h}</h3>
            <div className="grid gap-2">
              {qs.map((x) => (
                <button key={x} type="button" onClick={() => ask(x)}
                  className="group flex items-center gap-3 rounded-xl border bg-card px-4 py-2.5 text-left text-sm shadow-xs transition-all hover:-translate-y-px hover:border-primary/40 hover:shadow-md">
                  <span className="flex-1">{x}</span>
                  <ArrowRight className="size-4 shrink-0 text-muted-foreground opacity-0 transition-all group-hover:translate-x-0.5 group-hover:text-primary group-hover:opacity-100" />
                </button>
              ))}
            </div>
          </section>
        ))}
      </div>
    </div>
  );
}

export default function Chat({ runs, current, busy, ask, cite, selected, status, open }) {
  const [q, setQ] = useState(""), area = useRef(null);
  useEffect(() => { const a = area.current; a.style.height = "auto"; a.style.height = `${a.scrollHeight}px`; }, [q]);
  const send = () => { if (!busy && q.trim()) { ask(q); setQ(""); } };
  return (
    <section className="flex min-h-0 flex-col bg-background" aria-label="Hỏi đáp">
      <div className="flex-1 overflow-y-auto px-4 scrollbar-thin [scrollbar-gutter:stable] lg:px-7" aria-live="polite">
        {!runs.length && <Intro status={status} ask={ask} />}
        <div className="divide-y">{runs.map((r) => <Answer key={r.id} run={r} active={r.id === current} cite={cite} selected={selected} open={open} />)}</div>
      </div>
      <div className="sticky bottom-0 bg-gradient-to-t from-background via-background to-background/0 px-4 pt-2 pb-4 lg:px-7 lg:pb-5">
        <form onSubmit={(e) => { e.preventDefault(); send(); }}
          className="flex items-end gap-2 rounded-2xl border bg-card p-2 shadow-[0_8px_30px_-12px_rgb(15_23_42/.25)] transition-all focus-within:border-primary/50 focus-within:ring-4 focus-within:ring-primary/10">
          <textarea ref={area} rows={1} maxLength={400} value={q} placeholder="Hỏi về quan hệ ngoại giao…" aria-label="Câu hỏi" onChange={(e) => setQ(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send(); } }}
            className="max-h-32 min-w-0 flex-1 resize-none bg-transparent px-2.5 py-2 text-[15px] outline-none placeholder:text-muted-foreground" />
          <Button type="submit" size="icon" className="rounded-xl" disabled={busy || !q.trim()} aria-label="Gửi câu hỏi"><ArrowUp className="size-5" /></Button>
        </form>
        <p className="mt-2 text-center text-[11px] text-muted-foreground max-lg:hidden">Enter để gửi · Shift + Enter để xuống dòng · Bấm số trích dẫn để xem câu tin gốc</p>
      </div>
    </section>
  );
}

export const Chip = ({ label, text }) => (
  <span className="inline-flex items-center gap-2 rounded-lg border bg-card px-2.5 py-1 text-sm text-foreground"><Dot label={label} />{text ?? LABEL[label].toLowerCase()}</span>
);
