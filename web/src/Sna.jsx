// Network analysis: the results of src/sna.py
import { useEffect, useState } from "react";
import { Crown, Layers, Newspaper, Orbit, Route } from "lucide-react";
import { Bars, Dot, Legend, NodeLink, api, num } from "./common.jsx";
import { Badge, Card, CardContent, CardDescription, CardHeader, CardTitle, Segmented, cn } from "./ui.jsx";

function Distances({ d }) {
  const share = (h) => { const t = Object.values(h).reduce((a, b) => a + b, 0); return (i) => ((h[i] ?? 0) / t) * 100; };
  const real = share(d.distance_hist), rnd = share(d.erdos_renyi.distance_hist), y = (v) => 190 - (v / 60) * 170;
  const bar = (x, v, c, t) => v >= 0.05 && (
    <g key={c}><path fill={c} d={`M${x} 190V${Math.min(190, y(v) + 4)}q0 -4 4 -4h18q4 0 4 4V190z`}><title>{`${t}: ${num(v, 1)}%`}</title></path>{v > 5 && <text className="val" x={x + 13} y={y(v) - 7}>{num(v)}</text>}</g>
  );
  return (
    <svg className="chart mt-2 block h-auto w-full" viewBox="0 0 520 232" role="img" aria-label="Phân bố khoảng cách giữa các cặp nút">
      {[0, 20, 40, 60].map((v) => <g key={v}><path className="grid" d={`M34 ${y(v)}H520`} /><text x={18} y={y(v) + 4}>{v}</text></g>)}
      {[1, 2, 3, 4, 5, 6, 7].map((k, i) => <g key={k}>{bar(44 + i * 68, real(k), "var(--Country)", `${k} bước, mạng ngoại giao`)}{bar(72 + i * 68, rnd(k), "var(--Person)", `${k} bước, mạng ngẫu nhiên`)}<text x={71 + i * 68} y={208}>{k}</text></g>)}
      <text x={275} y={228}>số bước</text>
    </svg>
  );
}

const Section = ({ icon: Icon, title, children }) => (
  <div className="mt-12 mb-4">
    <h2 className="flex items-center gap-2.5 text-xl font-semibold tracking-tight"><span className="grid size-8 place-items-center rounded-lg bg-primary-soft text-primary-ink"><Icon className="size-4" /></span>{title}</h2>
    {children && <p className="mt-2 max-w-[80ch] text-muted-foreground">{children}</p>}
  </div>
);
const th = "py-2.5 pr-4 text-left text-xs font-semibold text-muted-foreground", td = "py-3 pr-4 tabular-nums";

