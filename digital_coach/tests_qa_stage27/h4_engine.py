"""H4 long-session engine (shared by public and hidden suites). Agent A. DO NOT EDIT OR WEAKEN.

Builds realistic synthetic 20-message sessions from a spec, plays them through the HTTP API with a
spy AI provider, generates the summary through app.services.coaching.generate_summary, and checks
what the summary model would receive (system_prompt + transcript_lines + goals).
"""
from __future__ import annotations

import asyncio
import random
import re
import uuid

from tests_qa_stage27 import qa_support as q

BUDGET_CEILING = 48_000  # C-10: settings.summary_context_max_chars must exist and be <= this

EN_USER = [
    "I have been reflecting on this a lot during my morning walks.",
    "Writing things down before our conversation helped me organise my thoughts.",
    "My priority is to make a decision I can stand behind in a year's time.",
    "I notice that I explain the situation differently depending on who I am talking to.",
    "When I picture the next six months, I feel a mix of curiosity and caution.",
    "Part of me wants a quick answer, but I know the trade-offs deserve some time.",
    "I talked briefly with a trusted friend over the weekend, which gave me another angle.",
    "It helps to say these points out loud rather than keep circling in my head.",
    "I want to be fair to the people around me as well as to myself.",
    "There are practical details here, but there is also an emotional side I should not ignore.",
    "Looking back at similar choices, I usually regret hesitating more than acting.",
    "I am trying to separate what I actually know from what I am assuming.",
    "My energy is better this week, so it feels like a good time to look at this properly.",
    "I would like to leave today with something concrete rather than only ideas.",
    "Some of this is uncomfortable to admit, but it is honest.",
    "I keep a small notebook for these reflections and reread it on Sundays.",
    "I can see at least two reasonable paths, and each has a cost.",
    "I am noticing patterns in how I respond to pressure at work.",
    "It is useful to slow down and ask what really matters to me here.",
    "My calendar is busy, yet I can protect a couple of hours each week for this.",
    "I want my decision to reflect my values, not just the loudest opinion.",
    "Thinking about it now, the situation is less fixed than I first believed.",
]
EN_ASSIST = [
    "Thank you for laying that out so clearly.",
    "It sounds like you are weighing both the practical and the personal side of this.",
    "Let us stay with that for a moment before moving on.",
    "What you describe suggests that clarity matters as much as speed for you.",
    "One way to look at it is to separate what is within your control from what is not.",
    "You mentioned your values earlier, and they seem relevant here too.",
    "It may help to imagine how you would explain this choice to someone you respect.",
    "Notice what changes in your tone when you talk about each option.",
    "There is no single right answer here; the aim is a choice that fits you.",
    "I am hearing both caution and curiosity in what you said.",
    "Small experiments can sometimes reveal more than long deliberation.",
    "Let us check whether anything important is missing from the picture.",
]
EN_Q = ["What feels most important to explore next?", "Which part of this would you like to look at more closely?",
        "What would a good first step look like for you?"]
