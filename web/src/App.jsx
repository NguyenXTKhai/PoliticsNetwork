import { useEffect, useRef, useState } from "react";
import { ChartNoAxesColumn, MessagesSquare, Network, Search } from "lucide-react";
import Chat from "./Chat.jsx";
import Explore from "./Explore.jsx";
import Portrait from "./Portrait.jsx";
import Sna from "./Sna.jsx";
import Stage from "./Stage.jsx";
import { Dot, api, askStream, num } from "./common.jsx";
import { Badge, Kbd, Tabs, TabsContent, TabsList, TabsTrigger, TooltipProvider, cn } from "./ui.jsx";

const TABS = [["chat", "Hỏi đáp", MessagesSquare], ["net", "Khám phá mạng", Network], ["sna", "Phân tích mạng", ChartNoAxesColumn]];

const Logo = () => (
  <svg viewBox="0 0 32 32" className="size-9 shrink-0" aria-hidden="true">
    <rect width="32" height="32" rx="9" fill="#0b1424" />
    <path d="M8 22 16 9l9 11z" fill="none" stroke="#8fa6c4" strokeWidth="1.6" />
    <circle cx="8" cy="22" r="3.6" fill="#3987e5" /><circle cx="16" cy="9" r="3.6" fill="#d95926" /><circle cx="25" cy="20" r="3.6" fill="#199e70" />
  </svg>
);

function Finder({ open }) {
  const [q, setQ] = useState(""), [hits, setHits] = useState(null), [at, setAt] = useState(0), box = useRef(null), input = useRef(null);
  useEffect(() => {
    if (q.trim().length < 2) return setHits(null);
    let live = true;
    const t = setTimeout(() => api(`/api/search?q=${encodeURIComponent(q.trim())}`).then((h) => { if (live) { setHits(h); setAt(0); } }, () => {}), 180);
    return () => { live = false; clearTimeout(t); };
  }, [q]);
  useEffect(() => { // "/" jumps to the search box
    const key = (e) => { if (e.key === "/" && !/INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName)) { e.preventDefault(); input.current.focus(); } };
    addEventListener("keydown", key);
    return () => removeEventListener("keydown", key);
  }, []);
  const go = (id) => { open(id); setQ(""); };
  const key = (e) => {
    if (e.key === "Enter" && hits?.length) { e.preventDefault(); go(hits[at].id); } // or the key would press the close button of the panel
    else if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); if (hits?.length) setAt((at + (e.key === "ArrowDown" ? 1 : -1) + hits.length) % hits.length); }
    else if (e.key === "Escape") { setHits(null); input.current.blur(); }
  };
  return (
    <div className="relative w-full lg:w-72" ref={box} onBlur={(e) => !box.current.contains(e.relatedTarget) && setHits(null)}>
      <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
      <input ref={input} type="search" value={q} placeholder="Tìm nước, người, tổ chức" aria-label="Tìm nút trong mạng" autoComplete="off" onChange={(e) => setQ(e.target.value)} onKeyDown={key}
        role="combobox" aria-expanded={!!hits?.length} aria-controls="finder-list" aria-activedescendant={hits?.length ? `hit-${at}` : undefined}
        className="h-10 w-full rounded-xl border bg-muted/60 pr-10 pl-9 text-sm transition-colors outline-none placeholder:text-muted-foreground hover:bg-muted focus:border-primary/60 focus:bg-background focus:ring-4 focus:ring-primary/10 [&::-webkit-search-cancel-button]:hidden" />
      <Kbd className="pointer-events-none absolute top-1/2 right-3 -translate-y-1/2 max-lg:hidden">/</Kbd>
      {hits && (
        <ul id="finder-list" role="listbox" className="absolute inset-x-0 top-12 z-30 animate-pop-in overflow-hidden rounded-xl border bg-card p-1.5 shadow-xl">
          {hits.length ? hits.map((h, i) => (
            <li key={h.id} id={`hit-${i}`} role="option" aria-selected={i === at}>
              <button type="button" tabIndex={-1} onMouseEnter={() => setAt(i)} onClick={() => go(h.id)}
                className={cn("flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-sm", i === at && "bg-primary-soft text-primary-ink")}><Dot label={h.label} />{h.name}</button>
            </li>
          )) : <li className="px-2.5 py-2 text-sm text-muted-foreground">Không có trong mạng</li>}
        </ul>
      )}
    </div>
  );
}

