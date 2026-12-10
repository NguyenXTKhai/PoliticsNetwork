// Node positions, computed once per graph. Both layouts are deterministic, so a question always gives the same picture.

// reasoning paths read from left to right: one column per step, ordered so that few edges cross.
// half(n) is half the width of a name; names of the last column stand beside their nodes, so its rows can be close
export function columns(nodes, edges, W, H, half) {
  const ns = nodes.map((n, i) => ({ ...n, i })), at = new Map(ns.map((n) => [n.id, n])), cols = new Map();
  for (const n of ns) cols.set(n.depth, [...(cols.get(n.depth) ?? []), n]);
  const ds = [...cols.keys()].sort((a, b) => a - b), end = cols.get(ds.at(-1)), beside = ds.length > 1 && end.length > 1;
  const left = Math.max(...cols.get(ds[0]).map(half)), right = Math.max(...end.map(half)) * (beside ? 2 : 1) + (beside ? 24 : 0);
  const step = Math.max(170, Math.min(440, (W - left - right - 56) / Math.max(1, ds.length - 1)));
  for (let sweep = 0; sweep < 7; sweep++) {
    for (const d of sweep % 2 ? [...ds].reverse() : ds) {
      const c = cols.get(d);
      for (const n of c) {
        const nb = sweep ? edges.flatMap((e) => (e.source === n.id ? [at.get(e.target)] : e.target === n.id ? [at.get(e.source)] : [])).filter((m) => m.depth !== d) : [];
        n.key = nb.length ? nb.reduce((s, m) => s + m.y, 0) / nb.length : n.y ?? n.i;
      }
      c.sort((a, b) => a.key - b.key);
      const gap = Math.max(beside && c === end ? 38 : 52, Math.min(140, (H - 24) / c.length));
      c.forEach((n, i) => { n.y = (i - (c.length - 1) / 2) * gap; n.x = ds.indexOf(d) * step; });
    }
  }
  return new Map(ns.map((n) => [n.id, [n.x, n.y, beside && n.depth === ds.at(-1)]]));
}

// a spiral with the strongest nodes in the middle, then a plain force simulation, then spread evenly over the frame
export function forces(nodes, edges, W, H) {
  const N = nodes.map((n, i) => ({ id: n.id, r: n.r, x: 45 * Math.sqrt(i) * Math.cos(i * 2.4), y: 30 * Math.sqrt(i) * Math.sin(i * 2.4), vx: 0, vy: 0 }));
  const at = new Map(N.map((n) => [n.id, n])), deg = new Map();
  const E = edges.map((e) => ({ a: at.get(e.source), b: at.get(e.target), w: Math.min(e.width ?? 1, 3) }));
  for (const e of E) for (const n of [e.a, e.b]) deg.set(n, (deg.get(n) ?? 0) + 1);
  for (let t = 0, alpha = 1; t < 320; t++, alpha *= 0.988) {
    for (let i = 0; i < N.length; i++) for (let j = i + 1; j < N.length; j++) {
      const a = N[i], b = N[j], dx = a.x - b.x, dy = a.y - b.y, d2 = dx * dx + dy * dy || 1, d = Math.sqrt(d2);
      const f = ((9000 / d2 + Math.max(0, a.r + b.r + 22 - d) * 0.25) * alpha) / d;
      a.vx += dx * f; a.vy += dy * f; b.vx -= dx * f; b.vy -= dy * f;
    }
    for (const { a, b, w } of E) {
      const dx = b.x - a.x, dy = b.y - a.y, d = Math.hypot(dx, dy) || 1, f = (((d - 110) / d) * 0.12 * w / Math.min(deg.get(a), deg.get(b))) * alpha;
      a.vx += dx * f; a.vy += dy * f; b.vx -= dx * f; b.vy -= dy * f;
    }
    for (const n of N) {
      n.vx = (n.vx - n.x * 0.012 * alpha) * 0.6;
      n.vy = (n.vy - n.y * 0.022 * alpha) * 0.6;
      n.x += Math.max(-30, Math.min(30, n.vx));
      n.y += Math.max(-30, Math.min(30, n.vy));
    }
  }
  // the simulation packs the hubs in the middle: half of every coordinate comes from its rank, which evens out the density
  const grow = Math.max(1, Math.sqrt((N.length * 6500) / (W * H))), few = Math.min(1, 0.35 + N.length / 24), X = (W - 130) * grow * few, Y = (H - 70) * grow * few;
  for (const [k, room] of [["x", X], ["y", Y]]) {
    const by = [...N].sort((a, b) => a[k] - b[k]), lo = by[0][k], span = by.at(-1)[k] - lo || 1;
    by.map((n, i) => [n, ((n[k] - lo) / span + i / Math.max(1, N.length - 1)) / 2]).forEach(([n, v]) => { n[k] = N.length > 1 ? v * room : 0; });
  }
  for (let t = 0; t < 80; t++) for (let i = 0; i < N.length; i++) for (let j = i + 1; j < N.length; j++) { // room for a name under every node
    const a = N[i], b = N[j], dx = (a.x - b.x) * 0.75 || 0.1, dy = a.y - b.y, d = Math.hypot(dx, dy), push = a.r + b.r + 24 - d;
    if (push <= 0) continue;
    for (const [n, s] of [[a, 1], [b, -1]]) { n.x = Math.max(0, Math.min(X, n.x + (s * push * dx * 0.3) / d)); n.y = Math.max(0, Math.min(Y, n.y + (s * push * dy * 0.3) / d)); }
  }
  return new Map(N.map((n) => [n.id, [n.x, n.y]]));
}

// number of steps of every node from the entities the question starts with
export function depths(r) {
  const start = r.plan.intent === "path" ? r.entities.slice(0, 1) : r.entities;
  const d = new Map(start.filter((e) => r.graph.nodes.some((n) => n.id === e.id)).map((e) => [e.id, 0]));
  const queue = [...d.keys()];
  while (queue.length) {
    const a = queue.shift();
    for (const e of r.graph.edges) for (const [x, y] of [[e.source, e.target], [e.target, e.source]]) {
      if (x === a && !d.has(y)) { d.set(y, d.get(a) + 1); queue.push(y); }
    }
  }
  return d;
}
