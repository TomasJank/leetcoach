#!/usr/bin/env python3
"""leetcoach - daily leetcode review scheduler backed by your real solved set."""
import json, os, sys, time, random, subprocess, urllib.request
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, "state.json")
NEETCODE = os.path.join(HERE, "neetcode.json")
NC_URL = "https://raw.githubusercontent.com/neetcode-gh/leetcode/main/.problemSiteData.json"
GQL = "https://leetcode.com/graphql"
DAY = 86400
SYNC_TTL = 6 * 3600
N_REVIEW, N_NEW = 3, 4
NEW_MIX = ["MEDIUM", "MEDIUM", "MEDIUM", "HARD"]
NOTE_BELOW = 4  # ask "what broke?" at this grade or lower; 5s are clean by definition

GRADES = {
    0: "zero clue",
    1: "didn't solve, vaguely recalled",
    2: "didn't solve, had the right idea",
    3: "solved, significant effort",
    4: "solved, felt tricky",
    5: "solved smoothly",
}


def env():
    return dict(l.strip().split("=", 1) for l in open(os.path.join(HERE, ".env")) if "=" in l)


def load():
    return json.load(open(STATE)) if os.path.exists(STATE) else {"solved": {}, "cards": {}, "synced_at": 0}


def save(s):
    json.dump(s, open(STATE, "w"), indent=1)


def gql(query, variables, cookie=None):
    h = {"Content-Type": "application/json", "User-Agent": "Mozilla/5.0", "Referer": "https://leetcode.com/problemset/"}
    if cookie:
        h["Cookie"] = f"LEETCODE_SESSION={cookie}"
    r = urllib.request.Request(GQL, data=json.dumps({"query": query, "variables": variables}).encode(), headers=h)
    d = json.load(urllib.request.urlopen(r, timeout=30))
    if "errors" in d:
        sys.exit(f"leetcode api: {d['errors'][0]['message']}")
    return d["data"]


Q_SOLVED = """query($c:String!,$l:Int,$s:Int,$f:QuestionFilterInput){
 problemsetQuestionListV2(categorySlug:$c,limit:$l,skip:$s,filters:$f){
  questions{title titleSlug difficulty topicTags{slug}} hasMore}}"""


def sync(s, force=False):
    if not force and time.time() - s.get("synced_at", 0) < SYNC_TTL and s["solved"]:
        return s
    cookie = env()["LEETCODE_SESSION"]
    out, skip = [], 0
    while True:
        d = gql(Q_SOLVED, {"c": "all-code-essentials", "l": 100, "s": skip,
                           "f": {"filterCombineType": "ALL",
                                 "statusFilter": {"questionStatuses": ["SOLVED"], "operator": "IS"}}}, cookie)
        p = d["problemsetQuestionListV2"]
        out += p["questions"]
        skip += 100
        if not p["hasMore"]:
            break
    if not out:
        sys.exit("synced 0 solved problems - your LEETCODE_SESSION cookie is probably expired. "
                 "Grab a fresh one from DevTools > Application > Cookies and update .env")
    s["solved"] = {q["titleSlug"]: {"title": q["title"], "difficulty": q["difficulty"],
                                    "tags": [t["slug"] for t in q["topicTags"]]} for q in out}
    s["synced_at"] = int(time.time())
    for slug, card in s["cards"].items():
        if slug in s["solved"]:
            card["tags"] = s["solved"][slug]["tags"]
    save(s)
    return s


def neetcode():
    if not os.path.exists(NEETCODE):
        json.dump(json.load(urllib.request.urlopen(NC_URL, timeout=30)), open(NEETCODE, "w"))
    return json.load(open(NEETCODE))