// the line between chat and graph: drag it, use the arrow keys, or double-click for the default width
const SPLIT = 36, limit = (v) => Math.max(22, Math.min(70, v)); // % of the window
function Splitter({ value, set }) {
  const [held, setHeld] = useState(false);
  const key = (e) => {
    const d = { ArrowLeft: -2, ArrowRight: 2 }[e.key];
    if (d) { e.preventDefault(); set(limit(value + d)); } else if (e.key === "Home") { e.preventDefault(); set(SPLIT); }
  };
  return (
    <div role="separator" aria-orientation="vertical" aria-label="Độ rộng khung hỏi đáp" aria-valuenow={Math.round(value)} aria-valuemin={22} aria-valuemax={70} tabIndex={0}
      title="Kéo để đổi độ rộng, bấm đúp để về mặc định" onKeyDown={key} onDoubleClick={() => set(SPLIT)} data-held={held || undefined}
      onPointerDown={(e) => { if (e.button) return; e.preventDefault(); e.currentTarget.setPointerCapture(e.pointerId); setHeld(true); }}
      onPointerMove={(e) => held && set(limit((e.clientX / innerWidth) * 100))} onLostPointerCapture={() => setHeld(false)}
      className="group relative z-10 -ml-2 w-4 cursor-col-resize touch-none outline-none max-lg:hidden">
      <span className="absolute inset-y-0 left-[7px] w-0.5 bg-transparent transition-colors group-hover:bg-primary/60 group-focus-visible:bg-primary group-data-held:bg-primary" />
      <span className="absolute top-1/2 left-[5px] h-11 w-1.5 -translate-y-1/2 rounded-full bg-slate-400 shadow transition-colors group-hover:bg-primary group-focus-visible:bg-primary group-data-held:bg-primary" />
    </div>
  );
}

