You are building a free Reddit demo list for {{NAME}} ({{HEADLINE}}), who asked Pigeon for one. Work in this folder. Follow Lakshya's demo-list process in `demolists_process.md` to the letter; read all of it first.

The only difference from that process: nobody hands you a raw list. You make the raw list yourself first, then run the process on it exactly as written.

Brand: {{BRAND}}
Website (may be empty, then find it with WebSearch): {{WEBSITE}}
What they said to us (may include their ICP):
{{THREAD}}

1. Read the brand's own website (Step 2 of the process). Never guess the product from the name.
2. Find 40 to 60 real Reddit posts from roughly the last four months where people ask for recommendations, compare options, or describe a problem these exact products solve. Read Reddit through the Composio Reddit connection (Reddit's official API): call COMPOSIO_SEARCH_TOOLS once to get a session, then run REDDIT_SEARCH_ACROSS_SUBREDDITS (sort relevance, time_filter year, limit 25) through COMPOSIO_MULTI_EXECUTE_TOOL for 10 to 14 searches mixing product words, problem words, buyer situations and the right subreddits (use "subreddit:name" in the query), and REDDIT_RETRIEVE_POST_COMMENTS for comment leads when useful. Don't use reddit mirrors. Keep only posts where you know the username and the post is real; never invent a post, user, date or detail. Save them to `raw.json` as a list of {"id","sub","title","user","url","posted":"Mon D","comments","text"}.
3. Run Steps 3 to 9 of the process on those posts: judge every one, apply every drop rule, rank, keep the best 15 (fewer if fewer fit), write the situation, Why {{BRAND}}, Step 1 comment and Step 2 DM in his tone, and skip anyone in this list of people already on earlier lists: {{SEEN}}.
4. Build `{{OUT}}` in this folder in the exact output format of section 4 (columns, widths, Arial 10, header fill F3F3F3, borders D9D9D9, blue underlined real hyperlinks, wrap, freeze A2, row heights), with python3 and openpyxl (pip3 install openpyxl if missing).
5. Write `verdict.md` in the verdict format of section 5, and `result.json`: {"brand": "...", "count": N, "users": ["reddit usernames you kept"]}.

If you can't find at least 8 good fits, still write `result.json` with "count" and an "error" field saying why, and don't build the file. Do not message anyone.
