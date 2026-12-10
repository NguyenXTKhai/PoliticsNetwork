// Right side of the chat: the whole network at rest, the reasoning graph once there is an answer
import { useMemo, useState } from "react";
import { ChevronDown, Code2, Quote, X } from "lucide-react";
import Graph from "./Graph.jsx";
import { Chip } from "./Chat.jsx";
import { depths } from "./layout.js";
import { Legend, METRIC, LABEL, REL, ROLE, SYMMETRIC, Source, num } from "./common.jsx";
import { Badge, Button, cn } from "./ui.jsx";

// the strongest nodes of the network, plus the marked ones (a ranking has no paths, so its nodes are shown in place)
export function overview(net, mark = new Set(), size = 60, min = 3) {
  const max = net.nodes[0].pagerank, nodes = net.nodes.filter((n, i) => i < size || mark.has(n.id)), ids = new Set(nodes.map((n) => n.id));
  const edges = net.edges.filter((e) => e.n >= min && ids.has(e.source) && ids.has(e.target));
  const used = new Set([...edges.flatMap((e) => [e.source, e.target]), ...mark]);
  return {
    nodes: nodes.filter((n) => used.has(n.id)).map((n) => ({ ...n, asked: mark.has(n.id), r: 5 + 17 * Math.sqrt(n.pagerank / max) })),
    edges: edges.map((e) => ({ ...e, width: 0.6 + Math.min(Math.log2(e.n), 4) * 0.5 })),
  };
}
export const byCount = (types) => Object.entries(types).sort((a, b) => b[1] - a[1]).map(([t, n]) => `${REL[t]} (${n})`).join(", ");
const order = (labels) => [...new Set(labels)].sort((a, b) => Object.keys(LABEL).indexOf(a) - Object.keys(LABEL).indexOf(b));

function Plan({ r }) {
  const p = r.plan, ent = Object.fromEntries(r.entities.map((e) => [e.key, e])), [a, b] = r.dates;
  const what = { path: "Tìm đường ngắn nhất giữa", between: "Tìm mọi quan hệ giữa", profile: "Lấy hồ sơ của", community: "Tìm cộng đồng của" }[p.intent];
  let body = null;
  const line = "flex flex-wrap items-center gap-2 text-sm text-muted-foreground";
  if (p.intent === "find") {
    body = p.chains.map((c, i) => (
      <div key={i} className={line}>
        {c.neg && <Badge className="border-transparent bg-red-500/15 text-red-300">Loại trừ</Badge>}
        <Chip label={ent[c.start].label} text={ent[c.start].name} />
        {c.hops.map((x, k) => {
          const rel = ROLE[x.role] ?? x.rels.map((y) => REL[y]).join(" hoặc "), dir = x.dir ?? "any";
          return [<span key={k} className={`rel ${dir}`}>{rel}</span>, <Chip key={`${k}n`} label={x.to ?? "Any"} />];
        })}
      </div>
    ));
  } else if (what) body = <div className={line}><span>{what}</span>{p.entities.map((e) => <Chip key={e} label={ent[e].label} text={ent[e].name} />)}</div>;
  else if (p.intent === "rank") {
    const by = p.metric === "relation" ? `số câu tin ${p.rank_dir === "in" ? "là đối tượng của " : ""}${p.rank_rels.map((x) => REL[x]).join(", ")}` : METRIC[p.metric];
    body = <div className={line}><span>Xếp hạng {LABEL[p.label ?? "Any"].toLowerCase()} theo {by}</span></div>;
  } else return null;
  return (
    <div className="grid min-w-0 flex-1 gap-2">
      {body}
      {(a || b) && <p className="text-xs text-muted-foreground">Chỉ tính tin đăng {a && `từ ${a} `}{b && `đến ${b}`}</p>}
      {r.planner === "rules" && <p className="text-xs text-muted-foreground">Câu này được hiểu bằng từ khóa, không qua mô hình, nên có thể sót điều kiện.</p>}
    </div>
  );
}