def sm2(card, grade):
    """SuperMemo 2. Mutates and returns the card."""
    ef = card.get("ef", 2.5)
    ef = max(1.3, ef + (0.1 - (5 - grade) * (0.08 + (5 - grade) * 0.02)))
    if grade >= 3:
        reps = card.get("reps", 0)
        interval = 1 if reps == 0 else 6 if reps == 1 else round(card["interval"] * ef)
        card["reps"] = reps + 1
    else:
        interval, card["reps"] = 1, 0
    card["ef"], card["interval"] = round(ef, 2), interval
    card["due"] = int(time.time()) + interval * DAY
    card["streak5"] = card.get("streak5", 0) + 1 if grade == 5 else 0
    card["mastered"] = card["streak5"] >= 2
    return card


# leetcode tags 70+ things incl. junk like "newtons-method" and "bubble-sort";
# rarity across all of them just surfaces trivia, so score only on these.
CORE_TAGS = {
    "array", "string", "hash-table", "two-pointers", "sliding-window", "prefix-sum",
    "binary-search", "sorting", "greedy", "stack", "monotonic-stack", "queue",
    "linked-list", "tree", "binary-tree", "binary-search-tree", "depth-first-search",
    "breadth-first-search", "graph", "topological-sort", "union-find", "shortest-path",
    "heap-priority-queue", "dynamic-programming", "backtracking", "recursion",
    "divide-and-conquer", "memoization", "trie", "bit-manipulation", "matrix",
    "math", "design", "simulation", "counting", "intervals",
}


def tag_strength(s):
    c = Counter(t for v in s["solved"].values() for t in v["tags"] if t in CORE_TAGS)
    return {t: c.get(t, 0) for t in CORE_TAGS}


def core_tags(s, slug):
    return [t for t in s["solved"][slug]["tags"] if t in CORE_TAGS]


def tags_for(s, slug):
    """Solved problems carry real leetcode tags; unsolved ones fall back to their neetcode pattern."""
    if slug in s["solved"]:
        return s["solved"][slug]["tags"]
    p = next((p for p in neetcode() if p["link"].strip("/") == slug), None)
    return [p["pattern"]] if p else []


def pick_reviews(s, n):
    now, cards = time.time(), s["cards"]
    due = sorted((k for k, c in cards.items() if not c.get("mastered") and c.get("due", 0) <= now),
                 key=lambda k: cards[k]["due"])
    picks = due[:n]
    if len(picks) < n:
        strength = tag_strength(s)
        cold = [k for k in s["solved"] if k not in cards]
        # weakest-tag-first: a trie problem outranks yet another array problem
        cold.sort(key=lambda k: min([strength[t] for t in core_tags(s, k)] or [999]))
        picks += cold[:n - len(picks)]
    return picks


