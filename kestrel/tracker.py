"""Each client's Google Sheet tracker: everything we do for them on Reddit, by day, with an Overview the client can read.

Kestrel doesn't talk to Google itself. Claude does, through the Google Drive and Sheets connections it already has (Composio). Kestrel's
part is to keep the link on the client, hand Claude the client's activity log (the message text opened), and put the work on the to-do
list: one "make the sheet" item whenever a client is added, and the team's daily "Update each client's tracker" item.

The template lives in the agency's Drive ("Pigeon client trackers" folder). It is a copy of Ishit's sheet as Aman left it on 2 Dec 2026,
and that FORMAT IS LOCKED: tabs, columns, headers, formatting and the Overview's formulas never change without Aman's say-so. Claude
only ever adds, edits, clears or deletes data. vscode/guard.js holds Kestrel's chat to that (keep its TEMPLATE_ID in step). KESTREL_TRACKER_TEMPLATE / KESTREL_TRACKER_FOLDER override
the ids, e.g. for a second agency.
"""
import os

TEMPLATE_ID = os.environ.get("KESTREL_TRACKER_TEMPLATE", "1wF2eXzf9feii7KsMesfmmP3r1WYCvoQhV9jtDJWj_NU")
FOLDER_ID = os.environ.get("KESTREL_TRACKER_FOLDER", "1V1tX6P_2jiglp9yPeKC0AY4olqq9qFah")
SHEET_PREFIX = "https://docs.google.com/spreadsheets/d/"

UPDATE_TITLE = "Update each client's tracker"

# Where each kind of action goes, and the columns Claude fills from Kestrel's log. The rest (keyword, Google rank, notes) are by hand.
TABS = {
    "comment": "Comments (A-M): Date, Account, Subreddit, Thread title, Thread link (target), Comment link (url), Comment text (body), "
               "Mentions brand?, Has a link?, Status, Upvotes, Replies, Notes",
    "post": "Posts (A-N): Date, Account, Subreddit, Title, Post link (url), Post text (body), Type, Flair, Mentions brand?, Status, "
            "Upvotes, Comments, Views, Notes",
    "dm": "DMs (A-J): Date, Account, To (target), Where we found them, Message (body), Status (Sent), Reply date, What they said, "
          "Follow-up due (date + 6 days), Notes",
}


def sheet_name(client: str) -> str:
    return f"{client} × Pigeon – Reddit tracker"


def make_title(client: str) -> str:
    return f"Make {client}'s tracker sheet"


def make_how(client: str) -> str:
    return (
        f"1. Copy the template sheet (Google Drive file {TEMPLATE_ID}) into the 'Pigeon client trackers' folder ({FOLDER_ID}), named "
        f"'{sheet_name(client)}'. Use the Google Drive connection (Composio: copy file, or the Drive API files/{TEMPLATE_ID}/copy).\n"
        f"2. On the copy's Overview tab, under Pilot setup, fill in: Client = {client}; Product / website from the client's notes or "
        "shared setup. Fill Start date, Length (weeks) and the Weekly targets only if the client's notes say them; leave the rest blank "
        "and list what's missing in your note.\n"
        f"3. Save the link on the client: client_sheet('{client}', '<the sheet link>').\n"
        "Never change the copy's format (columns, headers, tabs, formatting, the Overview's formulas): it stays exactly like the template.\n"
        "4. Set the copy's sharing to 'anyone with the link can view' (Drive permission: type anyone, role reader, not discoverable), "
        "so its Tracker button in Kestrel can show it. Don't invite anyone by email: the person sends the client the link when ready.\n"
        "Tick this off with the sheet link and anything you couldn't fill in."
    )


UPDATE_HOW = (
    "The tracker's FORMAT IS LOCKED: only add, update, clear or delete data (rows below the header; on the Overview only this week's "
    "plan, weekly targets and Pilot setup). Never touch columns, headers, tabs, formatting or the Overview's formulas.\n"
    "For every client in clients() that has a sheet_url (skip the ones without; their 'Make … tracker sheet' to-do covers them):\n"
    "1. New rows. tracker_log(client, days=8) lists everything the client's sessions did, with the text. Add every comment, post and "
    "DM whose status is 'done' and isn't in the sheet yet (match on the link, or on To + Date for DMs) as a new row at the bottom of its tab:\n"
    + "\n".join(f"   - {v}" for v in TABS.values()) +
    "\n   Date = the day it went up (IST). Account = the Reddit username. New comments and posts start as Status = Live.\n"
    "2. Re-check. For every Comments and Posts row from the last 8 days, and Live ones once a week after that: open its link with "
    ".json on the end (logged out) and read score (Upvotes) and replies or num_comments (Replies / Comments). Body '[removed]' = "
    "Removed by mod; removed_by_category 'automod_filtered' = Removed by automod; '[deleted]' = Deleted by us; missing logged out but "
    "visible from our own account = Hidden (shadowbanned).\n"
    "3. Issues. Each newly removed or hidden item, and any mod message, ban or hostile reply you saw, gets an Issues row "
    "(Date, Type, Account, Subreddit, Link, What happened, Severity, What we did, Status = Open, Linked row = the item's link). Close "
    "ones that are fixed.\n"
    "4. DMs. Where the person replied, set Status = Replied (or Interested / Won), Reply date and What they said.\n"
    "5. Approvals. Anything you drafted that the client has to approve goes on the Approvals tab with Decision = Waiting. Post it only "
    "once its Decision says Approved, then put the live link in Posted as.\n"
    "6. On the Overview, set Last updated (under Pilot setup) to today. Never type over the Overview's numbers: they're formulas.\n"
    "Tick this off with one line per client: rows added, items re-checked, new issues."
)
