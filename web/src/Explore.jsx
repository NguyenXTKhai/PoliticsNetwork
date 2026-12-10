// Network explorer: the strongest nodes with filters
import { useMemo, useState } from "react";
import Graph from "./Graph.jsx";
import { byCount } from "./Stage.jsx";
import { LABEL, Legend, REL, num } from "./common.jsx";
import { Badge, Select, Switch } from "./ui.jsx";

const ALL = ["all", "Tất cả"];

export default function Explore({ net, open }) {
  const [rel, setRel] = useState("all"), [label, setLabel] = useState("all"), [com, setCom] = useState("all"), [size, setSize] = useState("60"), [min, setMin] = useState("2"), [core, setCore] = useState(false);
  const types = useMemo(() => [...new Set(net.edges.flatMap((e) => Object.keys(e.types)))].sort((a, b) => REL[a].localeCompare(REL[b], "vi")), [net]);
  const coms = useMemo(() => {
    const m = new Map();
    for (const n of net.nodes) if (n.community) m.set(n.community, [...(m.get(n.community) ?? []), n.name]);
    return [...m].sort((a, b) => a[0] - b[0]).map(([c, names]) => [String(c), `${c}: ${names.slice(0, 2).join(", ")}`]);
  }, [net]);
  const names = useMemo(() => new Map(net.nodes.map((n) => [n.id, n.name])), [net]);
  const g = useMemo(() => {
    const nodes = net.nodes.filter((n) => (label === "all" || n.label === label) && (!core || n.core) && (com === "all" || n.community === +com)).slice(0, +size), ids = new Set(nodes.map((n) => n.id));
    const edges = net.edges.map((e) => ({ ...e, n: rel !== "all" ? e.types[rel] ?? 0 : e.n })).filter((e) => e.n >= +min && ids.has(e.source) && ids.has(e.target));
    const used = new Set(edges.flatMap((e) => [e.source, e.target])), max = net.nodes[0].pagerank;
    return { nodes: nodes.filter((n) => used.has(n.id)).map((n) => ({ ...n, r: 5 + 17 * Math.sqrt(n.pagerank / max) })), edges: edges.map((e) => ({ ...e, width: 0.6 + Math.min(Math.log2(e.n), 4) * 0.6 })) };
  }, [net, rel, label, com, size, min, core]);
  return (
    <main className="stage explore dark stage-bg flex min-h-0 flex-1 flex-col text-foreground max-lg:min-h-[640px]">
      <div className="grid grid-cols-2 items-end gap-3 border-b bg-background/60 px-4 py-3.5 backdrop-blur sm:flex sm:flex-wrap lg:px-6">
        <Select dark label="Quan hệ" value={rel} onChange={setRel} options={[ALL, ...types.map((t) => [t, REL[t]])]} className="sm:w-52" />
        <Select dark label="Loại nút" value={label} onChange={setLabel} options={[ALL, ...["Country", "Person", "Organization"].map((l) => [l, LABEL[l]])]} className="sm:w-36" />
        <Select dark label="Cộng đồng" value={com} onChange={setCom} options={[ALL, ...coms]} className="sm:w-64" />
        <Select dark label="Số nút" value={size} onChange={setSize} options={["60", "120", "200"].map((x) => [x, x])} className="sm:w-24" />
        <Select dark label="Câu tin tối thiểu" value={min} onChange={setMin} options={["1", "2", "4", "8"].map((x) => [x, x])} className="sm:w-32" />
        <Switch label="Chỉ hạt nhân" checked={core} onChange={setCore} />
      </div>
      {g.nodes.length
        ? <Graph {...g} labels={60} onNode={open} edgeTip={(e) => `${names.get(e.source)} – ${names.get(e.target)}: ${byCount(e.types)}`}
            head={<><h2 className="text-[15px] font-semibold">Khám phá mạng</h2><Badge variant="outline" className="font-normal">{num(g.nodes.length)} nút · {num(g.edges.length)} liên kết</Badge><Legend labels={["Country", "Person", "Organization"]} /></>} />
        : <p className="grid flex-1 place-items-center p-6 text-center text-muted-foreground">Không có quan hệ nào khớp bộ lọc. Thử giảm số câu tin tối thiểu.</p>}
      <p className="px-4 pb-4 text-xs text-muted-foreground lg:px-6">Nút to có PageRank cao, nét dày có nhiều câu tin. Rê chuột lên cạnh để xem loại quan hệ, bấm vào nút để xem chân dung.</p>
    </main>
  );
}
