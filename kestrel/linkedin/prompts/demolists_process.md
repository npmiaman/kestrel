# Reddit demo lists: how to build them

Use this when Lakshya sends a Reddit lead list (`<brand>demolist.xlsx`) for a Pigeon prospect, usually with the brand's website and sometimes an ICP description. The job is to turn the raw list into a clean, ranked demo list he can send to the brand or work from himself.

He finds the threads and leads himself. Don't go looking for new leads. Judge, cut, rewrite and format what he sends.

---

## 1. What comes in

A source `.xlsx` with roughly these columns:

`#` · `Company website` · `Segment` · `Grade` · `Signal` · `Reddit user` · `Link` · `Posted` · `Why reach out` · `Step 1: Comment` · `DM to send`

- `Why reach out` starts with `r/<sub>, <N> comments.`, then the post title, then a summary, then analyst notes ("Older post…", "Softer fit…", "Unconfirmed whether…").
- `Link` is a hyperlink. Keep the real target (`cell.hyperlink.target`).
- `Grade` (Good / Maybe / Long shot) is a hint, not a verdict. Re-judge every row.

Alongside it, he sends:
- a website URL for each brand;
- sometimes ICP text, a LinkedIn "about" paste, or client feedback on an earlier list.

## 2. Steps

### Step 1: Set up
- Copy each upload into its own working folder, e.g. `work/<batch>/x/`, and never edit the original.
- Run Python with `-I` on anything that reads those files.

### Step 2: Read the brand's site before judging anything
Fetch the website and note:
- what they actually sell, with product names and prices;
- who it's for;
- where they ship (India only? US only?);
- what's sold out;
- any current sale or offer, which can give the DM a natural reason.

If the site can't be fetched, use the description he pasted and say so in the verdict. Never guess the product from the brand name.

### Step 3: Read every row
Dump the sheet and read all of it. Judge each lead on four questions:
1. **Product fit.** Would this person actually buy what this brand sells? Not just something in the same category. A frying pan request doesn't fit a brand that only sells a kadhai, and a 304-steel hunter doesn't fit a brand whose boxes are 204 grade.
2. **ICP fit.** If he gave an ICP, apply it strictly. For example, "comfortable craft-led everyday and work wear" rules out wedding and festive outfits, even from great shoppers.
3. **Can they buy?** Check shipping region, sold-out stock, offline-only shoppers and budgets far below the price range.
4. **Timing.** Is the moment still live? Flag exam dates, sales ending and trips that are this week.

### Step 4: Drop rules (always apply)
- **Off-product or off-ICP.** Drop it, even if the person is a great shopper.
- **Likely minors.** Drop school students, JEE/NEET aspirants, anyone saying they're under 18, and "teen" posts.
- **Wrong geography** when the brand can't ship there. If the location isn't stated, keep the lead but flag it.
- **Medical leads that turn the pitch into a health claim.** Examples: iron deficiency for a snack, "which doctor should I see", a diabetes sub for a sweetener. Drop them.
- **Disordered-eating signals.** Drop anyone mentioning "relapses" around food, binge or restrict language, and so on.
- **Pregnancy and postpartum leads.** Leave them out by default and mention in the verdict that they exist.
- **Duplicates of earlier delivered lists** (see Step 7).

### Step 5: Rank and cut
- Order the leads strongest first: a stated need for exactly this product, then a clear adjacent need, then softer leads.
- **Size:**
  - The default is the **best 15** per list. If there are fewer good fits, keep fewer and say why.
  - If he asks for "perfect fits only", give fewer and be honest about which ones are truly perfect.
  - Pilot clients that need volume (e.g. Indic Roots) keep every fit.
- **Mix:** if the top 15 is all one product line or one type of lead, swap in the best of the others so the brand sees its range covered (e.g. chain cleaning plus microfiber plus car care).

### Step 6: Write the four text fields for each kept lead
See section 3.

### Step 7: Overlap check
- Compare the new list against every previously delivered list, matching on Reddit user and post ID.
- **Same person, same client:** drop the new one.
- **Same person on a competing brand's list** (ghee vs ghee, womenswear vs womenswear): drop it from one list, or say "pick one client".
- **Same person on a non-competing brand's list:** keep the lead and flag it in the Why text ("Also on the X list for a different post").
- Flag any thread that looks like the brand's own founder posting (e.g. "Building a millet brand, roast my idea").

### Step 8: Build the file
Use the script in section 6. Name the output `<Brand> Demo List.xlsx`.

### Step 9: Verify
- Open the built file and check the row count, that links click through, and that no analyst notes leaked into the situation text.
- Check that the DMs alternate their openings and that none of them pitches the product.

### Step 10: Send the file and write the verdict
See section 5.

## 3. Writing rules

### Situation (first paragraph of "Why reach out")
- One or two plain sentences on what the person said, then the comment count: `… (13 comments)`.
- For comment leads, start with `In a comment:`, or `In a comment in the <topic> thread:` when that adds context.
- Strip every analyst note. Remove "Older post", "Softer fit", "Exactly the X buyer", "Unconfirmed whether", "Age not stated", stray title fragments and the like.
- Leave out health detail that isn't needed to understand the lead. Drop conditions, diagnoses, race and religion. Keep only what the product actually relates to.

