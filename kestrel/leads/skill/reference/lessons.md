# Lessons (corrections already made — don't repeat them)

- **"Are they actually a perfect fit?"** A keyword match is not a fit. I once tagged 23 as perfect; after re-reading, 11 were. Read every body before calling it a lead.
- **Go deep on the website, even when an ICP is given.** Sites changed the ICP several times: Kalaris is a research lab, DIM is a learning community not a tool marketplace, Aquin's Aleph is "under development", Elyana's site mentions healthcare only as a research category, Praaxa is veterinary software (not Iroh).
- **Not everyone who has the problem talks about it.** Include situation leads, and label them.
- **Keep messages very human.** Specific, short, a real question. No pitch.
- **Advice posts disguised as questions** ("meta reports 122 ATC, shopify shows 52: how do you check?" followed by the answer) are content marketing. Drop them.
- **Vendors posing as askers**: "I'm building a memory startup, do you need memory?", Hindsight/Entelligence/Zenod write-ups, competitor founders (Tejas posting about Radar Lab for Partnershipintel, tomerlrn building a newsletter marketplace). Drop, or note as competitor intel.
- **Slang noise**: "cooked" (r/TwentiesIndia, r/IndianTeenagers) matches "cook". Exclude it.
- **Completed trips / solved problems** aren't leads (trip reports, "Update: I found a way").
- **Truncated usernames**: never print authors with a width cap and then reuse them. Resolve full names from the data (`kestrel leads get` prints full names).
- **One lead per author.** Same person cross-posting to 3 subs = one lead.
- **The 100 cap**: report which searches hit it; there is more out there.
- **Thin channels are a finding.** Iroh (law/accounting firms licensing data), Partnershipintel (newsletter-ad buyers), Praaxa (German vets), Nigerian businesses on USDT: Reddit had little. Say so and name LinkedIn / X / Telegram / Nairaland / trade associations.
- **Nairaland and other sites that 403 bots**: don't spoof a browser. Give thread links for manual work.
- **Drive**: file references (`sha256:<hex>:<path>`) work when the file sits in the *session scratchpad* (copy it there first); a Desktop path gets refused. `update_file` can't replace content — upload new and rename the old. File references can be refused; fall back to CSV `textContent` → Google Sheet, then read it back to verify rows.
- **The session scratchpad gets wiped** between days. Keep work in `~/.reddit-leads/<slug>/`, never inside a git repo (I once wrote query files into the Pigeon repo root by accident when a `cd` failed — always `cd dir || exit 1`).
- **Ages matter.** Report median age and oldest. Time-bound needs (cook hunt, PG hunt, trip that already happened) decay fast; trek planners months out are durable.
- **Answer "how many are actually good?" before being asked.** Give Good/Maybe/Long-shot counts in the report.

- **Too-perfect writing reads as written by someone (Indic Roots founder, 27 Nov 2026).** Hyphenated "ready-to-eat", clean grammar and balanced option lists gave it away. Write the way people type, vary the wording ("packaged food", "ready to make"), and ask about their real worry (Indian food / ghar ka khana abroad, not "what will I eat there"). See messages.md, "Don't write too perfect".
