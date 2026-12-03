# Method: search → read → pick

## The mental model

You are not collecting posts that contain keywords. You are finding **people** who, if you messaged them today, would plausibly say "yes, that's my problem". Every lead must survive the question: *"Reading this post, would I bet this person has the need right now?"*

Grades:
- **Good** — stated the problem, or is unmistakably in the situation with a near-term need (solo trekker leaving in 3 weeks; Nigerian whose Mercor payout just failed; founder asking which memory layer to use).
- **Maybe** — in the right situation, need plausible but not visible (family trip planner; PG hunter; someone choosing a trek operator who will likely provide food).
- **Long shot** — adjacent (fitness post for a meal brand; cook-seeker for a ready-meal brand; advice-giver in a relevant thread).

When asked for a number, hit it, but say how many are Good. Users would rather hear "26 good, 35 maybe, 39 long shots" than get 100 presented as equal.

## Building the ICP into searches

From the site brief, write down three lists:
1. **Pain phrases** — how a sufferer would title a post: "agent forgets context between sessions", "Meta ROAS doesn't match Shopify", "Mercor payout failed", "PG food is terrible", "11-hour gap between meals too lazy to cook".
2. **Situation phrases** — what people post while *in* the situation without naming the pain: "planning Kedarkantha in December", "looking for a cook in Sector 57", "moving to Hyderabad for work, need a PG", "got a Mercor offer", "first solo trek", "building a personal assistant agent".
3. **Names** — competitors, platforms, tools, places: Vyapar/Khatabook/Tally; Raenest/Grey/Payoneer/Deel/Upwork; mem0/zep/letta; Strata/vLLM/llama.cpp; Triple Whale/Hyros/Northbeam; Kedarkantha/Kuari/Brahmatal.

Then communities: the obvious subs (r/SaaS, r/slp, r/trekkingIndia, r/LocalLLaMA, r/AI_Agents, r/LLMDevs), the *city* subs for consumer products (r/gurgaon, r/bangalore, r/hyderabad, r/kolkata, r/pune, r/mumbai, r/delhi, r/kota), the country subs (r/Nigeria, r/Algeriawork, r/TunisiaTech, r/PakistaniTech), platform subs (r/mercor_ai, r/Upwork, r/stripe, r/payoneer), and the role subs (r/Accounting, r/LawFirm, r/estimators, r/Veterinary).

Query file format, one per line: `sub|query` or `-|query` for site-wide. 20–40 lines a batch. Site-wide queries with short generic words bring junk from random subs (r/UFOs, dating, horror) — prefer sub-scoped queries or long specific phrases. Search returns at most 100 posts per query; `kestrel leads corpus` reports which queries were capped (there are more posts than you saw).

## Reading

1. **Title scan per segment.** `kestrel leads scan` with a tight title regex and a sub list. Read ~50–120 titles. Exclude obvious junk with `--exclude`.
2. **Shortlist** ~1.5× the leads you need.
3. **Body read.** `kestrel leads get` the shortlist (500–700 chars each). This is where half the shortlist dies: the "question" is actually a vendor's pitch, the person already solved it, the trip already happened, the poster is the founder of a competitor, the post is a duplicate of one you have.
4. **Comments.** For the 10–20 best threads, pull comments (`kestrel leads threads`) and run `kestrel leads commenters` with a situation regex. Keep commenters whose *own* words show the situation ("I live in a PG and…", "when I do treks independently…", "I've been using Grey for 2 years, $3k/month…"). Skip pure advice-givers unless their advice reveals their situation.
5. **De-dupe.** One lead per author across posts and comments. Cross-posts (same title in 3 subs) count once.

## When it's thin

Try, in order:
- Different vocabulary (the buyer's words, not the product's words).
- The situation angle instead of the pain angle.
- Adjacent people with the same underlying problem (Nigerian business receiving USDT → Nigerians paid in dollars by Mercor/Upwork/Deel → Africans/Pakistanis off-ramping freelance earnings).
- `--t year` with a 45–60 day cut; flag older leads.
- Then stop and say Reddit is the wrong channel, naming the right one.

Loosening an ICP (when the user asks): stay in "the same kind of people", widen geography or role, and write DMs that **qualify** ("how do you usually get dollars into naira?") instead of assuming the problem.

## Worked examples (what good looked like)

- **Stashbase (agent sandboxing):** r/ClaudeCode posts — "opus wiped my ~/Library", "Claude read my .env through compaction", "how to keep the gh token away from the agent on a VPS". 10 leads, all stated.
- **llocus (inference speed):** r/LocalLLaMA — "3080 sits idle next to two Radeon VIIs", "very slow prefill on a 9060 XT", "what would you require before calling an inference change quality-neutral?". People tuning engines for speed on their own hardware.
- **DriveMetaData (attribution):** r/FacebookAds/r/shopify — CAPI-only sales missing from Ads Manager, Shopify vs GA4 flip, agency reconciling Google Ads vs Shopify monthly. Dropped 6 posts that were advice disguised as questions.
- **ElyanaAI (cross-session memory):** r/AI_Agents, r/LLMDevs, r/LocalLLaMA, r/SillyTavernAI — "which project has the best memory for an AI companion", "Pydantic AI agent: separate memory extractor?", "personal assistant that remembers relationships". Excluded ~15 memory-vendor posts.
- **MustardXBot (Naira off-ramp):** Nigeria leads came from r/mercor_ai, r/Nigeria, r/payoneer, r/stripe — "Mercor payout failed to my Access Bank account", "Do NOT use Grey.co", "can GTBank receive Mercor via Stripe?".
- **Indic Roots (freeze-dried Indian meals):** 100 leads, 70 situation-only: trek planners (r/trekkingIndia), bike tourers (r/indianbikes), cook seekers and PG hunters (city subs), Kota hostel students, delivery-fatigued posters. ~26 good.
- **Honest misses:** Iroh Labs (data-licensing for law/accounting firms), Partnershipintel (newsletter-ad buyers), Praaxa (German vets), MustardXBot businesses — Reddit had almost none; said so and named the right channel.