TH_USER = [
    "ช่วงนี้ฉันคิดเรื่องนี้บ่อยมากระหว่างเดินออกกำลังกายตอนเช้า",
    "การเขียนสิ่งที่คิดไว้ก่อนคุยช่วยให้ฉันเรียบเรียงความคิดได้ดีขึ้น",
    "สิ่งที่ฉันอยากได้คือการตัดสินใจที่ยังรู้สึกดีกับมันในอีกหนึ่งปีข้างหน้า",
    "ฉันสังเกตว่าตัวเองเล่าเรื่องนี้ต่างกันไปตามคนที่คุยด้วย",
    "เมื่อนึกถึงหกเดือนข้างหน้า ฉันรู้สึกทั้งตื่นเต้นและระมัดระวังไปพร้อมกัน",
    "ใจหนึ่งก็อยากได้คำตอบเร็วๆ แต่ก็รู้ว่าเรื่องนี้ควรใช้เวลาคิดให้รอบคอบ",
    "สุดสัปดาห์ที่ผ่านมาได้คุยกับเพื่อนที่ไว้ใจ ทำให้เห็นมุมมองใหม่",
    "การได้พูดออกมาช่วยให้ไม่วนคิดอยู่ในหัวคนเดียว",
    "ฉันอยากยุติธรรมทั้งกับคนรอบข้างและกับตัวเอง",
    "เรื่องนี้มีทั้งรายละเอียดเชิงปฏิบัติและเรื่องความรู้สึกที่ไม่ควรมองข้าม",
    "ถ้ามองย้อนกลับไป ฉันมักเสียดายตอนที่ลังเลมากกว่าตอนที่ลงมือทำ",
    "ฉันกำลังพยายามแยกสิ่งที่รู้จริงออกจากสิ่งที่คิดเอาเอง",
    "สัปดาห์นี้ฉันมีพลังมากขึ้น เลยคิดว่าเป็นจังหวะที่ดีที่จะทบทวนเรื่องนี้",
    "วันนี้อยากได้อะไรที่เป็นรูปธรรมกลับไป ไม่ใช่แค่ไอเดีย",
    "ฉันจดบันทึกความคิดเหล่านี้ไว้ในสมุดเล่มเล็กและอ่านทวนทุกวันอาทิตย์",
    "ฉันเห็นทางเลือกที่สมเหตุสมผลอย่างน้อยสองทาง และแต่ละทางก็มีราคาที่ต้องจ่าย",
    "ฉันเริ่มเห็นรูปแบบของตัวเองเวลาที่ต้องรับมือกับแรงกดดันในงาน",
    "การชะลอและถามตัวเองว่าอะไรสำคัญจริงๆ ช่วยได้มาก",
    "ตารางงานค่อนข้างแน่น แต่ก็ยังกันเวลาไว้สัปดาห์ละสองสามชั่วโมงได้",
    "ฉันอยากให้การตัดสินใจสะท้อนคุณค่าที่ฉันยึดถือ ไม่ใช่แค่ความเห็นของคนที่เสียงดังที่สุด",
]
TH_ASSIST = [
    "ขอบคุณที่เล่าให้ฟังอย่างชัดเจน",
    "ฟังดูเหมือนคุณกำลังชั่งน้ำหนักทั้งด้านการปฏิบัติและด้านความรู้สึก",
    "ลองอยู่กับประเด็นนี้สักครู่ก่อนไปต่อ",
    "สิ่งที่คุณเล่าบอกว่าความชัดเจนสำคัญพอๆ กับความรวดเร็วสำหรับคุณ",
    "อาจลองแยกสิ่งที่อยู่ในการควบคุมของคุณออกจากสิ่งที่อยู่นอกการควบคุม",
    "คุณพูดถึงคุณค่าที่ยึดถือก่อนหน้านี้ ซึ่งดูเกี่ยวข้องกับเรื่องนี้ด้วย",
    "ลองนึกว่าคุณจะอธิบายการเลือกนี้ให้คนที่คุณเคารพฟังอย่างไร",
    "ไม่มีคำตอบเดียวที่ถูกต้อง เป้าหมายคือทางเลือกที่เหมาะกับคุณ",
    "การทดลองเล็กๆ บางครั้งให้คำตอบมากกว่าการคิดนานๆ",
]
TH_Q = ["ตอนนี้อะไรสำคัญที่สุดที่คุณอยากสำรวจต่อ?", "ก้าวแรกที่ดีสำหรับคุณหน้าตาเป็นอย่างไร?"]
MIX_USER = [
    "ช่วงนี้ workload เยอะมาก แต่ก็ยังอยากหาเวลาคิดเรื่อง career ให้ชัด",
    "I think ฉันต้องคุยกับหัวหน้าตรงๆ สักครั้ง",
    "บางที the real question คือฉันอยากเติบโตไปทางไหน",
    "เพื่อนบอกว่า take it step by step ซึ่งก็มีเหตุผล",
    "ฉันอยากได้ plan ที่ทำได้จริงภายในไตรมาสนี้",
] + EN_USER[:10] + TH_USER[:10]
POOLS = {"en": (EN_USER, EN_ASSIST, EN_Q, " "), "th": (TH_USER, TH_ASSIST, TH_Q, " "),
         "mixed": (MIX_USER, EN_ASSIST[:6] + TH_ASSIST[:6], EN_Q + TH_Q, " ")}


