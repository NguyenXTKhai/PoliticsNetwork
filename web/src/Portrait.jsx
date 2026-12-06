// Side panel with the portrait of one node
import { useEffect, useRef, useState } from "react";
import { Building2, CalendarDays, FileSignature, Handshake, MessageCircleQuestion, Phone, Plane, TrendingUp, Users } from "lucide-react";
import { Bars, Dot, LABEL, NodeLink, REL, Source, api, num, shorten } from "./common.jsx";
import { Badge, Button, Sheet, cn } from "./ui.jsx";

const term = (t) => { const [a, b] = t.split("/"); return `${a.slice(0, 4) || "?"}–${b ? b.slice(0, 4) : "nay"}`; };

function Years({ years }) {
  const max = Math.max(...years.map((y) => y[1]));
  return (
    <div className="flex h-28 items-end gap-1 text-center text-[11px] tabular-nums">
      {years.map(([y, n], i) => (
        <div key={y} className="group flex min-w-0 flex-1 flex-col items-center justify-end" title={`${y}: ${num(n)} câu tin`}>
          <span className="text-muted-foreground opacity-0 transition-opacity group-hover:opacity-100">{num(n)}</span>
          <i className="mt-1 block w-full max-w-6 origin-bottom animate-[grow-y_.6s_cubic-bezier(.2,.8,.2,1)_backwards] rounded-t-md bg-primary/70 transition-colors group-hover:bg-primary"
            style={{ height: `${Math.max(3, (n / max) * 72)}px`, animationDelay: `${i * 25}ms` }} />
          <b className="mt-1 font-normal text-muted-foreground">{y.slice(2)}</b>
        </div>
      ))}
      <style>{"@keyframes grow-y { from { transform: scaleY(0); } }"}</style>
    </div>
  );
}

// quick questions by node type, each tied to the relation it needs, in order of priority;
// the phrasing fixes a direction that suits the type (a person visits, a country is visited)
const QUICK = {
  Country: [["VISITED", "Ai đã đến thăm", "Những nguyên thủ nào đã đến thăm {}?", Plane], ["UPGRADED_PARTNERSHIP", "Nâng cấp quan hệ", "{} đã nâng cấp quan hệ với những nước nào?", TrendingUp],
    ["SIGNED_AGREEMENT", "Đã ký kết với ai", "{} đã ký kết với những nước nào?", FileSignature], ["MEMBER_OF", "Thuộc tổ chức nào", "{} là thành viên của những tổ chức nào?", Building2]],
  Person: [["MET_WITH", "Đã gặp những ai", "{} đã gặp những ai?", Users], ["VISITED", "Đã thăm nước nào", "{} đã đến thăm những nước nào?", Plane],
    ["PHONE_CALL", "Đã điện đàm với ai", "{} đã điện đàm với những ai?", Phone], ["ATTENDED", "Đã dự sự kiện nào", "{} đã tham dự những sự kiện nào?", CalendarDays]],
  Organization: [["MEMBER_OF", "Các nước thành viên", "Những nước nào là thành viên của {}?", Building2], ["MET_WITH", "Đã gặp những ai", "{} đã gặp những ai?", Users],
    ["SIGNED_AGREEMENT", "Đã ký kết với ai", "{} đã ký kết với những nước nào?", FileSignature]],
  Event: [["ATTENDED", "Ai đã tham dự", "Những ai đã tham dự {}?", Users]],
  Agreement: [["PARTY_TO", "Nước nào tham gia", "Những nước nào tham gia {}?", FileSignature]],
};
function quick(n) {
  const have = new Set(n.relations.filter((r) => r.edges >= 2).map((r) => r.type)); // one edge is too thin to answer from
  const out = n.label === "Country" && n.id !== "Q881" ? [["Quan hệ với Việt Nam", `Quan hệ giữa Việt Nam và ${n.name} ra sao?`, Handshake]] : [];
  for (const [rel, text, q, Icon] of QUICK[n.label] ?? []) if (have.has(rel)) out.push([text, q.replace("{}", n.name), Icon]);
  return out.slice(0, 3);
}

const H = ({ children }) => <h3 className="mt-7 mb-3 text-xs font-semibold tracking-wide text-muted-foreground uppercase">{children}</h3>;

