You are building a free Reddit demo list for {{NAME}} ({{HEADLINE}}), who asked Pigeon for one. Work in this folder. Follow Lakshya's demo-list process in `demolists_process.md` to the letter; read all of it first.

The raw list is `kestrel_leads.csv`, exported from Kestrel's own lead finder for this brand (columns: username, subreddit, fit score, status, reason = Kestrel's note on what the person posted and why they fit, message, post_url). `kestrel_opps.txt` has Kestrel's comment opportunities (subreddit, post title, link) if it found any. Treat these exactly like the raw list in the process: judge every row, never invent a post, user or detail, and use only what these files and the brand's own site tell you.

Brand: {{BRAND}}
Website: {{WEBSITE}}
What they said to us (may include their ICP):
{{THREAD}}
People already on earlier lists (skip them): {{SEEN}}

Run the process (Step 2 read the site, Steps 3 to 9), keep the best 15 (fewer if fewer fit), and build `{{OUT}}` in this folder in the exact output format of section 4 with python3 and openpyxl (pip3 install openpyxl if missing). "Posted" can be left empty when the export doesn't say. Then write `verdict.md` (section 5) and `result.json`: {"brand": "...", "count": N, "users": ["usernames kept"]}. If fewer than 8 rows fit, write `result.json` with "count" and an "error" saying why and don't build the file. Do not message anyone.