### Why (second paragraph)
- Format: `Why <Brand>: <reason>`.
- Write a lowercase sentence fragment that says why this person, for this product. Name the specific product and price where it helps, e.g. "Purova Classic is ₹549 for 80 serves."
- Put caveats here: shipping, sold out, budget below range, location unknown, "check X before messaging", overlap notes.

### Step 1: Comment on their post
- Sound like a normal person replying: genuinely useful advice, one to three short sentences.
- **Never** mention or hint at the brand. No links, no "DM me".
- No medical advice on health posts. Be supportive and stop there.
- Ending with a light question is fine.

### Step 2: DM to start a conversation
- About **their** post, then one simple, curious question. No pitch, no brand name, no offer.
- Pattern: `hey saw ur post about <their thing>. <simple question>?`
- Ask about their situation, not about our product. Good: "did u find one yet", "what are u using right now", "how r u managing indian food there".
- For research-only clients (e.g. a pre-launch brand), ask about their experience only.

### Tone (client feedback, applies everywhere)
- **People don't write perfect English.** Use lowercase, loose grammar and the odd "u", "ur", "ppl", "lol".
- **No hyphens in comments or DMs.** Write "ready to eat", not "ready-to-eat". Vary the wording as real people do: "packaged meals", "ready to eat stuff", "instant stuff".
- **Don't over-slang either.** If every line uses "u r ppl" it reads like one template, so alternate between rows: some use full words, some use slang.
- **Vary the openings.** Use "hey", "hi", "hey saw…", or just start mid-sentence. Never use the same polished "Hey! Saw your post" on every row.
- **Ask what the person would actually worry about.** Example from Indic Roots feedback: students moving abroad don't worry about "what will I eat the first 2 weeks". They worry about finding Indian food and ghar ka khana. Ask "where can u get indian food there", not "what did u eat when u landed".

## 4. Output file format

One sheet, named after the brand. Columns and widths:

| Column | Width |
|---|---|
| # | 5 |
| Segment | 20 |
| Reddit user | 22 |
| Link | 36 |
| Posted | 9 |
| Why reach out | 62 |
| Step 1: Comment on their post | 50 |
| Step 2: DM to start a conversation | 50 |

There is no Signal column; he asked for it to be removed.

**Styling**
- Font: Arial 10, black.
- Header: bold, fill `F3F3F3`, height 30.
- Borders: thin `D9D9D9` on every cell.
- Links: colour `1155CC`, underlined, with a real hyperlink.
- All cells: wrap text, align top. The `#` column is centred.
- Freeze panes at A2.
- Row height: max lines × 12.75 + 6, where lines ≈ len / (width × 1.3), summed per paragraph.

**File name:** `<Brand> Demo List.xlsx`, e.g. `Purova Demo List.xlsx`. If you rebuild a list, keep the same name and say it replaces the earlier one.

## 5. The verdict reply

Keep it short, with one block per list:
- **How good is the list?** Say how many you kept out of how many, and which leads are strongest.
- **Caveats** he must act on:
  - shipping limits;
  - sold-out stock;
  - things to confirm with the brand, e.g. "check the steel grade";
  - time-sensitive leads.
- **What you dropped and why**, in one line per reason.
- **Overlaps**, with the earlier list's name.

When a site fact drives a decision (price, shipping, sold out), quote it from the site.

If he asks "does it fit this ICP", answer honestly ("No, only 6 of 15 fit"). Then rebuild the list to the ICP without asking him first.

He doesn't want to be asked to choose. Make the call. If two versions are both worth having, deliver both and say which to use.

## 6. Scripts

### `build_list.py`
It formats a spec you've written into the styled sheet. You write the situation text yourself in the spec, so no regex cleanup is needed.

Spec format (`spec.json`):

```json
{
  "brand": "Purova",
  "source": "work/purova/x/purovademolist.xlsx",
  "out": "out/Purova Demo List.xlsx",
  "rows": [
    {"n": "4",
     "situation": "Wants monk fruit for their two cups of tea but couldn't find it on Blinkit or Instamart.",
     "reason": "Purova Classic is monk fruit made for chai, with COD above ₹400.",
     "comment": "monk fruit is mostly on amazon and brand sites, quick commerce rarely has it",
     "dm": "hey saw ur post about cutting sugar from ur tea. did u end up finding monk fruit anywhere?"}
  ]
}
```

`n` is the row's `#` in the source file. Rows go into the output in the order listed, so put them strongest first.

