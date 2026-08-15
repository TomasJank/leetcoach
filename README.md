# leetcoach

A daily LeetCode review scheduler that reads your actual solved problems instead of making
you type them in.

Every spaced-repetition tool for LeetCode makes you add each problem by hand. If you've
already solved a few hundred, that's the reason you never start. leetcoach pulls your solved
set straight from your account, so day one already knows everything you've done.

Each day it gives you **3 reviews + 4 new problems**:

- **Reviews** are problems you've already solved, scheduled by SM-2 (the SuperMemo 2 algorithm
  Anki uses). Before you've rated anything, it picks from your thinnest topics.
- **New** ones come from NeetCode 150, weighted toward the patterns you've covered least, then
  fall back to weak-tag picks across all of LeetCode once the list runs out.

Day one, on an account with 186 solved and nothing rated yet:

```
$ python3 coach.py

TODAY — 2026-08-14   186 solved · 0 rated

REVIEW
  1. [MEDI] Evaluate Division
      never reviewed · thin tag: shortest-path (1 solved)
      https://leetcode.com/problems/evaluate-division/
  2. [MEDI] Maximum Sum Circular Subarray
      never reviewed · thin tag: queue (1 solved)
      https://leetcode.com/problems/maximum-sum-circular-subarray/
  3. [MEDI] Course Schedule
      never reviewed · thin tag: topological-sort (2 solved)
      https://leetcode.com/problems/course-schedule/

NEW
  4. [MEDI] Min Cost to Connect All Points
      neetcode · Advanced Graphs (0/6)
      https://leetcode.com/problems/min-cost-to-connect-all-points/
  5. [MEDI] Best Time to Buy And Sell Stock With Cooldown
      neetcode · 2-D Dynamic Programming (1/11)
      https://leetcode.com/problems/best-time-to-buy-and-sell-stock-with-cooldown/
  6. [MEDI] Longest Common Subsequence
      neetcode · 2-D Dynamic Programming (1/11)
      https://leetcode.com/problems/longest-common-subsequence/
  7. [HARD] Distinct Subsequences
      neetcode · 2-D Dynamic Programming (1/11)
      https://leetcode.com/problems/distinct-subsequences/

  rate them with:  python3 coach.py rate
```

Solve them, then log how it went:

```
$ python3 coach.py rate

  0=zero clue  1=didn't solve, vaguely recalled  2=didn't solve, had the right idea
  3=solved, significant effort  4=solved, felt tricky  5=solved smoothly
  (blank = skip)

1. Evaluate Division [MEDIUM]
   grade 0-5 > 2
   minutes    > 35
   what broke? > built the graph fine, couldn't carry the product along the path
   → next in 1d

2. Maximum Sum Circular Subarray [MEDIUM]
   grade 0-5 > 5
   minutes    > 9
   → next in 6d
```

`stats` shows where you actually stand:

```
SOLVED  186   easy 73 · med 113 · hard 0

NEETCODE 150  78/150  (52%)   ~18 days left at 4/day

  Advanced Graphs           0/6   ··················   0%
  2-D Dynamic Programming   1/11  █·················   9%
  Bit Manipulation          1/7   ██················  14%
  Sliding Window            2/6   ██████············  33%
  ...
  Stack                     6/7   ███████████████···  86%
  Arrays & Hashing          8/9   ████████████████··  89%
```

## Setup

Needs Python 3.9+. No dependencies, no install step.

```
git clone https://github.com/TomasJank/leetcoach && cd leetcoach
cp .env.example .env
```

Put your LeetCode username in `.env`, plus your session cookie: log in to leetcode.com, then
DevTools → Application → Cookies → `leetcode.com` → copy the value of `LEETCODE_SESSION`.

```
chmod 600 .env
python3 coach.py
```

The cookie is how the API knows which problems are yours. It stays in `.env`, which is
gitignored, and is only ever sent to leetcode.com. It expires every few weeks — when a sync
returns 0 solved problems, the script tells you to refresh it rather than silently showing
you an empty list.

Optional alias:

```
alias lc='python3 ~/path/to/leetcoach/coach.py'
```

## Commands

```
coach.py          today's picks (same list all day, re-running won't reshuffle)
coach.py rate     log how each one went
coach.py stats    pattern coverage, weakest tags, what's been breaking
coach.py coach    a written read on your history, via the claude CLI
coach.py sync     force a re-sync (cached 6h otherwise)
```

## Rating

```
0 zero clue                          3 solved, significant effort
1 didn't solve, vaguely recalled     4 solved, felt tricky
2 didn't solve, had the right idea   5 solved smoothly
```

Grade >=3 grows the interval (1 day, then 6, then multiplying by an ease factor), <=2 sends it
back to tomorrow. Two 5s in a row retires the problem so Two Sum stops eating a slot.

Be honest about 3 vs 5. Inflate your grades and you retire things you don't know, and this
turns into a random problem generator.

Grade 3 or lower also asks **what broke?** — one line on where it fell apart. Next time that
problem comes around you'll see your old note, but only *after* you've graded the new attempt,
so it can't work as a hint. Those notes are what make `coach` useful: grades tell you something
was hard, notes tell you it was the same failure three times.

## coach

`coach.py coach` sends your rating history to [Claude Code](https://claude.com/claude-code)
(`claude -p`) and asks which patterns are actually breaking down, where you're fooling
yourself, and the one thing to drill next. Skip this command if you don't have the CLI — the
rest works without it.

Give it a week or so of real ratings first. Run it on three data points and it will
confidently make things up.

## Tuning

Constants at the top of `coach.py`:

```python
N_REVIEW, N_NEW = 3, 4                              # problems per day
NEW_MIX = ["MEDIUM", "MEDIUM", "MEDIUM", "HARD"]    # difficulty of the new ones
NOTE_BELOW = 3                                      # ask "what broke?" at or below this
CORE_TAGS = {...}                                   # tags worth scoring weakness on
```

`CORE_TAGS` exists because LeetCode tags problems with things like `newtons-method` and
`bubble-sort`. Scoring weakness across all tags just surfaces trivia — you get told to go
practice Newton's method.

## Files

`state.json` is everything: your synced solved set, your cards, today's picks. It's gitignored,
it never leaves your machine, and deleting it loses your rating history (the solved set
re-syncs for free). `neetcode.json` is a cached copy of
[NeetCode's problem list](https://github.com/neetcode-gh/leetcode); delete it to refresh.

## Notes

LeetCode has no official API. This uses the same GraphQL endpoint the website itself calls,
read-only, against your own account, from your own machine. Nothing is uploaded anywhere.
Being an unofficial endpoint, it can change without warning.

MIT.
