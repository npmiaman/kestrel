# Kestrel for VS Code

A chat panel that is Claude Code wired to Kestrel, with its own UI. Open it beside Claude Code and use both.

It runs your installed `claude` CLI (so it uses your existing Claude login) with the Kestrel MCP server attached (`kestrel mcp`, the one server for its browsers, the agent and the campaign tools). Kestrel's tools render as cards instead of raw JSON.

## Who does what
- **Claude does the thinking**: it finds the people (reads communities and threads, judges fit), writes every DM, comment, post and reply, reads the replies and takes each conversation forward.
- **Kestrel is the hands**: it holds the Reddit accounts in its browser profiles, sends within each account's limits and the team's shared limits, reads the inbox, and remembers who was already contacted. It needs no model key of its own for finding.
- Claude starts with `playbooks` for any multi-step job, checks the proxy (`proxy_check`) before working on a profile, and checks `shared_limits` before a batch.

## Install (dev)
```bash
ln -s "$PWD" ~/.vscode/extensions/kestrel.kestrel-vscode-0.6.1   # then: Developer: Reload Window
# or: open this folder in VS Code and press F5 (Extension Development Host)
```
Open with **Cmd+Alt+K** (editor, beside Claude Code) or the pixel-K activity-bar icon (sidebar). Both show the same session. The extension starts the Kestrel app (`kestrel app --no-window`) if it isn't running.

## Clients
Kestrel runs outreach for the agency's clients, and each client has its own browser sessions (each on its own proxy). Every chat works either for **one client** or for **all clients**:
- **`/client`** lists the clients; type to narrow it (`/client acme`), Enter picks. `/client all` goes back to all clients. The 💼 button under the message box does the same.
- **`/client new Acme`** (or **+ New client** at the end of the list) adds a client in Kestrel and switches the chat to it. If what you typed matches no client, the list offers to create it. Owners and admins only.
- With one client chosen, `kestrel mcp` starts with `--client ID`: every tool refuses other clients' sessions, so one client's account is never used for another. The chat shows "Now working for …" where you switched.
- With all clients, Claude calls `clients()` first, works client by client on each one's own sessions, and reports per client.

## The to-do list
Home shows Claude's to-do list (the team's recurring operations). Once a day, the first time VS Code is on, if anything is due Claude goes through it in a new Kestrel tab: it does only the due items, exactly as their how-to says, and ticks each off with a note. Items with no how-to wait. Turn it off with `kestrel.autoRunTodos`.

## Modes (Shift+Tab cycles)
| Mode | What Claude can do |
|---|---|
| **Sends** (default) | Everything, including sending DMs, posting comments and publishing posts, but only when you ask for that message or batch. Daily caps, active hours and the team's shared limits still apply. |
| **Drafts** | Reads and drafts. The send tools aren't registered at all: the server starts with `--no-send`, so it's enforced there, not just asked of Claude. |
| **Plan** | Lays out a plan and stops. Same `--no-send`. |

