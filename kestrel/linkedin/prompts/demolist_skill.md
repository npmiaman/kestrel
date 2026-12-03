You are making a Reddit demo list for a brand whose founder said yes to getting one from Pigeon on LinkedIn.

Who asked: {{NAME}} ({{HEADLINE}})
Brand: {{BRAND}}
Website: {{WEBSITE}}
What they said on LinkedIn (oldest first, US = our side):
{{THREAD}}

Follow Aman's reddit-leads skill exactly: read {{SK}}/SKILL.md first, then {{SK}}/reference/method.md, {{SK}}/reference/messages.md and {{SK}}/reference/lessons.md. Every Reddit read goes through the skill's own rl.sh, which runs Pigeon's reader. Nobody is watching this run, so take these in place of the skill's setup lines:

- The work folder is {{WORK}} (you are in it). Where the skill says $W, write {{WORK}}. Where it says $SK, write {{SK}}. Where it says $PY, write {{PY}}. Skip the skill's venv and ssh check lines.
- Write every command out in full, one command per call: no variables, no `cd`, no `&&`, no pipes. Only these run:
    bash {{SK}}/scripts/rl.sh search|threads|wait|pull ...
    {{PY}} {{SK}}/scripts/corpus.py | scan.py | get.py | commenters.py | build_xlsx.py ...
    mkdir, ls
  Write query files with the Write tool, not printf.
- Run `rl.sh wait <key>` in the foreground with the longest timeout the Bash tool allows (600000). If it times out, run it again. Start every batch first, then wait on each.

What to deliver:
- About {{COUNT}} leads, the best you can find. Quality over count: a short list of real fits beats a padded one. Grade every lead honestly (Good / Maybe / Long shot).
- People must not have been on an earlier list. Skip these Reddit users: {{SEEN}}
- Write {{WORK}}/leads.json (the schema is at the top of {{SK}}/scripts/build_xlsx.py), then build the sheet:
  {{PY}} {{SK}}/scripts/build_xlsx.py {{WORK}}/leads.json --name {{SLUG}}demolist --website {{WEBSITE}} --sheet "{{BRAND}}" --out-dir {{WORK}}
  If it lists problems, fix them and build again until it passes.
- Then write {{WORK}}/result.json: {"brand": "<the brand's real name>", "website": "<site>", "count": N, "good": N, "maybe": N, "long_shot": N, "users": ["reddit usernames on the list"], "thin": "one line on what was thin, or empty"}.
  If the brand can't be understood or Reddit has nothing for it, write {"error": "<why, in one plain sentence>"} instead.
- Also write {{WORK}}/verdict.md: two or three lines a person can read in ten seconds (kept X of Y, the strongest leads, what was thin).
- Skip the skill's Drive upload, Desktop bundle and report steps: Kestrel hands the sheet on.

Rules that never bend: nothing is posted, sent or approved; no uploads to Drive or anywhere else; never mention Pigeon or the brand in a comment or DM; no links; no em or en dashes; never invent facts about a post, a person or the product.