export default function Stage({ run, net, selected, select, open }) {
  const [cypher, setCypher] = useState(false), r = run?.r?.graph.nodes.length || run?.r?.table.length ? run.r : null;
  const key = r && run.stage !== "plan" ? `${run.id}` : "net";
  const g = useMemo(() => {
    if (r?.graph.edges.length) {
      const d = depths(r), text = new Map(r.facts.map((f) => [f.no, f.text])), linked = new Set(r.graph.edges.flatMap((e) => [e.source, e.target]));
      return {
        nodes: r.graph.nodes.filter((n) => linked.has(n.id)).map((n) => ({ ...n, r: n.asked ? 17 : 13, depth: d.get(n.id) ?? 0 })),
        edges: r.graph.edges.map((e) => ({ ...e, text: text.get(e.no), directed: !SYMMETRIC.has(e.type), width: 1.4 + Math.min(Math.log2(e.n + 1), 4) * 0.6 })),
        layered: ["find", "path"].includes(r.plan.intent) && r.graph.nodes.every((n) => !linked.has(n.id) || d.has(n.id)), animate: true,
      };
    }
    return net && { ...overview(net, new Set(r?.table.map((x) => x.id).filter(Boolean))), labels: 60, calm: true };
  }, [key, net]); // the summary arrives later and must not redraw the graph
  const fact = r?.facts.find((f) => f.no === selected), answer = !!r?.graph.edges.length;
  const title = answer ? "Đồ thị suy luận" : r?.table.length ? "Vị trí trong mạng" : "60 nút có PageRank cao nhất";
  return (
    <section className="stage dark stage-bg relative flex min-h-0 min-w-0 flex-col text-foreground max-lg:min-h-[560px]" aria-label="Đồ thị">
      {g && (
        <Graph key={key} {...g} selected={selected} onNode={open} onEdge={(e) => e.no && select(e.no)}
          head={<><h2 className="text-[15px] font-semibold">{title}</h2>{answer && <Badge variant="outline" className="font-normal">{g.nodes.length} nút · {g.edges.length} quan hệ</Badge>}<Legend labels={order(g.nodes.map((n) => n.label))} /></>}
          edgeTip={(e) => e.text ?? `${net.nodes.find((n) => n.id === e.source).name} – ${net.nodes.find((n) => n.id === e.target).name}: ${byCount(e.types)}`} />
      )}
      {!g && <p className="grid flex-1 place-items-center text-sm text-muted-foreground">{net === null ? "Không tải được mạng" : "Đang tải mạng"}</p>}
      {fact && (
        <div className="mx-3 mb-3 max-h-[36%] shrink-0 animate-rise overflow-y-auto rounded-2xl border border-white/10 bg-white text-slate-900 shadow-2xl scrollbar-thin lg:mx-5 lg:mb-5 [color-scheme:light]">
          <div className="sticky top-0 flex items-start gap-3 border-b border-slate-100 bg-white px-5 pt-4 pb-3">
            <span className="mt-0.5 grid h-6 min-w-6 place-items-center rounded-md bg-amber-300 px-1.5 text-xs font-bold text-amber-950 tabular-nums">{fact.no}</span>
            <h3 className="flex-1 text-[15px] leading-snug font-semibold">{fact.text}</h3>
            <Button variant="ghost" size="icon-sm" className="-mt-1 -mr-2 text-slate-500 hover:bg-slate-100 hover:text-slate-900" aria-label="Đóng dữ kiện" onClick={() => select(null)}><X className="size-4" /></Button>
          </div>
          <div className="space-y-3 px-5 py-3.5">
            {fact.evidence.length ? fact.evidence.map((x, i) => (
              <blockquote key={i} className="flex gap-3 text-sm leading-relaxed text-slate-600">
                <Quote className="mt-1 size-3.5 shrink-0 text-slate-300" />
                <p>{x.sentence} <span className="[--primary-ink:#1d4ed8] [--primary:#2563eb]"><Source x={x} /></span></p>
              </blockquote>
            )) : <p className="text-sm text-slate-600">Nguồn: {fact.origin}</p>}
          </div>
        </div>
      )}
      {r && r.plan.intent !== "none" && !fact && (
        <div className="flex shrink-0 flex-wrap items-center gap-x-6 gap-y-3 border-t bg-background/70 px-4 py-3.5 backdrop-blur lg:min-h-[76px] lg:px-6">
          <Plan r={r} />
          {r.steps.length > 0 && (
            <Button variant="ghost" size="sm" aria-expanded={cypher} onClick={() => setCypher(!cypher)}>
              <Code2 className="size-4" />{r.steps.length} truy vấn Cypher<ChevronDown className={cn("size-4 transition-transform", cypher && "rotate-180")} />
            </Button>
          )}
          {cypher && (
            <div className="max-h-[28vh] basis-full overflow-auto text-xs text-muted-foreground scrollbar-thin">
              {r.steps.map((s, i) => (
                <div key={i} className="mb-3">
                  <p className="mb-1.5 flex items-center gap-2"><span>{s.title}</span><Badge variant="outline">{num(s.rows)} dòng</Badge></p>
                  <pre className="overflow-x-auto rounded-xl border bg-[#070e1a] px-4 py-3 font-mono text-xs leading-relaxed text-[#cfdcf0] scrollbar-thin">{s.query}</pre>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
      {!r && net && <p className="px-4 pb-4 text-xs text-muted-foreground lg:px-6">Bấm vào nút để xem chân dung, hoặc đặt câu hỏi để xem đường suy luận. Kéo để di chuyển, cuộn để thu phóng.</p>}
    </section>
  );
}