export default function App() {
  const [tab, setTab] = useState(() => (TABS.some(([t]) => t === location.hash.slice(1)) ? location.hash.slice(1) : "chat"));
  const [status, setStatus] = useState(undefined), [net, setNet] = useState(undefined), [runs, setRuns] = useState([]), [current, setCurrent] = useState(null);
  const [selected, setSelected] = useState(null), [portrait, setPortrait] = useState(null), busy = useRef(false), [working, setWorking] = useState(false);
  const [split, setSplit] = useState(() => { try { return limit(+localStorage.getItem("split") || SPLIT); } catch { return SPLIT; } });
  useEffect(() => { try { localStorage.setItem("split", split); } catch { /* private window: the width is not kept */ } }, [split]);
  useEffect(() => { api("/api/status").then(setStatus, () => setStatus(null)); api("/api/network?limit=200").then(setNet, () => setNet(null)); }, []);
  useEffect(() => { history.replaceState(null, "", `#${tab}`); if (tab !== "chat") scrollTo(0, 0); }, [tab]);

  async function ask(text) {
    const question = text.trim(), id = Date.now();
    setPortrait(null); setTab("chat");
    if (!question || busy.current) return;
    const update = (x) => setRuns((rs) => rs.map((r) => (r.id === id ? { ...r, ...x } : r)));
    busy.current = true; setWorking(true);
    setRuns((rs) => [...rs, { id, question, stage: "plan", r: null }]);
    let last = "";
    try {
      for await (const { stage, data } of askStream(question)) {
        if (stage === "error") throw new Error(data);
        last = stage;
        if (stage === "plan") update({ stage: "graph" });
        if (stage === "result") { update({ stage: "write", r: data }); setCurrent(id); setSelected(null); }
        if (stage === "answer") update({ stage: "done", r: data });
      }
      if (last !== "answer") throw new Error("incomplete");
    } catch { update({ stage: "error" }); }
    busy.current = false; setWorking(false);
  }
  const cite = (id, no) => {
    setCurrent(id); setSelected(no);
    if (innerWidth <= 900) document.querySelector(".stage").scrollIntoView({ block: "start" });
  };
  return (
    <TooltipProvider delayDuration={300}>
      <Tabs value={tab} onValueChange={setTab} className="flex min-h-dvh flex-col lg:h-dvh">
        <header className="sticky top-0 z-20 flex flex-wrap items-center gap-x-6 gap-y-3 border-b bg-background/85 px-4 py-3 backdrop-blur-md lg:grid lg:h-16 lg:grid-cols-[1fr_auto_1fr] lg:px-7 lg:py-0">
          <div className="flex min-w-0 items-center gap-3">
            <Logo />
            <div className="min-w-0 leading-tight">
              <h1 className="truncate text-[15px] font-semibold tracking-tight">Mạng lưới ngoại giao</h1>
              <p className="truncate text-xs text-muted-foreground">{status ? `${num(status.nodes)} nút · ${num(status.edges)} quan hệ · ${num(status.sentences)} câu tin` : "Nguyên thủ, quốc gia và tổ chức quốc tế"}</p>
            </div>
          </div>
          <TabsList aria-label="Các phần" className="order-3 w-full justify-between lg:order-none lg:w-auto">
            {TABS.map(([t, text, Icon]) => <TabsTrigger key={t} value={t} className="min-w-0 flex-1 px-2 max-sm:text-[13px] sm:px-3.5 lg:flex-none"><Icon aria-hidden="true" className="max-sm:hidden" />{text}</TabsTrigger>)}
          </TabsList>
          <div className="flex flex-1 items-center justify-end gap-3 lg:flex-none lg:justify-self-end">
            {status?.model && (
              <Badge variant="outline" className="h-7 gap-2 rounded-full px-2.5 max-xl:hidden" title="Mô hình ngôn ngữ ≤ 9 tỉ tham số, chạy trên máy">
                <span className="relative flex size-2"><span className="absolute inline-flex size-full animate-ping rounded-full bg-emerald-400 opacity-60" /><span className="relative size-2 rounded-full bg-emerald-500" /></span>
                {status.model}
              </Badge>
            )}
            <Finder open={setPortrait} />
          </div>
        </header>

        {/* the chat stays mounted, so answers and scroll position survive a look at the other tabs */}
        <TabsContent value="chat" forceMount className="min-h-0 flex-1 data-[state=inactive]:hidden lg:grid lg:grid-cols-[clamp(360px,var(--split),calc(100%-440px))_0_minmax(0,1fr)]" style={{ "--split": `${split}%` }}>
          <Chat runs={runs} current={current} busy={working} ask={ask} cite={cite} selected={selected} status={status} open={setPortrait} />
          <Splitter value={split} set={setSplit} />
          {(tab === "chat" || runs.length > 0) && <Stage run={runs.find((r) => r.id === current)} net={net} selected={selected} select={setSelected} open={setPortrait} />}
        </TabsContent>
        <TabsContent value="net" className="flex min-h-0 flex-1 flex-col">
          {net ? <Explore net={net} open={setPortrait} />
            : <main className="dark stage-bg grid flex-1 place-items-center p-6 text-center text-muted-foreground">{net === null ? "Không tải được mạng. Kiểm tra Neo4j còn chạy rồi tải lại trang." : "Đang tải mạng"}</main>}
        </TabsContent>
        <TabsContent value="sna" className="min-h-0 flex-1 overflow-y-auto scrollbar-thin"><Sna open={setPortrait} /></TabsContent>
        <Portrait id={portrait} open={setPortrait} close={() => setPortrait(null)} ask={ask} />
      </Tabs>
    </TooltipProvider>
  );
}
