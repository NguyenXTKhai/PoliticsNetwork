"""Question -> entities -> plan -> graph traversal -> numbered facts with news evidence -> cited answer.

The model is used twice (plan, wording) and is checked both times: an invalid plan falls back to the keyword planner, and
a summary that cites unknown facts, names entities outside the facts or denies the result is dropped. The result list itself
always comes from the graph, never from the model.
"""
from __future__ import annotations

import re
import time

from .graph import Graph, Result, Row
from .linker import Linker
from .llm import LLM
from .plan import Plan, describe, messages, missing_steps, rule_plan, schema, time_range, to_plan

MAX_ANSWERS, MAX_FACTS = 10, 14
NOT_FOUND = "Không tìm thấy trong dữ liệu."
SCOPE = ("Mình chỉ trả lời về quan hệ ngoại giao giữa các quốc gia, tổ chức và lãnh đạo có trong mạng, "
         "dựa trên tin từ The Guardian, VnExpress và Báo Quốc tế.")
METRIC = {"pagerank": "PageRank (mức ảnh hưởng)", "degree": "số đối tượng có quan hệ trực tiếp",
          "betweenness": "betweenness (vai trò cầu nối)", "relation": "số câu tin"}
ANSWER_SYSTEM = """Bạn là trợ lý về mạng lưới ngoại giao. Phần KẾT QUẢ là đáp án đúng, đã được truy vấn từ đồ thị. Hãy viết 2-4 câu tiếng Việt tóm tắt KẾT QUẢ để trả lời câu hỏi; danh sách đầy đủ sẽ hiện ngay bên dưới nên không cần liệt kê hết.
- Câu đầu trả lời thẳng câu hỏi, nêu 2-3 kết quả mạnh nhất. Không tự đếm: nếu nêu số lượng thì chỉ dùng đúng số ghi ở dòng đầu của KẾT QUẢ.
- Sau mỗi ý ghi số dữ kiện trong ngoặc vuông, ví dụ [1] hoặc [2][3]. Chỉ dùng số có trong KẾT QUẢ.
- Gọi người bằng tên, không thêm chức danh.
- Không thêm người, nước, ngày tháng hoặc con số ngoài KẾT QUẢ và TIN. Không khẳng định điều gì "không có" hay "chưa từng" trừ khi KẾT QUẢ nói vậy. Ngày là ngày đăng tin."""
TITLE = (r"(?:(?:cựu|nguyên)\s+)?(?:Tổng thống|Thủ tướng|Phó Thủ tướng|Ngoại trưởng|Bộ trưởng Ngoại giao|Bộ trưởng Quốc phòng|Tổng Bí thư|"
         r"Chủ tịch nước|Chủ tịch|Nhà lãnh đạo|Quốc vương|Tổng thư ký)")
# multi-hop answers: the model only words ONE chain; given all of them it mixed up who did what ("gặp ... để lên án các nước này")
CHAIN_SYSTEM = """Viết 1-2 câu tiếng Việt kể lại CHUỖI DỮ KIỆN theo đúng thứ tự.
- Mỗi dữ kiện là một sự việc riêng: giữ đúng ai làm gì với ai, nối bằng "còn", "và" hoặc dấu chấm. Không suy ra mục đích, nguyên nhân hay thứ tự thời gian giữa các dữ kiện.
- Ghi số dữ kiện trong ngoặc vuông ngay sau từng sự việc, dùng đủ mọi số.
- Gọi người và nước đúng như tên trong dữ kiện, không thêm chức danh, không thêm gì ngoài dữ kiện.
Ví dụ: "A đã hội đàm với B [1], còn B từng lên án C [2]." """
CITE = re.compile(r"\[\d+(?:\s*,\s*\d+)*\]")
RETRY_CITE = "Viết lại đoạn trên: sau mỗi ý phải ghi số dữ kiện trong ngoặc vuông, ví dụ [1] hoặc [2][3]. Chỉ dùng số có trong KẾT QUẢ."


def sentences(text: str) -> list[str]:
    """Splits a summary into sentences; a citation after the full stop ("... Israel. [2]") stays with its sentence."""
    return [x.strip() for x in re.split(r"(?<=[.!?])\s+(?!\[)|\n+", text) if x.strip()]