export default function Sna({ open }) {
  const [s, setS] = useState(undefined), [metric, setMetric] = useState("pagerank");
  useEffect(() => { api("/api/sna").then(setS, () => setS(null)); }, []);
  if (!s) return <main className="grid min-h-[60vh] place-items-center text-muted-foreground">{s === null ? "Không tải được số liệu. Chạy python src/sna.py rồi tải lại trang." : "Đang tải số liệu"}</main>;
  const d = s.small_world.diplomatic, c = s.communities, k = s.core, vn = s.ranking.vietnam_rank, lang = s.ranking.top_by_language;
  const row = (name, x) => (
    <tr className="border-t">
      <td className={cn(td, "font-medium")}>{name}</td><td className={cn(td, "text-right")}>{num(x.nodes)}</td><td className={cn(td, "text-right")}>{num(x.L, 2)}</td>
      <td className={cn(td, "text-right text-muted-foreground")}>{num(x.erdos_renyi.L, 2)}</td><td className={cn(td, "text-right")}>{num(x.C, 3)}</td>
      <td className={cn(td, "text-right text-muted-foreground")}>{num(x.erdos_renyi.C, 3)}</td><td className={cn(td, "pr-0 text-right font-semibold")}>{num(x.erdos_renyi.sigma, 1)}</td>
    </tr>
  );
  const stats = [[num(d.L, 2), "bước giữa hai nút, tính trung bình"], [`${num(d.share_within_3_hops * 100)}%`, "cặp nút cách nhau tối đa 3 bước"], [d.diameter, "bước giữa hai nút xa nhau nhất"], [num(d.erdos_renyi.sigma, 1), "chỉ số σ, lớn hơn 1 là thế giới nhỏ"]];
  return (
    <main className="mx-auto w-full max-w-[1240px] px-4 pt-6 pb-16 lg:px-7">
      <section className="dark stage-bg relative overflow-hidden rounded-3xl border p-7 text-foreground shadow-xl lg:p-9">
        <div className="grid items-center gap-8 xl:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
          <div>
            <Badge className="rounded-full"><Orbit className="size-3.5" />Thế giới nhỏ</Badge>
            <h2 className="mt-3 text-3xl leading-tight font-semibold tracking-tight text-balance">Hai nút bất kỳ cách nhau khoảng ba bước</h2>
            <p className="mt-3 max-w-[60ch] text-muted-foreground">Khoảng cách ngắn như mạng ngẫu nhiên, nhưng các nút gom cụm nhiều hơn hẳn.</p>
          </div>
          <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            {stats.map(([v, t]) => (
              <div key={t} className="rounded-2xl border bg-card/60 p-4 backdrop-blur">
                <dd className="text-3xl font-semibold tracking-tight tabular-nums lg:text-4xl">{v}</dd>
                <dt className="mt-1.5 text-xs leading-snug text-muted-foreground">{t}</dt>
              </div>
            ))}
          </dl>
        </div>
      </section>

      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <Card className="flex flex-col">
          <CardHeader><CardTitle>Khoảng cách giữa các cặp nút</CardTitle><CardDescription>% số cặp nút theo số bước</CardDescription></CardHeader>
          <CardContent className="flex flex-1 flex-col">
            <div className="flex gap-4 text-xs text-muted-foreground">
              <span className="inline-flex items-center gap-1.5"><i className="size-2.5 rounded-[2px] bg-country" />Mạng ngoại giao</span>
              <span className="inline-flex items-center gap-1.5"><i className="size-2.5 rounded-[2px] bg-person" />Mạng ngẫu nhiên cùng cỡ</span>
            </div>
            <div className="my-auto"><Distances d={d} /></div>
          </CardContent>
        </Card>
        <Card className="flex flex-col">
          <CardHeader><CardTitle>So với mạng ngẫu nhiên cùng số nút và số cạnh</CardTitle></CardHeader>
          <CardContent className="flex flex-1 flex-col">
            <div className="overflow-x-auto">
              <table className="w-full text-sm whitespace-nowrap">
                <thead>
                  <tr><th /><th /><th colSpan={2} className={cn(th, "pb-0 text-center")}>Khoảng cách</th><th colSpan={2} className={cn(th, "pb-0 text-center")}>Hệ số gom cụm</th><th /></tr>
                  <tr>{["Mạng", "Nút", "Thật", "Ngẫu nhiên", "Thật", "Ngẫu nhiên", "σ"].map((h, i) => <th key={i} className={cn(th, i && "text-right", i === 6 && "pr-0")}>{h}</th>)}</tr>
                </thead>
                <tbody>{row("Ngoại giao", d)}{row("Toàn mạng", s.small_world.full)}</tbody>
              </table>
            </div>
            <p className="mt-auto rounded-xl bg-muted px-4 py-3 text-xs leading-relaxed text-muted-foreground">Nút thỏa thuận và sự kiện làm hệ số gom cụm của toàn mạng cao lên do cách dựng đồ thị, nên dòng đầu là bằng chứng chính. Mạng ngẫu nhiên giữ nguyên số kết nối của từng nút có hệ số gần bằng ({num(d.same_degrees.C, 3)}), tức là sự gom cụm chủ yếu đến từ các nút lớn.</p>
          </CardContent>
        </Card>
      </div>

      <Section icon={Crown} title="Xếp hạng các nút" />
      <div className="grid gap-4 lg:grid-cols-2">
        <Card className="flex flex-col">
          <CardHeader className="flex-row flex-wrap items-center justify-between gap-3">
            <CardTitle>12 nút đứng đầu</CardTitle>
            <Segmented label="Chỉ số xếp hạng" value={metric} onChange={setMetric} options={[["pagerank", "PageRank"], ["degree", "Số kết nối"], ["betweenness", "Cầu nối"]]} />
          </CardHeader>
          <CardContent className="flex flex-1 flex-col gap-5">
            <Bars key={metric} className="flex-1 content-between gap-y-3" rows={s.ranking.top[metric].slice(0, 12).map((x) => ({ key: x.id, name: <NodeLink node={x} open={open} />, value: x.value, label: x.type, text: num(x.value, metric === "degree" ? 0 : 4) }))} />
            <Legend labels={["Country", "Person", "Organization"]} />
          </CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle className="flex items-center gap-2"><Newspaper className="size-4 text-muted-foreground" />Thứ hạng phụ thuộc nguồn tin</CardTitle>
            <CardDescription>Theo PageRank, Việt Nam đứng thứ <b className="text-foreground">{vn.all}</b> khi dùng mọi nguồn, thứ <b className="text-foreground">{vn.vi}</b> nếu chỉ dùng báo tiếng Việt và thứ <b className="text-foreground">{vn.en}</b> nếu chỉ dùng The Guardian.</CardDescription></CardHeader>
          <CardContent>
            <table className="w-full text-sm">
              <thead><tr><th className={cn(th, "w-14")}>Hạng</th><th className={th}>Báo tiếng Việt</th><th className={th}>The Guardian</th></tr></thead>
              <tbody>{lang.vi.map((x, i) => (
                <tr key={x.id} className="border-t">
                  <td className={cn(td, "py-2.5")}><span className={cn("grid size-6 place-items-center rounded-full text-xs font-semibold", i < 3 ? "bg-primary-soft text-primary-ink" : "text-muted-foreground")}>{i + 1}</span></td>
                  <td className={cn(td, "py-2.5", x.id === "Q881" && "font-semibold")}><NodeLink node={x} open={open} /></td>
                  <td className={cn(td, "py-2.5", lang.en[i].id === "Q881" && "font-semibold")}><NodeLink node={lang.en[i]} open={open} /></td>
                </tr>
              ))}</tbody>
            </table>
          </CardContent>
        </Card>
      </div>

      <Section icon={Layers} title={`${c.communities.length} cộng đồng`}>Phân cụm Louvain, modularity {num(c.modularity_best, 2)}. Ranh giới không cố định: {c.runs} lần chạy chỉ giống nhau ở mức vừa phải (ARI trung bình {num(c.ari_mean, 2)}).</Section>
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
        {c.communities.map((x) => (
          <Card key={x.id} className="p-5">
            <div className="flex items-center justify-between gap-3">
              <span className="flex items-center gap-2 font-semibold"><span className="grid size-7 place-items-center rounded-lg bg-muted text-xs tabular-nums">{x.id}</span>Cộng đồng {x.id}</span>
              <Badge variant="outline">{num(x.size)} nút</Badge>
            </div>
            <div className="mt-3 flex flex-wrap gap-x-3 gap-y-1 text-sm">{x.nucleus.map((n) => <NodeLink key={n.id} node={n} open={open} />)}</div>
            {x.in_network_core > 0 && <p className="mt-3 text-xs text-muted-foreground">{x.in_network_core} nút thuộc hạt nhân toàn mạng</p>}
          </Card>
        ))}
      </div>

      <Section icon={Route} title={`Hạt nhân của mạng gồm ${k.size} thực thể`}>Chúng chiếm {num(k.share_of_nodes * 100, 1)}% số nút nhưng liên quan tới {num(k.share_of_edges_touching_core * 100)}% số liên kết ngoại giao. Mỗi thực thể nối với ít nhất {k.k_max} thực thể khác trong hạt nhân (k-core).</Section>
      <Card className="flex flex-wrap gap-2 p-5">
        {k.members.map((m) => <span key={m.id} className="inline-flex items-center gap-2 rounded-full border bg-muted/50 px-3 py-1 text-sm transition-colors hover:border-primary/40 hover:bg-primary-soft"><Dot label={m.type} /><NodeLink node={m} open={open} /></span>)}
      </Card>
    </main>
  );
}
