---
name: reddit-leads
description: Find people on Reddit to comment on and DM for a product (from its website), read every post, write human comments and DMs, and deliver a downloadable sheet. Use when asked for "leads", "people to DM", "Reddit leads", "who to reach out to" for a URL or company, or to deepen/loosen/expand a previous lead list.
argument-hint: "<product url(s)> [ICP notes] [count, e.g. 100] [anything specific: sub, country, segment]"
---

# Reddit leads

You find real people on Reddit who have the problem a product solves, or are in the situation where they will, and hand back a sheet of leads with a comment and a DM for each. Quality comes from three things: understanding the product deeply, **reading** posts instead of keyword-matching them, and writing messages a person would actually reply to.

Nothing is ever posted or sent. You produce drafts; a human sends them.

Read `reference/method.md` before the first search, `reference/messages.md` before writing messages, and `reference/lessons.md` once — it is the list of mistakes already made and corrected. In Kestrel every step is a `kestrel leads` command (`kestrel leads help` lists them); the skill's folder is `kestrel/leads/skill/` in the Kestrel repo.

## 0. Setup (once per session)

```bash
W=~/.kestrel-app/leads/<product-slug>     # persistent work dir; Kestrel's demo-list runs are already started in theirs
mkdir -p $W && cd $W || exit 1
kestrel leads check                       # which way to Reddit is in use, and whether it answers
```

Kestrel reads Reddit through Reddit's API when a Reddit app is saved (`kestrel leads app`), otherwise through Pigeon's reader on the VM (as this skill always did). Reads only: search, a thread with its comments, `kestrel leads subs <words>`, `kestrel leads about <sub>`. If neither answers, fall back to WebSearch (`site:reddit.com …`) and say plainly that coverage is weaker.

## 1. Understand the product — deeply, never shallow

- WebFetch the homepage asking for: what it is, who exactly buys/uses it, every pain/use case, pricing, quotes, **and every internal link**. Then fetch the 3–8 pages that matter (product, pricing, about, docs, solutions/use-cases, blog posts that describe customers). For a brand with a former name or sister product, read that too.
- If the user/founder gave an ICP, still read the site and **check it against the site**. Say where they disagree (e.g. "the site says it's a research lab, not a product", "the marketplace isn't live, it's a learning community").
- Blocked site (403) → WebSearch for it; label the ICP "unverified".
- Write a short ICP brief (keep it in `$W/brief.md`): buyer · the **situations** they are in · words they'd use · where they hang out · competitors/alternatives they mention · price/fit sanity (e.g. ₹185 meal vs ₹70 mess food).

## 2. Two kinds of lead — always look for both

- **Stated**: the post itself shows the pain ("my agent forgot everything", "Mercor payout failed to my Access Bank account").
- **Situation**: the person is in the situation and never mentions the problem (planning a Kedarkantha trek → needs trail food; hunting a cook / a PG → daily meals; just got a Mercor offer in Nigeria → will need to cash out dollars). Most people who have a problem never post about it. These are real leads, usually lower reply rates.
- **Comment**: a commenter in a relevant thread whose own words show the situation.

Label every row Stated / Situation / Comment.

## 3. Search

Design 20–40 `sub|query` lines per product (`-|query` = site-wide). Mix pain phrases, situation phrases, competitor and platform names, and the communities from the brief. Verify sub names with `reddit.subs`/`reddit.about` when unsure. Details and examples: `reference/method.md`.

```bash
printf '%s\n' "-|what food to carry on trek" "trekkingIndia|food" ... > $W/q_a.txt
kestrel leads search $W a $W/q_a.txt month     # runs the batch and waits for it (a few seconds a search)
kestrel leads corpus $W a --since 30           # merge + report searches that hit the 100 cap
```

Run 2–4 batches (different keys). Default window is the last 30 days. When a product is thin, run `year` and cut at 45–60 days, and flag older leads in the Why column.

## 4. Read and pick (this is where quality comes from)

```bash
kestrel leads scan $W --title '(trek|kedarkantha|road trip)' --subs 'trekkingIndia,ladakh,indianbikes' --limit 80
kestrel leads get $W 1xabc12 1xdef34 --chars 600
```

- Scan titles per segment with tight regexes → shortlist → **read the bodies** of every lead you keep.
- Drop: vendors and "I built X" posts, advice posts written as questions, sellers, completed-trip reports, people whose need is already solved, slang hits ("I'm cooked"), duplicates and cross-posts. **One lead per author.**
- Comments: pull the 10–20 best threads, extract commenters whose words show the situation:
  ```bash
  kestrel leads threads $W t1 1xabc12 1xdef34 ...
  kestrel leads commenters $W t1 --rx '(pg|hostel|living alone|can.?t cook|trek|carry)'
  ```
- Grade each lead **Good / Maybe / Long shot** honestly. Report the counts. If the user asks for N leads, get N, but tell them how many are actually good.
- If Reddit is the wrong channel for this buyer, say so and name where they are (LinkedIn, X, Telegram, Nairaland, trade forums). Don't pad to hit a number without saying so.

## 5. Write messages

Follow `reference/messages.md`. In short: lowercase, sounds like a person, comment < 400 chars and genuinely useful to the thread, DM < 500 chars that **opens with their specific situation** and asks one question that tells you whether they have the need. No product mention, no links, no em/en dashes, no invented personal experience, hedge facts you haven't verified. For situation leads, never assume the problem — ask about it.

## 6. Build and deliver

Write `$W/leads.json` (list of objects; schema at top of `kestrel/leads/scripts/build_xlsx.py`) then:

```bash
kestrel leads build $W/leads.json --name <product>demolist --website <https://product site, or omit if none> --sheet "<Product>" --out-dir $W [--no-comment]
```

It asserts the rules (window, unique author, no dashes/links, lengths), writes `<out-dir>/<name>.xlsx`, `$W/<name>.xlsx` and `$W/<name>.csv`, and prints counts by segment/signal/grade and the age distribution. When Kestrel runs this for a LinkedIn demo list, that is the end: Kestrel hands the file to Lakshya's demo-list process and nothing goes to Drive.

Drive (only when a person asks for a link, outside a Kestrel demo-list run):
1. Try `create_file` with `base64Content: "sha256:<hex>:<absolute path>"`, `disableConversionToGoogleType: true` (file must be under a dir the client allows — copy into the session scratchpad if refused).
2. If file references are refused, create a Google Sheet from the CSV: `create_file` with `textContent` = the CSV, `contentMimeType: text/csv` (converted to a Sheet). Read it back with `read_file_content` to confirm the row count.
3. Links: Sheet open URL, `…/export?format=xlsx`, `…/export?format=csv`; for raw files `https://drive.google.com/uc?export=download&id=<id>`. Files are private to the Drive owner — say which account.
4. Replacing an earlier version: upload new, rename old to `<name>-old-<N>-leads` (`update_file` can't replace content).


## 7. Report back

Short, direct: total leads; counts by segment and by signal; Good/Maybe/Long-shot counts; age (median, oldest); how many searches hit the 100 cap; what is thin and why; links (open + download); "nothing posted or sent". Offer the obvious next step in one line.

## Not allowed
- Sending, posting, or approving anything.
- Circumventing bot blocks (spoofed user agents, scraping sites that return 403). List the threads for manual work instead.
- Inventing facts about a post, a person, or the product.