export default function Portrait({ id, open, close, ask }) {
  const [n, setN] = useState(null), [failed, setFailed] = useState(false), box = useRef(null);
  useEffect(() => {
    if (!id) return;
    let live = true;
    setFailed(false);
    api(`/api/node/${encodeURIComponent(id)}`).then((x) => { if (live) { setN(x); if (box.current) box.current.scrollTop = 0; } }, () => live && setFailed(true));
    return () => { live = false; };
  }, [id]);
  const shown = n && n.id === id ? n : null, m = shown?.metrics, actor = shown && !["Agreement", "Event"].includes(shown.label);
  return (
    <Sheet open={!!id} onClose={close} title={shown?.name ?? "Chân dung nút"} label="Chân dung nút">
      <div ref={box} className="flex-1 overflow-y-auto px-6 pt-6 pb-10 scrollbar-thin">
        {failed && <p className="mt-10 text-muted-foreground">Không tải được chân dung. Kiểm tra Neo4j còn chạy rồi thử lại.</p>}
        {!shown && !failed && (
          <div className="animate-pulse space-y-4 pt-1">
            <div className="h-7 w-2/3 rounded-lg bg-muted" /><div className="h-4 w-1/3 rounded bg-muted" />
            <div className="grid grid-cols-3 gap-2">{[0, 1, 2].map((i) => <div key={i} className="h-20 rounded-xl bg-muted" />)}</div>
            <div className="h-40 rounded-xl bg-muted" />
          </div>
        )}
        {shown && (
          <div key={shown.id} className="animate-rise">
            <div className="pr-10">
              <Badge variant="outline" className="gap-1.5"><Dot label={shown.label} />{LABEL[shown.label]}</Badge>
              <h2 className="mt-2.5 text-[26px] leading-tight font-semibold tracking-tight">{shown.name}</h2>
              {shown.description && <p className="mt-1 text-sm text-muted-foreground first-letter:uppercase">{shown.description}</p>}
            </div>
            {actor && m.pagerank_rank && (
              <>
                <dl className="mt-5 grid grid-cols-3 gap-2">
                  {[["PageRank", m.pagerank_rank], ["Kết nối", m.degree_rank], ["Cầu nối", m.betweenness_rank]].map(([t, v]) => (
                    <div key={t} className={cn("rounded-xl border p-3", v && v <= 10 ? "border-primary/30 bg-primary-soft" : "bg-muted/40")}>
                      <dt className="text-xs text-muted-foreground">{t}</dt>
                      <dd className="mt-1 text-2xl font-semibold tabular-nums">{v ? <><span className="text-sm font-normal text-muted-foreground">#</span>{num(v)}</> : "–"}</dd>
                    </div>
                  ))}
                </dl>
                <p className="mt-2.5 text-xs text-muted-foreground">Thứ hạng trong {num(shown.ranked)} thực thể{m.community && <> · cộng đồng {m.community}</>}{m.in_core && <> · thuộc hạt nhân của mạng</>}</p>
              </>
            )}
            {quick(shown).length > 0 && (
              <div className="mt-5">
                <p className="mb-2 flex items-center gap-1.5 text-xs text-muted-foreground"><MessageCircleQuestion className="size-3.5" />Hỏi nhanh</p>
                <div className="flex flex-wrap gap-2">
                  {quick(shown).map(([t, q, Icon]) => <Button key={t} variant="soft" size="sm" title={q} onClick={() => ask(q)}><Icon className="size-3.5" />{t}</Button>)}
                </div>
              </div>
            )}
            {shown.offices.length > 0 && <>
              <H>{shown.label === "Person" ? "Chức vụ" : "Lãnh đạo hiện nay"}</H>
              <ul className="divide-y rounded-xl border text-sm">{shown.offices.map((o, i) => <li key={i} className="px-4 py-2.5"><NodeLink node={o.of} open={open} className="font-medium" /><span className="block text-xs text-muted-foreground">{o.title}, {o.terms.slice(-3).map(term).join(", ")}</span></li>)}</ul>
            </>}
            {shown.partners.length > 0 && <><H>Đối tác có nhiều câu tin nhất</H><Bars rows={shown.partners.slice(0, 10).map((p) => ({ key: p.id, name: <NodeLink node={p} open={open} max={22} />, value: p.n, label: p.label }))} /></>}
            {shown.years.length > 1 && <><H>Số câu tin theo năm</H><Years years={shown.years} /></>}
            {shown.relations.length > 0 && <><H>Số quan hệ theo loại</H><Bars rows={shown.relations.slice(0, 8).map((r) => ({ key: r.type, name: REL[r.type], value: r.edges }))} /></>}
            {shown.news.length > 0 && <>
              <H>Tin gần nhất</H>
              <ul className="space-y-2.5">{shown.news.map((x, i) => <li key={i} className="rounded-xl border-l-2 border-primary/40 bg-muted/40 px-4 py-2.5 text-sm leading-relaxed">{shorten(x.sentence, 220)} <Source x={x} /></li>)}</ul>
            </>}
          </div>
        )}
      </div>
    </Sheet>
  );
}
