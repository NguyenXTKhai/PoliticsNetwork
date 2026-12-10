// The graph on the dark stage: pan, zoom, drag, hover, click. New graphs are drawn step by step, in the order of the reasoning.
import { memo, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { Maximize, Minus, Plus, RotateCcw } from "lucide-react";
import { columns, forces } from "./layout.js";
import { shorten } from "./common.jsx";
import { Button, Tooltip, cn } from "./ui.jsx";

const STEP = 0.65; // seconds per hop
const SHORT = { "các Tiểu vương quốc Ả Rập Thống nhất": "UAE", "Cộng hòa Dân chủ Nhân dân Triều Tiên": "Triều Tiên", "Vương quốc Đan Mạch": "Đan Mạch" };
const title = (n) => shorten(SHORT[n.name] ?? n.name, 38);
const half = (n) => title(n).length * (n.asked ? 4.1 : 3.6) + 4; // half of the width of a name
// middle of a name: under the node, or beside it in the last column of a reasoning graph
const spot = (n, [x, y, beside]) => (beside ? [x + n.r + 9 + half(n), y] : [x, y + n.r + (n.asked ? 17 : 12)]);

const Edge = memo(({ d, w, cls, directed, delay, e, hover, click }) => (
  <g className={`edge ${cls}`} style={{ "--d": `${delay}s` }}>
    <path className="line" d={d} strokeWidth={w} pathLength="1" markerEnd={directed ? `url(#${cls.includes("on") ? "arr-on" : "arr"})` : undefined} />
    <path className="hit" d={d} onPointerMove={(ev) => hover({ edge: e }, ev)} onPointerLeave={() => hover(null)} onClick={() => click?.(e)} />
  </g>
));

// nodes: {id, name, label, r, asked?, depth?}; edges: {source, target, width, no?, directed?}
export default function Graph({ head, nodes, edges, layered = false, labels = 40, selected, onNode, onEdge, edgeTip, animate = false, calm = false }) {
  const box = useRef(null), svg = useRef(null), drag = useRef(null);
  const [size, setSize] = useState(null), [pos, setPos] = useState(null), [view, setView] = useState(null), [hov, setHov] = useState(null), [run, setRun] = useState(0);
  const at = useMemo(() => new Map(nodes.map((n) => [n.id, n])), [nodes]);

  const links = useMemo(() => { // parallel edges are bent apart
    const pair = new Map(), out = edges.map((e) => {
      const key = [e.source, e.target].sort().join(), k = pair.get(key) ?? 0;
      pair.set(key, k + 1);
      return { ...e, key, k };
    });
    return out.map((e) => ({ ...e, bend: (e.k - (pair.get(e.key) - 1) / 2) * 34 * (e.source < e.target ? 1 : -1) }));
  }, [edges]);

  const fit = (p, [W, H]) => {
    const pts = nodes.map((n) => [n, p.get(n.id), spot(n, p.get(n.id))]), wide = (n) => (layered ? half(n) : 30);
    const x0 = Math.min(...pts.map(([n, q, s]) => Math.min(q[0] - n.r, s[0] - wide(n)))) - 20, x1 = Math.max(...pts.map(([n, q, s]) => Math.max(q[0] + n.r, s[0] + wide(n)))) + 20;
    const y0 = Math.min(...pts.map(([n, q]) => q[1] - n.r)) - 10, y1 = Math.max(...pts.map(([n, q, s]) => Math.max(q[1] + n.r, s[1] + 8))) + 8;
    const w = x1 - x0, h = y1 - y0, vw = Math.max(w, W), vh = Math.max(h, H); // one unit is one pixel unless the graph needs more room
    return [x0 - (vw - w) / 2, y0 - (vh - h) / 2, vw, vh];
  };

  useLayoutEffect(() => { // the frame changes with the window and when a fact is opened below the graph
    const read = () => { const s = [Math.max(box.current.clientWidth, 320), Math.max(box.current.clientHeight, 200)]; setSize((o) => (o && o[0] === s[0] && o[1] === s[1] ? o : s)); };
    read();
    const o = new ResizeObserver(() => box.current?.clientWidth && read()); // a hidden tab has no size
    o.observe(box.current);
    return () => o.disconnect();
  }, []);
  useLayoutEffect(() => {
    if (!size) return;
    const p = (layered ? columns : forces)(nodes, links, ...size, half);
    setPos(p); setView(fit(p, size)); setHov(null);
  }, [nodes, links, layered, size]);

  const zoom = (f, px = 0.5, py = 0.5) => setView(([x, y, w, h]) => [x + w * (1 - f) * px, y + h * (1 - f) * py, w * f, h * f]);
  useEffect(() => {
    const s = svg.current;
    if (!s) return;
    const wheel = (ev) => { ev.preventDefault(); const r = s.getBoundingClientRect(); zoom(ev.deltaY > 0 ? 1.12 : 0.89, (ev.clientX - r.x) / r.width, (ev.clientY - r.y) / r.height); };
    s.addEventListener("wheel", wheel, { passive: false });
    return () => s.removeEventListener("wheel", wheel);
  }, [!!pos]);

  // dragging: the background moves the view, a node moves itself; a press without movement is a click
  const scale = () => { const r = svg.current.getBoundingClientRect(); return Math.max(view[2] / r.width, view[3] / r.height); };
  const down = (ev, id) => { ev.stopPropagation(); ev.currentTarget.setPointerCapture(ev.pointerId); drag.current = { id, x: ev.clientX, y: ev.clientY, moved: 0 }; };
  const move = (ev) => {
    const g = drag.current;
    if (!g) return;
    const s = scale(), dx = (ev.clientX - g.x) * s, dy = (ev.clientY - g.y) * s;
    g.moved += Math.abs(ev.clientX - g.x) + Math.abs(ev.clientY - g.y);
    g.x = ev.clientX; g.y = ev.clientY;
    if (!g.id) setView(([x, y, w, h]) => [x - dx, y - dy, w, h]);
    else if (g.moved > 4) setPos((p) => new Map(p).set(g.id, [p.get(g.id)[0] + dx, p.get(g.id)[1] + dy, p.get(g.id)[2]]));
  };
  const up = () => { const g = drag.current; drag.current = null; if (g?.id && g.moved <= 4) onNode(g.id); };
  const hover = useMemo(() => (h, ev) => {
    if (!h || drag.current) return setHov(null);
    const r = box.current.getBoundingClientRect();
    setHov({ ...h, x: ev.clientX - r.x, y: ev.clientY - r.y, flip: ev.clientX - r.x > r.width - 280 });
  }, []);

  const shown = useMemo(() => { // strongest nodes first; a name that would cover another name or node only shows on hover
    if (!pos) return new Set();
    const kept = [];
    for (const n of [...nodes].sort((a, b) => !!b.asked - !!a.asked || b.r - a.r)) {
      if (kept.length >= labels || !pos.has(n.id)) continue;
      const w = half(n), [x, y] = spot(n, pos.get(n.id));
      const covers = nodes.some((m) => { if (m.id === n.id || !pos.has(m.id)) return false; const [p, q] = pos.get(m.id); return Math.abs(p - x) < w + m.r - 4 && Math.abs(q - y) < m.r + 5; });
      if ((n.asked || layered || !covers) && !kept.some((k) => Math.abs(k.x - x) < k.w + w && Math.abs(k.y - y) < 17)) kept.push({ id: n.id, x, y, w });
    }
    return new Set(kept.map((k) => k.id));
  }, [nodes, pos, labels, layered]);

  const drawn = useMemo(() => {
    if (!pos || nodes.some((n) => !pos.has(n.id))) return [];
    const taken = nodes.flatMap((n) => { const [x, y] = pos.get(n.id); return [[x, y, n.r + 10, n.r + 9], ...(shown.has(n.id) ? [[...spot(n, pos.get(n.id)), half(n) + 9, 17]] : [])]; });
    const deg = (id) => links.filter((e) => e.source === id || e.target === id).length;
    return links.map((e) => {
      const a = at.get(e.source), b = at.get(e.target), [ax, ay] = pos.get(a.id), [bx, by] = pos.get(b.id);
      const dx = bx - ax, dy = by - ay, l = Math.hypot(dx, dy) || 1, cx = (ax + bx) / 2 - (dy / l) * e.bend * 2, cy = (ay + by) / 2 + (dx / l) * e.bend * 2;
      const end = (x, y, r) => { const m = Math.hypot(cx - x, cy - y) || 1; return [x + ((cx - x) / m) * r, y + ((cy - y) / m) * r]; };
      const [x1, y1] = end(ax, ay, a.r + 3), [x2, y2] = end(bx, by, b.r + (e.directed ? 5 : 3));
      let tag;
      if (e.no) { // the number sits where it covers no node, name or other number
        const lean = layered ? Math.sign(deg(a.id) - deg(b.id)) : 0; // near the end with fewer edges, where the lines are apart
        const spots = (lean ? [0.74, 0.66, 0.58, 0.82, 0.5, 0.42, 0.34] : [0.5, 0.42, 0.58, 0.34, 0.66, 0.27, 0.73, 0.2, 0.8]).map((t) => { if (lean < 0) t = 1 - t; const u = 1 - t; return [u * u * x1 + 2 * u * t * cx + t * t * x2, u * u * y1 + 2 * u * t * cy + t * t * y2]; });
        tag = spots.find(([x, y]) => !taken.some(([p, q, w, h]) => Math.abs(x - p) < w && Math.abs(y - q) < h)) ?? spots[0];
        taken.push([...tag, 28, 21]);
      }
      // a path is drawn away from the start of the reasoning, also when the relation points back to it
      return { e, tag, d: `M${x1} ${y1}Q${cx} ${cy} ${x2} ${y2}`, back: layered && a.depth > b.depth, delay: animate ? (layered ? Math.min(a.depth, b.depth) * STEP + 0.25 : 0.2 + (e.no ?? 0) * 0.06) : 0 };
    });
  }, [links, pos, shown, at, animate, layered]);

  const near = useMemo(() => {
    if (!hov) return null;
    const es = new Set(hov.edge ? [hov.edge] : links.filter((e) => e.source === hov.node || e.target === hov.node));
    return { es, ns: new Set([hov.node, ...[...es].flatMap((e) => [e.source, e.target])]) };
  }, [hov?.node, hov?.edge, links]);

  const ready = pos && view && nodes.every((n) => pos.has(n.id));
  const dim = (on) => (near && !on ? "dim" : "");
  return (
    <div className={cn("graph flex min-h-[220px] flex-1 flex-col", animate && "anim", calm && "calm")}>
      <div className="flex flex-wrap items-center gap-x-5 gap-y-2 px-4 pt-4 pb-2 lg:px-6">
        {head}
        <div className="ml-auto flex items-center gap-1.5">
          {animate && layered && <Button variant="outline" size="sm" onClick={() => setRun(run + 1)}><RotateCcw className="size-3.5" />Xem lại từng bước</Button>}
          <div className="flex items-center rounded-lg border bg-card/80 p-0.5 shadow-xs backdrop-blur">
            {[["Phóng to", Plus, () => zoom(0.8)], ["Thu nhỏ", Minus, () => zoom(1.25)], ["Vừa khung", Maximize, () => setView(fit(pos, size))]].map(([t, Icon, f]) => (
              <Tooltip key={t} text={t}><Button variant="ghost" size="icon-sm" className="size-7" aria-label={t} onClick={f}><Icon className="size-3.5" /></Button></Tooltip>
            ))}
          </div>
        </div>
      </div>
      <div className="relative min-h-0 flex-1 overflow-hidden" ref={box}>
      {ready && (
        <svg ref={svg} key={run} viewBox={view.join(" ")} role="group" className="absolute inset-0 size-full" aria-label={`Đồ thị gồm ${nodes.length} nút và ${links.length} quan hệ`}
          onPointerDown={(ev) => down(ev, null)} onPointerMove={move} onPointerUp={up} onPointerCancel={() => { drag.current = null; }}>
          <defs>
            {["arr", "arr-on"].map((id) => (
              <marker key={id} id={id} viewBox="0 0 10 10" refX="9" refY="5" markerWidth="10" markerHeight="10" orient="auto" markerUnits="userSpaceOnUse"><path className={id} d="M0 0 10 5 0 10z" /></marker>
            ))}
          </defs>
          {drawn.map(({ e, d, delay, back }) => (
            <Edge key={`${e.key}${e.k}`} e={e} d={d} w={e.width} directed={e.directed} delay={delay} hover={hover} click={onEdge}
              cls={`${dim(near?.es.has(e))} ${back ? "back" : ""} ${e.no && e.no === selected ? "on" : ""}`} />
          ))}
          {nodes.map((n) => {
            const s = n.r * 0.88, other = n.label === "Agreement" || n.label === "Event";
            return (
              <g key={n.id} className={`node ${n.asked ? "asked" : ""} ${dim(near?.ns.has(n.id))}`} transform={`translate(${pos.get(n.id).slice(0, 2)})`} tabIndex={0} role="button" aria-label={n.name}
                onPointerDown={(ev) => down(ev, n.id)} onPointerMove={move} onPointerUp={(ev) => { ev.stopPropagation(); up(); }}
                onPointerEnter={(ev) => hover({ node: n.id }, ev)} onPointerLeave={() => hover(null)} onKeyDown={(ev) => { if (ev.key === "Enter") { ev.preventDefault(); onNode(n.id); } }}>
                <g className="pop" style={{ "--d": `${animate && layered ? n.depth * STEP : 0}s` }}>
                  {n.asked && <circle className="halo" r={n.r + 6} />}
                  {n.label === "Organization" || other
                    ? <rect className={`shape ${n.label}`} x={-s} y={-s} width={2 * s} height={2 * s} rx={3} transform={other ? "rotate(45)" : undefined} />
                    : <circle className={`shape ${n.label}`} r={n.r} />}
                </g>
              </g>
            );
          })}
          <g className="names">
            {nodes.map((n) => (shown.has(n.id) || (near && near.ns.size < 25 && near.ns.has(n.id))) && (
              <text key={n.id} x={pos.get(n.id)[2] ? pos.get(n.id)[0] + n.r + 9 : pos.get(n.id)[0]} y={spot(n, pos.get(n.id))[1] + 5} textAnchor={pos.get(n.id)[2] ? "start" : "middle"} className={`${n.asked ? "asked" : ""} ${dim(near?.ns.has(n.id))}`}
                style={{ "--d": `${animate && layered ? n.depth * STEP : 0}s` }}>{title(n)}</text>
            ))}
          </g>
          {drawn.map(({ e, tag, delay }) => tag && (
            <g key={e.no} className={`tag ${e.no === selected ? "on" : ""} ${dim(near?.es.has(e))}`} transform={`translate(${tag})`} style={{ "--d": `${delay + 0.3}s` }}
              onPointerDown={(ev) => ev.stopPropagation()} onPointerMove={(ev) => hover({ edge: e }, ev)} onPointerLeave={() => hover(null)} onClick={() => onEdge?.(e)}>
              <rect x={-7 - String(e.no).length * 3.5} y={-10} width={14 + String(e.no).length * 7} height={20} rx={6} /><text y={4}>{e.no}</text>
            </g>
          ))}
        </svg>
      )}
      {hov && <div className="pointer-events-none absolute z-10 max-w-72 animate-fade-in rounded-lg border bg-card/95 px-3 py-2 text-[13px] leading-snug text-foreground shadow-2xl backdrop-blur" style={{ left: hov.flip ? undefined : hov.x + 14, right: hov.flip ? box.current.clientWidth - hov.x + 14 : undefined, top: hov.y + 14 }}>{hov.edge ? edgeTip(hov.edge) : at.get(hov.node)?.name}</div>}
      </div>
    </div>
  );
}