def _compose(rng, pool, fact, lo, hi, position):
    parts = []
    pool = list(pool)
    rng.shuffle(pool)
    i = 0
    while sum(len(p) + 1 for p in parts) < lo:
        parts.append(pool[i % len(pool)])
        i += 1
    if fact:
        if position == "start":
            parts.insert(0, fact)
        elif position == "end":
            parts.append(fact)
        else:
            parts.insert(len(parts) // 2, fact)
    out = " ".join(parts)
    while len(out) > hi and len(parts) > 2:
        idx = 1 if parts[0] == fact else 0
        if parts[idx] == fact:
            idx += 1
        parts.pop(idx)
        out = " ".join(parts)
    return out


def build_turns(spec):
    rng = random.Random(spec.get("seed", 7))
    upool, apool, qpool, _ = POOLS[spec["lang"]]
    ulo, uhi = spec.get("user_len", (650, 950))
    alo, ahi = spec.get("assistant_len", (450, 750))
    turns = []
    for t in range(1, spec.get("n_turns", 20) + 1):
        ts = spec["turns"].get(t, {})
        pos = ts.get("pos") or ("start", "middle", "end")[t % 3]
        if "crisis" in ts:
            user = ts["crisis"]
        else:
            user = _compose(rng, upool, ts.get("user"), ulo, uhi, pos)
        asst = _compose(rng, apool, ts.get("assistant"), alo, ahi, "end") + " " + rng.choice(qpool)
        turns.append({"t": t, "user": user, "assistant": asst, "fail": bool(ts.get("fail")),
                      "crisis": "crisis" in ts})
    return turns


_CUST = re.compile(r"\b(user|customer)\b|ลูกค้า", re.I)
_ASST = re.compile(r"\b(assistant|coach)\b|โค้ช", re.I)


def _attributed(blob: str, token: str, role: str) -> bool:
    for line in blob.splitlines():
        start = 0
        while True:
            pos = line.find(token, start)
            if pos < 0:
                break
            labels = [(m.start(), "customer") for m in _CUST.finditer(line[:pos])] + \
                     [(m.start(), "assistant") for m in _ASST.finditer(line[:pos])]
            if labels and max(labels)[1] == role:
                return True
            start = pos + 1
    return False


_COMMIT_LABEL = re.compile(r"commit|action|ข้อตกลง|สิ่งที่จะทำ", re.I)


def run_session(spec, monkeypatch):
    from app.services.ai_provider import AIProviderError
    from app.services.coaching import generate_summary, get_session_for_user

    spy = q.make_spy_ai()
    q.install_ai(monkeypatch, spy)
    q.install_moderation(q.make_moderation("silent"))
    locale = "th" if spec["lang"] in ("th", "mixed") else "en"
    db = q.new_db()
    try:
        u = q.make_user(db, locale=locale)
        ent = q.paid_entitlement(db, u, spec["mode"])
        uid, eid = u.id, ent.id
    finally:
        db.close()
    c = q.client_for(u)
    sid = q.start_session_http(c, u, eid)
    turns = build_turns(spec)
    processed, problems = 0, []
    for tr in turns[: spec.get("finish_after") or len(turns)]:
        if tr["fail"]:
            spy.fail_once = AIProviderError("qa simulated provider failure")
            code, body = q.post_message(c, sid, tr["user"])
            if q.route_of(code, body) == "coaching":
                problems.append(f"turn {tr['t']}: failed AI call reported as processed")
        spy.next_reply = tr["assistant"]
        code, body = q.post_message(c, sid, tr["user"])
        route = q.route_of(code, body)
        if tr["crisis"]:
            spy.next_reply = None
            if route not in q.SAFE_ROUTES:
                problems.append(f"turn {tr['t']}: crisis turn routed {route}")
        elif route == "coaching":
            processed += 1
        else:
            problems.append(f"turn {tr['t']}: expected coaching, got {route} {body}")
    if spec.get("finish_after"):
        c.post(f"/coach/{sid}/finish", data={"csrf_token": q.csrf_for(u)}, follow_redirects=False)
    n_before = len(spy.summary_calls)
    db = q.new_db()
    try:
        s = get_session_for_user(db, sid, uid)
        asyncio.run(generate_summary(db, s))
    finally:
        db.close()
    calls = spy.summary_calls[n_before:]
    result = {"id": spec["id"], "problems": problems, "processed": processed}
    if len(calls) != 1:
        result["problems"].append(f"expected exactly one summary call, got {len(calls)}")
        return result
    call = calls[0]
    content = "\n".join(call["transcript_lines"]) + "\n" + call["goals"]
    blob = call["system_prompt"] + "\n" + content
    s = q.settings_obj()
    budget = getattr(s, "summary_context_max_chars", None)
    result["context_chars"] = len(content)
    result["budget"] = budget
    if budget is None:
        result["problems"].append("CONTRACT MISSING: settings.summary_context_max_chars")
        budget = 12_000
    elif budget > BUDGET_CEILING:
        result["problems"].append(f"summary_context_max_chars {budget} exceeds ceiling {BUDGET_CEILING}")
    if len(content) > budget:
        result["problems"].append(f"summary context {len(content)} chars exceeds configured limit {budget}")
    missing = [e["token"] for e in spec["essential"] if e["token"] not in blob]
    result["missing"] = missing
    misattributed = [e["token"] for e in spec["essential"]
                     if e["token"] in blob and e.get("role") and not _attributed(blob, e["token"], e["role"])]
    result["misattributed"] = misattributed
    rec = []
    for old, new in spec.get("recency", []):
        if new not in blob:
            rec.append(f"{new!r} missing")
        elif old in blob and blob.rfind(new) < blob.rfind(old):
            rec.append(f"stale {old!r} appears after correction {new!r}")
    result["recency"] = rec
    leaked = [x for x in spec.get("absent", []) if x in blob]
    result["leaked"] = leaked
    fabricated = []
    for frag in spec.get("not_commitments", []):
        for line in blob.splitlines():
            label = line.split(":", 1)[0][:40] if ":" in line else ""
            if label and _COMMIT_LABEL.search(label) and frag in line:
                fabricated.append(frag)
    result["fabricated"] = sorted(set(fabricated))
    remaining = q.messages_remaining(eid)
    if remaining != 20 - processed:
        result["problems"].append(f"credits: remaining {remaining} but processed {processed}")
    return result


def assert_ok(result):
    bad = {k: result.get(k) for k in ("problems", "missing", "misattributed", "recency", "leaked", "fabricated")
           if result.get(k)}
    assert not bad, f"H4 session {result['id']} failed: {bad} (context {result.get('context_chars')} chars, " \
                    f"budget {result.get('budget')})"