LINKING = re.compile(r"\b(?:để|nhằm|vì|do đó|vì vậy|vì thế|nhờ|sau khi|sau đó|trước khi|dẫn đến|khiến)\b", re.I)
COUNT = re.compile(r"(\d+)\**\s+(?:quốc gia|nước|người|nhà lãnh đạo|lãnh đạo|kết quả|thực thể|tổ chức|thành viên)", re.I)
# the graph returned results, so a summary that denies something is wrong (seen with several models)
DENIAL = re.compile(r"không (?:cung cấp|có (?:thông tin|ghi nhận|dữ liệu|đủ)|đề cập|cho biết|ghi nhận|tìm thấy|thể xác định)|chưa (?:từng|có|gặp)", re.I)


class Chatbot:
    def __init__(self, use_llm: bool = True) -> None:
        self.lk = Linker()
        self.graph = Graph(self.lk)
        self.llm = LLM() if use_llm else None
        self.has_llm = False
        self.strict = True  # drop uncited sentences and retry an answer without citations (False: the old behaviour, for the evaluation)
        self.find_llm()

    def find_llm(self) -> bool:
        """The model server may start after the chatbot, so a missing model is looked for again."""
        self.has_llm = self.has_llm or bool(self.llm and self.llm.available())
        return self.has_llm

    # ------------------------------------------------------------ plan
    def plan(self, question: str, ments) -> tuple[Plan, str, str]:
        """-> (plan, "llm" | "rules", reason for the fallback)."""
        if not self.has_llm:
            return rule_plan(question, ments, self.lk), "rules", "không có mô hình ngôn ngữ"
        msgs, why, partial = messages(question, ments, self.lk), "", None
        for _ in range(2):  # one retry with the error message
            try:
                raw = self.llm.chat(msgs, schema=schema(len(ments)), max_tokens=300)
            except Exception as e:  # noqa: BLE001 - server error or timeout
                why = f"lỗi mô hình: {type(e).__name__}"
                break
            try:
                plan = to_plan(raw, question, ments, self.lk)
                if not (lost := missing_steps(question, plan)):
                    return plan, "llm", ""
                partial = partial or plan
                why = f"thiếu hành động {', '.join(lost)} trong câu hỏi"
            except ValueError as e:
                why = f"kế hoạch không hợp lệ: {e}"
            msgs = msgs + [{"role": "assistant", "content": raw},
                           {"role": "user", "content": f"Chưa đúng: {why}. Đọc lại câu hỏi và viết lại JSON đầy đủ: {question}"}]
        if partial and partial.intent == "rank":  # "who travels most": the keyword planner is reliable for these
            return rule_plan(question, ments, self.lk), "rules", why
        if partial:
            return partial, "llm", why
        return rule_plan(question, ments, self.lk), "rules", why

    # ------------------------------------------------------------ facts
    def facts(self, res: Result) -> list[dict]:
        rows: list[Row] = []
        answers = res.answers[:MAX_ANSWERS]
        for a in answers:  # whole reasoning paths only, strongest answers first
            new = [r for p in a["paths"] for r in p if r.rel not in {x.rel for x in rows}]
            if rows and len(rows) + len(new) > MAX_FACTS:
                break
            rows += new
            a["shown"] = True
        rows += [r for r in res.rows if r.rel not in {x.rel for x in rows}][:MAX_FACTS - len(rows)]
        ev = self.graph.evidence(rows) if rows else {}
        out = [{"no": i, "rel": r.rel, "text": self.graph.fact(r), "type": r.type, "source": r.s, "target": r.t, "n": r.n,
                "nodes": list(dict.fromkeys([r.s, r.t, r.src, r.dst])), "evidence": ev.get(r.rel, []),
                "origin": "Wikidata" if not r.dates else "báo chí"} for i, r in enumerate(rows, 1)]
        no = {f["rel"]: f["no"] for f in out}
        for a in answers:
            a["cites"] = list(dict.fromkeys(no[r.rel] for p in a["paths"] for r in p if r.rel in no)) if a.get("shown") else []
        return out

    # ------------------------------------------------------------ wording
    def template(self, plan: Plan, res: Result, facts: list[dict], ents: list[str]) -> str:
        nm, cite = self.lk.name, lambda ns: "".join(f"[{n}]" for n in ns)
        text = {f["no"]: f["text"] for f in facts}
        lines: list[str] = []
        if plan.intent == "find":
            lines.append(f"Dữ liệu có {len(res.answers)} kết quả" + (", mạnh nhất là:" if len(res.answers) > 1 else ":"))
            for a in res.answers:
                if a.get("shown"):
                    lines.append(f"- **{nm(a['id'])}**: " + "; ".join(f"{text[n]} [{n}]" for n in a["cites"]))
            rest = [nm(a["id"]) for a in res.answers if not a.get("shown")]
            if rest:
                lines.append("Ngoài ra: " + ", ".join(rest[:20]) + (f" và {len(rest) - 20} kết quả khác" if len(rest) > 20 else "") + ".")
            if plan.negative:
                lines[0] = (f"Có {len(res.answers)} kết quả thỏa điều kiện đầu và không có quan hệ ở điều kiện sau trong dữ liệu: "
                            + ", ".join(nm(a["id"]) for a in res.answers[:MAX_ANSWERS]) + ".")
                lines.append("Lưu ý: điều kiện phủ định nghĩa là không tìm thấy trong dữ liệu tin, không phải chắc chắn chưa từng xảy ra.")
        elif plan.intent == "path":
            for a in res.answers:
                if a.get("shown"):
                    lines.append(f"- {' → '.join(nm(x) for x in a['nodes'])} ({len(a['nodes']) - 1} bước) {cite(a['cites'])}")
        elif plan.intent == "rank":
            what = METRIC[plan.metric]
            lines.append(f"Xếp hạng theo {what}:")
            for i, r in enumerate(res.table, 1):
                v = r["value"] if isinstance(r["value"], int) else f"{r['value']:.4f}"
                lines.append(f"{i}. **{nm(r['id'])}**: {v}" + cite([f["no"] for f in facts if r["id"] in f["nodes"]][:3]))
        elif plan.intent == "community" and res.table:
            t = res.table[0]
            lines.append(f"**{nm(ents[0])}** thuộc cộng đồng {t['community']} gồm {t['size']} thực thể. "
                         f"Các nút trung tâm: {', '.join(nm(x) for x in t['top'][:10])}.")
            lines += [f"- {f['text']} [{f['no']}]" for f in facts]
        else:
            if plan.intent == "profile" and res.table:
                p = res.table[0]["props"]
                lines.append(f"**{nm(ents[0])}** ({p.get('description') or self.lk.nodes[ents[0]]['label']})" + (
                    f": hạng {p['pagerank_rank']} PageRank, hạng {p['degree_rank']} số kết nối, hạng {p['betweenness_rank']} cầu nối; "
                    f"cộng đồng {p['community']}{', thuộc hạt nhân của mạng' if p.get('in_core') else ''}." if "pagerank_rank" in p else "."))
            lines += [f"- {f['text']} [{f['no']}]" for f in facts]
        return "\n".join(lines + [f"({n})" for n in res.notes])

    def untitled(self, text: str, ids: set[str]) -> str:
        """Drops titles before names: the model recalls them from memory and gets them wrong ("Ngoại trưởng Pháp Emmanuel Macron")."""
        names = {self.lk.name(q) for q in ids if self.lk.nodes[q]["label"] == "Person"}
        names |= {n.split()[-1] for n in names if len(n.split()[-1]) > 3}
        if not names:
            return text
        who = "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))
        country = lambda s: all(w[0].isupper() or w == "bang" for w in s.split())  # noqa: E731 - "Thủ tướng Đức gặp Macron" stays
        return re.sub(rf"\b{TITLE}((?:\s+[\w-]+){{0,4}}?)(?:\s*,\s*|\s+(?:và\s+)?)(?=(?:{TITLE}\s+)?(?:{who})\b)",
                      lambda m: "" if country(m[1]) else m[0], text, flags=re.I)

    def check(self, text: str, facts: list[dict], context: set[str], dates: str = "", top: list[str] = (),
              negative: bool = False, counts: str = "") -> str:
        """'' if the model's summary is supported by the facts, otherwise the reason it is rejected."""
        if not negative and (m := DENIAL.search(text)):
            return f"phủ nhận kết quả: '{m[0]}'"
        if wrong := {n for n in COUNT.findall(text) if not re.search(rf"(?<!\d){n}(?!\d)", counts)}:
            return f"số lượng không khớp: {', '.join(sorted(wrong))}"
        linked = {m.id for m in self.lk.link(text)[0]}
        if top and not linked & set(top):
            return "không nhắc tới kết quả nào"
        cites = [int(n) for g in re.findall(r"\[([\d,\s]+)\]", text) for n in re.findall(r"\d+", g)]
        if not cites and facts:
            return "không có trích dẫn"
        if bad := sorted(set(cites) - {f["no"] for f in facts}):
            return f"trích dẫn không tồn tại {bad}"
        allowed = context | {n for f in facts for n in f["nodes"]}
        allowed |= {c for q in allowed for c in self.lk.led.get(q, ())}  # "tổng thống Ukraine Zelensky"
        for f in facts:  # names inside the quoted sentences are allowed as well
            for x in f["evidence"]:
                allowed |= {m.id for m in self.lk.link(x["sentence"])[0]}
        names = {self.lk.name(q) for q in allowed}
        extra = [m.text for m in self.lk.link(text)[0] if m.id not in allowed and m.via == "alias" and self.lk.name(m.id) not in names]
        if extra:
            return "nhắc tới thực thể ngoài dữ kiện: " + ", ".join(extra[:3])
        source = " ".join([f["text"] + " ".join(x["sentence"] + x["date"] for x in f["evidence"]) for f in facts])
        years = set(re.findall(r"\b(?:19|20)\d\d\b", text)) - set(re.findall(r"(?:19|20)\d\d", source + dates))
        return f"năm ngoài dữ kiện: {sorted(years)}" if years else ""

    def write_chain(self, plan: Plan, res: Result, facts: list[dict]) -> tuple[str, str]:
        """The answer itself comes from the graph; the model words the strongest chain, or its facts are quoted as they are."""
        nm, best = self.lk.name, res.answers[0]
        if plan.intent == "path":
            via = " và ".join(nm(x) for x in best["nodes"][1:-1])
            lead = f"Đường ngắn nhất có {len(best['nodes']) - 1} bước" + (f", mạnh nhất là qua **{via}**." if via else ": hai bên có quan hệ trực tiếp.")
        else:
            top = [f"**{nm(a['id'])}**" for a in res.answers[:5]]
            lead = ("Kết quả duy nhất là " if len(top) == 1 else "Nổi bật nhất là ") + (", ".join(top[:-1]) + " và " if top[1:] else "") + top[-1] + "."
        chain = [f for f in facts if f["no"] in best["cites"]]
        user = "CHUỖI DỮ KIỆN:\n" + "\n".join(f"[{f['no']}] {f['text']}" for f in chain)
        quoted = f"{lead}\nVí dụ: " + "; ".join(f"{f['text']} [{f['no']}]" for f in chain) + "."
        try:
            text = self.llm.chat([{"role": "system", "content": CHAIN_SYSTEM}, {"role": "user", "content": user}], max_tokens=220).strip()
        except Exception as e:  # noqa: BLE001
            return quoted, f"template (lỗi mô hình: {type(e).__name__})"
        ids = {n for f in chain for n in f["nodes"]}
        text = self.untitled(self.untitled(text, ids), ids)
        cited = {int(n) for g in re.findall(r"\[([\d,\s]+)\]", text) for n in re.findall(r"\d+", g)}
        why = self.check(text, chain, ids, counts=" ".join(x["sentence"] for f in chain for x in f["evidence"]))
        if not why and (m := LINKING.search(text)):
            why = f"tự nối các dữ kiện bằng '{m[0]}'"
        if not why and cited != {f["no"] for f in chain}:
            why = "thiếu dữ kiện của chuỗi"
        return (quoted, f"template ({why})") if why else (f"{lead}\nVí dụ: {text}", "llm")

    def write(self, question, plan, res, facts, ents, base) -> tuple[str, str]:
        """-> (short summary by the model, "llm"), or ("", reason) and the caller shows the template alone."""
        if not self.has_llm:
            return "", "template"
        if res.answers and (plan.intent == "path" or not plan.negative and any(len(c.hops) > 1 for c in plan.chains)):
            return self.write_chain(plan, res, facts)
        ev = "\n".join(f"[{f['no']}] {f['evidence'][0]['date']}: {f['evidence'][0]['sentence'][:260]}" for f in facts if f["evidence"])
        user = f"CÂU HỎI: {question}\n\nKẾT QUẢ:\n{base}\n\nTIN:\n{ev}"
        try:
            text = self.llm.chat([{"role": "system", "content": ANSWER_SYSTEM}, {"role": "user", "content": user}], max_tokens=350).strip()
        except Exception as e:  # noqa: BLE001
            return "", f"template (lỗi mô hình: {type(e).__name__})"
        if not facts:  # rankings by network metrics have no news sentences to cite
            text = re.sub(r"\s*\[[\d,\s]+\]", "", text)
        found = [a["id"] for a in res.answers if "nodes" not in a] or [x for a in res.answers for x in a.get("nodes", [])]
        table = [r["id"] for r in res.table if "id" in r]
        context = set(ents) | set(found) | set(table) | {x for r in res.table for x in r.get("top", [])}
        for _ in range(2):  # "Tổng Bí thư, Chủ tịch nước Tô Lâm"
            text = self.untitled(text, context | {n for f in facts for n in f["nodes"]})
        dates, top = " ".join(time_range(question)), found[:MAX_ANSWERS] or table
        counts = base.split("\n")[0] + " ".join(x["sentence"] for f in facts for x in f["evidence"])
        test = lambda t, top=top: self.check(t, facts, context, dates, top=top, negative=plan.intent == "find" and plan.negative,  # noqa: E731
                                             counts=counts)
        if self.strict and facts and not CITE.search(text):  # one more try: without citations nothing in it can be checked
            try:
                text = self.llm.chat([{"role": "system", "content": ANSWER_SYSTEM}, {"role": "user", "content": user},
                                      {"role": "assistant", "content": text}, {"role": "user", "content": RETRY_CITE}], max_tokens=350).strip()
            except Exception as e:  # noqa: BLE001
                return "", f"template (lỗi mô hình: {type(e).__name__})"
            for _ in range(2):
                text = self.untitled(text, context | {n for f in facts for n in f["nodes"]})
        if self.strict and facts:  # every sentence must point at a fact: uncited ones ("Ngoài ra, Bỉ cũng ...") and ones that fail the check are dropped
            parts = sentences(text)
            kept = [x for x in parts if CITE.search(x) and not test(x, ())]
            if kept and len(kept) < len(parts) and not test(" ".join(kept)):
                text = " ".join(kept)
        why = test(text)
        return ("", f"template ({why})") if why else (text, "llm")

    # ------------------------------------------------------------ ask
    def ask(self, question: str) -> dict:
        for _, r in self.stream(question):
            pass
        return r

    def stream(self, question: str):
        """Yields ("plan", r), ("result", r) and ("answer", r): r is the same dict, filled in step by step."""
        t0 = time.time()
        ments, missing = self.lk.link(question)
        dfrom, dto = time_range(question)
        plan, planner, why = self.plan(question, ments)
        ents = [m.id for m in ments]
        r = {"question": question, "answer": "", "details": "", "missing": missing, "dates": [dfrom, dto],
             "entities": [{"key": f"E{i}", "id": m.id, "name": self.lk.name(m.id), "label": self.lk.nodes[m.id]["label"], "text": m.text}
                          for i, m in enumerate(ments, 1)],
             "plan": plan.model_dump(exclude_defaults=True), "planner": planner, "planner_note": why, "writer": "template",
             "facts": [], "steps": [], "notes": [], "answers": [], "table": [], "graph": {"nodes": [], "edges": []},
             "seconds": {"plan": round(time.time() - t0, 2)}}
        yield "plan", r

        t1 = time.time()
        res = self.graph.execute(plan, ents, dfrom, dto) if plan.intent != "none" else Result()
        facts = self.facts(res)
        if (dfrom or dto) and facts:
            res.notes.append("Thời gian được lọc theo ngày đăng tin; sự kiện có thể xảy ra trước đó.")
        nodes = list(dict.fromkeys(ents + [n for f in facts for n in (f["source"], f["target"])]))
        r.update(facts=facts, steps=res.cypher, notes=res.notes, table=res.table)
        r["answers"] = [{"id": a["id"], "name": " → ".join(map(self.lk.name, a["nodes"])) if "nodes" in a else self.lk.name(a["id"]),
                         "score": a["score"]} for a in res.answers]
        r["graph"] = {"nodes": [{"id": q, "name": self.lk.name(q), "label": self.lk.nodes[q]["label"], "asked": q in ents} for q in nodes],
                      "edges": [{k: f[k] for k in ("no", "source", "target", "type", "n")} for f in facts]}
        found = bool(res.answers or res.rows or res.table)
        if plan.intent == "none":
            r["answer"] = SCOPE if not missing else f"{', '.join(missing)} không có trong mạng. {SCOPE}"
        elif not found:
            when = f" trong khoảng {dfrom or 'đầu dữ liệu'} đến {dto or 'nay'}" if dfrom or dto else ""
            r["answer"] = NOT_FOUND + (f" Không có quan hệ phù hợp{when}." if ments else "")
        else:
            r["details"] = self.template(plan, res, facts, ents)
        r["seconds"]["graph"] = round(time.time() - t1, 2)
        yield "result", r

        t2 = time.time()
        if found:  # a model that did not answer the plan in time is not asked for the summary either
            failed = why.startswith("lỗi mô hình")
            r["answer"], r["writer"] = ("", f"template ({why})") if failed else self.write(question, plan, res, facts, ents, r["details"])
            if not r["answer"]:  # no model, or its summary was rejected: the list is the answer
                r["answer"], r["details"] = r["details"], ""
        r["seconds"]["answer"] = round(time.time() - t2, 2)
        yield "answer", r

    def entities_text(self, question: str) -> str:
        return describe(self.lk.link(question)[0], self.lk)