def pick_new(s, n_mix):
    nc = neetcode()
    solved = set(s["solved"])
    seen = {p["link"].strip("/") for p in nc}
    prog = defaultdict(lambda: [0, 0])
    for p in nc:
        if p.get("neetcode150"):
            prog[p["pattern"]][1] += 1
            if p["link"].strip("/") in solved:
                prog[p["pattern"]][0] += 1
    todo = [p for p in nc if p.get("neetcode150") and p["link"].strip("/") not in solved]
    if not todo:
        return fallback_new(s, n_mix, seen)
    weak = lambda p: prog[p["pattern"]][0] / prog[p["pattern"]][1]
    picks, used = [], set()
    for want in n_mix:
        pool = [p for p in todo if p["difficulty"].upper() == want and p["link"] not in used]
        pool = pool or [p for p in todo if p["link"] not in used]
        if not pool:
            break
        pool.sort(key=weak)
        p = random.choice(pool[:max(3, len(pool) // 4)])
        used.add(p["link"])
        picks.append({"slug": p["link"].strip("/"), "title": p["problem"], "difficulty": p["difficulty"].upper(),
                      "why": f"neetcode · {p['pattern']} ({prog[p['pattern']][0]}/{prog[p['pattern']][1]})"})
    return picks


Q_LIST = """query($c:String!,$l:Int,$s:Int,$f:QuestionFilterInput){
 problemsetQuestionListV2(categorySlug:$c,limit:$l,skip:$s,filters:$f){
  questions{title titleSlug difficulty topicTags{slug} paidOnly} hasMore}}"""


def fallback_new(s, n_mix, _seen):
    """NeetCode 150 exhausted - draw from the full set, weakest tags first."""
    strength = tag_strength(s)
    weakest = [t for t, _ in sorted(strength.items(), key=lambda x: x[1])[:6]]
    cookie = env()["LEETCODE_SESSION"]
    picks, used = [], set(s["solved"])
    for want, tag in zip(n_mix, weakest * 4):
        d = gql(Q_LIST, {"c": "all-code-essentials", "l": 60, "s": 0,
                         "f": {"filterCombineType": "ALL", "topicSlugs": [tag],
                               "difficultyFilter": {"difficulties": [want], "operator": "IS"},
                               "statusFilter": {"questionStatuses": ["SOLVED"], "operator": "IS_NOT"}}}, cookie)
        pool = [q for q in d["problemsetQuestionListV2"]["questions"]
                if not q.get("paidOnly") and q["titleSlug"] not in used]
        if not pool:
            continue
        q = random.choice(pool[:20])
        used.add(q["titleSlug"])
        picks.append({"slug": q["titleSlug"], "title": q["title"], "difficulty": q["difficulty"].upper(),
                      "why": f"weak tag · {tag} ({strength[tag]} solved)"})
    return picks


def last_note(s, slug):
    for h in reversed(s["cards"].get(slug, {}).get("history", [])):
        if h.get("note"):
            d = int((time.time() - h["t"]) / DAY)
            return {"note": h["note"], "ago": "today" if d < 1 else f"{d}d ago"}
    return None


def today_key():
    return time.strftime("%Y-%m-%d")


def build_today(s):
    if s.get("today", {}).get("date") == today_key():
        return s["today"]
    reviews = pick_reviews(s, N_REVIEW)
    t = {"date": today_key(),
         "review": [{"slug": k, "title": s["solved"][k]["title"], "difficulty": s["solved"][k]["difficulty"],
                     "why": review_why(s, k)} for k in reviews],
         "new": pick_new(s, NEW_MIX), "rated": {}}
    s["today"] = t
    save(s)
    return t


def review_why(s, slug):
    c = s["cards"].get(slug)
    if not c:
        strength = tag_strength(s)
        ct = core_tags(s, slug)
        if not ct:
            return "never reviewed"
        thin = min(ct, key=lambda t: strength[t])
        return f"never reviewed · thin tag: {thin} ({strength[thin]} solved)"
    last = c["history"][-1]
    if last.get("seed"):
        return "flagged in your struggle sheet · never re-solved since"
    ago = int((time.time() - c["due"]) / DAY)
    return f"rep {c['reps']} · due {ago}d ago · last: {GRADES[last['g']]} ({last['min']}m)"


def url(slug):
    return f"https://leetcode.com/problems/{slug}/"


def show(s):
    t = build_today(s)
    n = len(s["solved"])
    print(f"\n\033[1mTODAY — {t['date']}\033[0m   {n} solved · {len(s['cards'])} rated\n")
    print("\033[1mREVIEW\033[0m")
    for i, p in enumerate(t["review"], 1):
        mark = "✓" if str(i) in t["rated"] else " "
        print(f" {mark}{i}. [{p['difficulty'][:4]}] {p['title']}\n      {p['why']}\n      {url(p['slug'])}")
    print("\n\033[1mNEW\033[0m")
    for i, p in enumerate(t["new"], len(t["review"]) + 1):
        mark = "✓" if str(i) in t["rated"] else " "
        print(f" {mark}{i}. [{p['difficulty'][:4]}] {p['title']}\n      {p['why']}\n      {url(p['slug'])}")
    print(f"\n  rate them with:  python3 {os.path.basename(__file__)} rate\n")


def rate(s):
    t = build_today(s)
    items = t["review"] + t["new"]
    print("\n  " + "  ".join(f"{k}={v}" for k, v in GRADES.items()) + "\n  (blank = skip)\n")
    for i, p in enumerate(items, 1):
        if str(i) in t["rated"]:
            continue
        print(f"\033[1m{i}. {p['title']}\033[0m [{p['difficulty']}]")
        prev = last_note(s, p["slug"])
        try:
            g = input("   grade 0-5 > ").strip()
            if not g:
                continue
            if not g.isdigit() or int(g) > 5:
                print("   skipped (0-5 only)")
                continue
            m = input("   minutes    > ").strip()
            note = input("   what broke? > ").strip() if int(g) <= NOTE_BELOW else ""
        except (EOFError, KeyboardInterrupt):
            print("\n   stopped, progress saved")
            break
        g, m = int(g), int(m) if m.isdigit() else 0
        card = s["cards"].setdefault(p["slug"], {"title": p["title"], "difficulty": p["difficulty"],
                                                 "tags": tags_for(s, p["slug"]), "history": []})
        card["history"].append({"t": int(time.time()), "g": g, "min": m, **({"note": note} if note else {})})
        sm2(card, g)
        t["rated"][str(i)] = g
        nxt = "mastered, retired" if card["mastered"] else f"next in {card['interval']}d"
        print(f"   → {nxt}")
        # only after grading - showing it first would hand you the approach
        if prev:
            print(f"   \033[2mlast time ({prev['ago']}): {prev['note']}\033[0m")
        print()
        save(s)
    save(s)
    print("logged.\n")


def stats(s):
    strength = tag_strength(s)
    diff = Counter(v["difficulty"] for v in s["solved"].values())
    print(f"\n\033[1mSOLVED\033[0m  {len(s['solved'])}   "
          f"easy {diff['EASY']} · med {diff['MEDIUM']} · hard {diff['HARD']}")
    nc = neetcode()
    solved = set(s["solved"])
    prog = defaultdict(lambda: [0, 0])
    for p in nc:
        if p.get("neetcode150"):
            prog[p["pattern"]][1] += 1
            if p["link"].strip("/") in solved:
                prog[p["pattern"]][0] += 1
    tot = sum(v[0] for v in prog.values())
    print(f"\n\033[1mNEETCODE 150\033[0m  {tot}/150  ({tot/150*100:.0f}%)   "
          f"~{(150-tot)//N_NEW} days left at {N_NEW}/day\n")
    for k, (a, b) in sorted(prog.items(), key=lambda x: x[1][0] / x[1][1]):
        bar = "█" * int(a / b * 18) + "·" * (18 - int(a / b * 18))
        print(f"  {k:24} {a:2}/{b:<3} {bar} {a/b*100:3.0f}%")
    if s["cards"]:
        h = [x for c in s["cards"].values() for x in c["history"]]
        weak = defaultdict(list)
        for c in s["cards"].values():
            for t in c["tags"]:
                weak[t] += [x["g"] for x in c["history"]]
        timed = [x for x in h if x["min"] > 0]
        mins = f" · avg {sum(x['min'] for x in timed)/len(timed):.0f}m" if timed else ""
        seeded = sum(1 for x in h if x.get("seed"))
        print(f"\n\033[1mYOUR RATINGS\033[0m  {len(h)} attempts"
              f"{f' ({seeded} seeded)' if seeded else ''} · avg grade "
              f"{sum(x['g'] for x in h)/len(h):.1f}{mins}")
        ranked = sorted(((t, sum(g)/len(g), len(g)) for t, g in weak.items() if len(g) >= 2), key=lambda x: x[1])
        for t, avg, n in ranked[:8]:
            print(f"  {t:24} avg {avg:.1f} over {n}")
        notes = sorted(((x["t"], c["title"], x["g"], x["note"]) for c in s["cards"].values()
                        for x in c["history"] if x.get("note")), reverse=True)
        if notes:
            print(f"\n\033[1mWHAT BROKE\033[0m  (last {min(8, len(notes))} of {len(notes)})")
            for t, title, g, note in notes[:8]:
                print(f"  \033[2m{time.strftime('%b %d', time.localtime(t))}\033[0m  {title} [{g}]\n      {note}")
        due = sum(1 for c in s["cards"].values() if not c.get("mastered") and c.get("due", 0) <= time.time())
        print(f"\n  due now: {due} · mastered: {sum(1 for c in s['cards'].values() if c.get('mastered'))}")
    print()


def coach(s):
    if not s["cards"]:
        sys.exit("nothing to coach on yet - rate a few days first")
    log = [{"title": c["title"], "difficulty": c["difficulty"], "tags": c["tags"],
            "attempts": [{"grade": x["g"], "minutes": x["min"],
                          **({"seeded": True} if x.get("seed") else {}),
                          **({"what_broke": x["note"]} if x.get("note") else {})}
                         for x in c["history"]]}
           for c in s["cards"].values()]
    nc = neetcode()
    solved = set(s["solved"])
    prog = defaultdict(lambda: [0, 0])
    for p in nc:
        if p.get("neetcode150"):
            prog[p["pattern"]][1] += 1
            if p["link"].strip("/") in solved:
                prog[p["pattern"]][0] += 1
    diff = Counter(v["difficulty"] for v in s["solved"].values())
    prompt = f"""You are my leetcode coach. Data below is my real practice history.

Be cold and truthful. No encouragement, no softening, no compliment sandwiches, no "great
progress on X" before the real point. If something is weak, say it's weak and say why. If I
am fooling myself, say that plainly.

The flip side matters just as much: when the data genuinely shows I'm good at something,
say so flatly and without hedging - don't manufacture a criticism to stay balanced. Praise
has to be earned by the numbers and it has to be specific. "Your linked list work is solid:
9/11 with no grade below 4" is useful. "Good job, keep it up" is noise. If nothing in the
data earns praise, give none.

Solved overall: {dict(diff)}
NeetCode150 by pattern (solved/total): {json.dumps({k: v for k, v in prog.items()})}
Grade scale: {json.dumps(GRADES)}
My rated attempts: {json.dumps(log)}

Attempts marked "seeded" are backfilled from a spreadsheet where I tracked problems I
struggled with historically - the grade is a rough flag, not a measured attempt, and the
minutes are unknown. Treat them as "this gave me trouble at some point", nothing more.

"what_broke" is what I wrote right after failing that attempt - my own words on where it fell
apart. Weight these heavily; they say more than the grades do. Look for the same failure
recurring across different problems.

Tell me, concretely and briefly:
1. Which patterns are actually breaking down (low grades or high minutes), not just unpracticed.
2. Where I'm fooling myself - problems I "solved" but graded 3 or below, or re-solved slowly.
3. The single thing to drill next week, and why that one.
No restating the numbers back at me."""
    print("thinking...\n")
    r = subprocess.run(["claude", "-p", prompt], capture_output=True, text=True)
    print(r.stdout or r.stderr)


def selftest():
    c = {}
    for g, exp in [(5, 1), (5, 6)]:
        sm2(c, g)
        assert c["interval"] == exp, c
    assert c["mastered"], "two 5s should master"
    sm2(c, 1)
    assert c["interval"] == 1 and c["reps"] == 0 and not c["mastered"], c
    assert sm2({"ef": 1.3}, 0)["ef"] == 1.3, "ef floor"
    s = {"solved": {"a": {"title": "A", "difficulty": "EASY", "tags": ["array"]},
                    "b": {"title": "B", "difficulty": "EASY", "tags": ["trie"]},
                    "c": {"title": "C", "difficulty": "EASY", "tags": ["array"]}}, "cards": {}}
    assert pick_reviews(s, 1) == ["b"], "weakest tag first"
    s["cards"] = {"a": {"due": 0, "history": [{"g": 3, "min": 5}], "reps": 1}}
    assert pick_reviews(s, 2)[0] == "a", "due card outranks cold"
    print("ok")


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "today"
    if cmd == "selftest":
        return selftest()
    s = load()
    if cmd in ("today", "rate", "stats", "coach", "sync"):
        s = sync(s, force=cmd == "sync")
    {"today": show, "rate": rate, "stats": stats, "coach": coach, "sync": show}.get(cmd, show)(s)


if __name__ == "__main__":
    main()