## The composer
- **`@`** opens a picker: the editor's selection and current file, then workspace folders and files (type to filter; ↑↓ and Enter or Tab to pick). Picking one attaches it as context above the box; a folder attaches with a listing of the files in it.
- **`@browser:`** at the start (or anywhere) of the message lets Claude browse the web for that message. It's plain text in the box: delete it to turn browsing off. The `+` menu and `/web` write it for you.
- `+` still uploads from the computer, and `/` lists commands.
- **Full access** (`kestrel.fullAccess`, on by default): the chat can do anything you ask, not just Kestrel work. It gets every Claude Code tool (shell, files, web), your own MCP servers and claude.ai connectors (Composio: Google Sheets, Drive, Gmail...), with no permission prompts, so it edits client trackers itself. Turn it off to keep the chat to Kestrel's tools.
- **Tracker format is locked**: every client's tracker is a copy of one template (Ishit's sheet as of 2 Dec 2026). The chat can add, update, clear and delete data, but a guard (`guard.js`, a PreToolUse hook on every MCP call) refuses anything that would change a tracker's columns, headers, tabs, formatting or the Overview's formulas. Format changes are Aman's call.
- **Tracker tabs are live**: the sheet updates as it changes (Google's own view-only sheet, not a cached preview); Refresh loads it fresh.
- **Home is a dashboard** with a sidebar: Overview (today's numbers, counts that link to each section, what's running), Clients, Documents (a folder for each client: All / Invoices / Agreements, status, amount, what's missing, Show in Finder, new invoice or agreement for that client), Chats (every saved chat, searchable) and To-do. The sidebar folds to icons when the panel is narrow. New sections are one line in `SECTIONS` in `media/main.js`.
- **Invoices and agreements**: ask in the chat and Claude collects the details and makes a PDF in Pigeon's own formats. The invoice is laid out like Pigeon's (the pixel pigeon, Invoice No and Date, Billed to, Description / Quantity / Amount, Due Date, Sub-Total / Processing Fee / Total, Contact and Payment Info), with plain numbers that run in order (36916, 36917...). The agreement is Pigeon's Reddit marketing services agreement, word for word (`kestrel/templates/agreement.md`), set in Instrument Sans, with page 1 filled in from its 7 fields (client, start date, 4 or 6 weeks, DMs, comments, posts, fee); it isn't made until all 7 are known, so it never looks like a blank form. Files are named like `Invoice_36916_Indic-Roots-Pvt-Ltd_2026-12-02.pdf`, saved in `~/.kestrel-app/documents/<client>/`; previews open in a tab. Our contact and bank details are saved once with `billing_details`.
- **Chat history is kept in a database**: every chat (messages, tool calls, results, attachments, the queue) is saved to the Kestrel app's `~/.kestrel-app/chats.db` as it happens, and history is rebuilt from it on start, so it survives VS Code's storage being cleared and is shared by every window. Local files in VS Code's storage stay as a cache for when the app is down; anything made then goes up when it's back. Deleting a chat deletes it everywhere.
- **Queue messages** while Claude works: type and press Enter, as many as you like. They wait above the box and go out one by one, in order, as each reply finishes; the X takes one out. With the box empty, the button stops Claude, and that pauses the queue until you press Resume.
- **Drag and drop or paste** any file onto the chat: images, PDFs, Word, Excel, PowerPoint, OpenDocument, text, code. Claude reads images, PDFs and text as they are; Word/RTF/HTML (via `textutil` on macOS), Excel, PowerPoint and OpenDocument files get a text copy that Claude reads instead; HEIC/TIFF/BMP become PNG. Anything else goes along with a note that Claude can only see its name. Up to 30 MB each; pasted screenshots work too. Dropping onto a Kestrel tab in the editor area needs Shift held (that's VS Code); the sidebar view doesn't.

## Cards
Every Kestrel tool has its own card. A card marked **LIVE** acts on Reddit (`send_lead`, `reply_dm`, `reply_engagement`, `post_comment`, `submit_post`, a direct DM/comment with `dry_run` off, or an agent job that sends). **dry run**, **fleet** and **network** badges mark previews, multi-profile calls and proxy checks. The catalog is `media/tools.js`; `tests/test_vscode_tools.py` fails if it and the server's tool list drift apart.

## The header chip
Read from the Kestrel app by the extension itself (not through Claude): **N browsers** running, **Sign in to Kestrel** when the app is up but nobody is signed in (click it to open the app), **Starting Kestrel app…** while it isn't answering on 127.0.0.1:4510, and a red **N no proxy** when a running profile has none (Reddit would see your own IP).

## The app starts itself
With `kestrel.autoStartApp` on (the default), the extension runs `kestrel app --no-window` whenever the app stops answering, so it's always up while Kestrel is open. It waits 12 s first, so a supervisor that restarts the app (launchd, systemd) gets there before it and two copies never fight over the port, and it tries at most once a minute.

## Proxy and limits
- Proxy: if a profile isn't on one, Claude asks whether to continue without or add one; if you add one it opens Kestrel so you type the proxy in yourself (Claude never handles proxy credentials). Set `kestrel.requireProxy` to refuse unproxied profiles outright.
- Browsers: your plan's allowance caps how many run at once and how many profiles exist (default 2). `kestrel.maxBrowsers` overrides it for the MCP server.
- **Kestrel: Stop All Agents** asks every running profile to stop its agent (the browsers stay open). Stopping a chat only stops Claude; a running agent job carries on until it finishes.

## Settings
`kestrel.mode`, `kestrel.command`, `kestrel.claudePath`, `kestrel.model`, `kestrel.permissionMode`, `kestrel.requireProxy`, `kestrel.maxBrowsers`, `kestrel.autoStartApp`, `kestrel.showThinking`, `kestrel.extraArgs`. (`kestrel.allowSend` is deprecated: use `kestrel.mode`.) `--allow-governor` is deliberately not exposed.

## Tests
`node --test test/tools.test.js test/fleet.test.js` (cards, LIVE rules, flags, prompt, the Kestrel watcher), and from the repo root `pytest tests/test_vscode_tools.py`.