```python
#!/usr/bin/env python3
"""python3 -I build_list.py spec.json"""
import json, math, re, sys
import openpyxl
from openpyxl.styles import Font, PatternFill, Border, Side, Alignment

spec = json.load(open(sys.argv[1]))
src = openpyxl.load_workbook(spec['source']).active
hdr = [c.value for c in src[1]]
by = {}
for r in src.iter_rows(min_row=2):
    if r[0].value is None:
        continue
    d = dict(zip(hdr, [c.value for c in r]))
    lc = r[hdr.index('Link')]
    d['_link'] = lc.hyperlink.target if lc.hyperlink else d['Link']
    by[str(d['#'])] = d

ns = [str(x['n']) for x in spec['rows']]
missing = set(ns) - set(by)
assert not missing, f'rows not in source: {missing}'
print(spec['brand'], 'kept', len(ns), 'of', len(by), '| dropped', sorted(set(by) - set(ns), key=int))

heads = ['#', 'Segment', 'Reddit user', 'Link', 'Posted', 'Why reach out',
         'Step 1: Comment on their post', 'Step 2: DM to start a conversation']
widths = [5, 20, 22, 36, 9, 62, 50, 50]
grey = Side(style='thin', color='D9D9D9')
B = Border(left=grey, right=grey, top=grey, bottom=grey)

def lines(t, w):
    ch = max(1, int(w * 1.3))
    return sum(max(1, math.ceil(len(p) / ch)) for p in str(t or '').split('\n'))

wb = openpyxl.Workbook()
ws = wb.active
ws.title = spec['brand'][:31]
for i, (h, w) in enumerate(zip(heads, widths), 1):
    c = ws.cell(1, i, h)
    c.font = Font(name='Arial', size=10, bold=True)
    c.fill = PatternFill('solid', fgColor='F3F3F3')
    c.border = B
    c.alignment = Alignment(horizontal='left', vertical='center', wrap_text=True)
    ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = w
ws.row_dimensions[1].height = 30

for i, row in enumerate(spec['rows'], 2):
    d = by[str(row['n'])]
    m = re.match(r'r/\w+, (\d+) comments?\.', d['Why reach out'] or '')
    nc = int(m.group(1)) if m else 0
    why = (f"{row['situation']} ({nc} comment{'' if nc == 1 else 's'})"
           f"\n\nWhy {spec['brand']}: {row['reason']}")
    vals = [i - 1, d['Segment'], d['Reddit user'], d['_link'], d['Posted'], why, row['comment'], row['dm']]
    for j, v in enumerate(vals, 1):
        c = ws.cell(i, j, v)
        link = j == 4
        c.font = Font(name='Arial', size=10, color='1155CC' if link else '000000',
                      underline='single' if link else None)
        c.border = B
        c.alignment = Alignment(horizontal='center' if j == 1 else 'left', vertical='top', wrap_text=True)
        if link:
            c.hyperlink = v
    ws.row_dimensions[i].height = max(lines(v, w) for v, w in zip(vals, widths)) * 12.75 + 6

ws.freeze_panes = 'A2'
wb.save(spec['out'])
print('saved', spec['out'])
```

### `overlap.py`
It checks a new source list against everything already delivered.

```python
#!/usr/bin/env python3
"""python3 -I overlap.py new_source.xlsx delivered_dir/"""
import glob, re, sys, collections
import openpyxl

def rows(path):
    ws = openpyxl.load_workbook(path).active
    h = [c.value for c in ws[1]]
    if 'Link' not in h or 'Reddit user' not in h:
        return
    li, ui = h.index('Link'), h.index('Reddit user')
    for r in ws.iter_rows(min_row=2):
        c = r[li]
        t = str((c.hyperlink.target if c.hyperlink else c.value) or '')
        m = re.search(r'comments/(\w+)', t)
        yield r[0].value, (m.group(1) if m else t), r[ui].value

old = collections.defaultdict(set)
for f in glob.glob(sys.argv[2].rstrip('/') + '/**/*.xlsx', recursive=True):
    for _, post, user in rows(f):
        old[user].add((post, f.split('/')[-1]))

for n, post, user in rows(sys.argv[1]):
    if user in old:
        same = [f for p, f in old[user] if p == post]
        print(f'#{n} {user}:', f'SAME POST on {same}' if same else
              f'different post, on {sorted({f for _, f in old[user]})}')
```

Keep every delivered file in one folder (e.g. `delivered/`) so this check always sees the full history.

## 7. Checklist before sending

- [ ] I read the site: products, prices, shipping, sold-out items and current offers.
- [ ] Every kept lead would plausibly buy this exact product, or matches the given ICP.
- [ ] No minors, no health-claim pitches, no disordered-eating signals, no pregnancy leads unless asked.
- [ ] The overlap check has run against all delivered lists, with drops and flags applied.
- [ ] The list is ranked strongest first, with a sensible mix, and is 15 rows by default.
- [ ] Situations have no analyst notes and no unneeded health or identity details.
- [ ] Comments never mention the brand. DMs ask about their post with one simple question.
- [ ] The tone is loose and lowercase, with no hyphens, varied slang and varied openings.
- [ ] The file is named `<Brand> Demo List.xlsx`, has no Signal column, and its links work.
- [ ] The verdict covers fit and the strongest leads, caveats, drops and overlaps.