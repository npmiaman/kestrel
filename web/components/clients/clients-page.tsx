"use client";
import { ArrowLeft, Briefcase, ListPlus, Pencil, Plus } from "lucide-react";
import { AnimatePresence } from "motion/react";
import * as React from "react";
import { api } from "@/lib/api";
import { useKestrel } from "@/lib/store";
import type { Client, Profile } from "@/lib/types";
import { cn } from "@/lib/utils";
import { AccountRow, COLS } from "../accounts/account-row";
import { AddAccount, EditAccount, ShareAccount } from "../accounts/dialogs";
import { KestrelDrawer } from "../kestrel/drawer";
import { useNav } from "../shell";
import { Card, EmptyState, PageHead, Pill } from "../ui/bits";
import { Button } from "../ui/button";
import { useConfirm } from "../ui/confirm";
import { Modal } from "../ui/dialog";
import { Field, Input, Textarea } from "../ui/field";

/** New client, or edit (and delete) one. Owners and admins only; the server enforces that too. */
function ClientDialog({ open, client, onClose, onDeleted }: { open: boolean; client?: Client; onClose: () => void; onDeleted?: () => void }) {
  const { s, act } = useKestrel(); const confirm = useConfirm();
  const [name, setName] = React.useState(""); const [notes, setNotes] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  React.useEffect(() => { if (open) { setName(client?.name ?? ""); setNotes(client?.notes ?? ""); } }, [open, client]);
  const sessions = client ? (s.profiles ?? []).filter((p) => p.client_id === client.id).length : 0;
  const save = async () => {
    setBusy(true);
    const ok = await act(() => client
      ? api("PATCH", `/clients/${client.id}`, { name: name.trim(), notes })
      : api("POST", "/clients", { name: name.trim(), notes }), client ? "Saved" : `Added ${name.trim()}`);
    setBusy(false); if (ok) onClose();
  };
  const del = async () => {
    if (!client) return;
    if (await confirm({ title: `Delete ${client.name}?`, body: "The client and its notes are removed. It has no browsers left, so nothing else is lost.", action: "Delete client", danger: true }))
      act(() => api("DELETE", `/clients/${client.id}`), `Deleted ${client.name}`).then((ok) => { if (ok) { onClose(); onDeleted?.(); } });
  };
  return (
    <Modal open={open} onOpenChange={(o) => !o && onClose()} title={client ? `Edit ${client.name}` : "New client"} description="Each client gets its own browsers.">
      <form noValidate onSubmit={(e) => { e.preventDefault(); if (name.trim()) save(); }} className="space-y-4">
        <Field label="Name"><Input id="c_name" value={name} maxLength={80} onChange={(e) => setName(e.target.value)} placeholder="Acme Inc" autoFocus /></Field>
        <Field label="Notes" hint="Anything the team should know: the brief, contacts, what's in scope."><Textarea id="c_notes" value={notes} maxLength={2000} onChange={(e) => setNotes(e.target.value)} /></Field>
        <div className="flex items-center gap-2 pt-1">
          {client && <Button type="button" variant="danger" disabled={sessions > 0} title={sessions ? `Delete its ${sessions} browser${sessions === 1 ? "" : "s"} first` : undefined} onClick={del}>Delete</Button>}
          <span className="flex-1" />
          <Button type="button" onClick={onClose}>Cancel</Button>
          <Button id="c_go" type="submit" variant="primary" loading={busy} disabled={!name.trim()}>{client ? "Save" : "Create client"}</Button>
        </div>
      </form>
    </Modal>
  );
}

const count = (n: number, one: string, many = one + "s") => `${n} ${n === 1 ? one : many}`;

/** Paste a provider's proxy list: one browser session per proxy, all filed under this client. The app checks every line (format,
 * repeats, proxies another session already uses) before it creates anything. */
function AddFromProxies({ c, open, onClose }: { c: Client; open: boolean; onClose: () => void }) {
  const { act } = useKestrel();
  const [list, setList] = React.useState(""); const [name, setName] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  React.useEffect(() => { if (open) { setList(""); setName(c.name); } }, [open, c.name]);
  const n = list.split("\n").filter((l) => l.trim() && !l.trim().startsWith("#")).length;
  const base = name.trim() || "Browser";
  const go = async () => {
    setBusy(true);
    const ok = await act(() => api("POST", `/clients/${c.id}/sessions`, { proxies: list, name: `${base} {n}`, proxy_name: "" }), `Added ${count(n, "browser")} to ${c.name}`);
    setBusy(false); if (ok) onClose();
  };
  return (
    <Modal open={open} onOpenChange={(o) => !o && onClose()} title={`Add proxies for ${c.name}`} description="Paste proxies, one per line. Each proxy gets its own browser.">
      <form noValidate onSubmit={(e) => { e.preventDefault(); if (n) go(); }} className="space-y-4">
        <Textarea id="bulk_proxies" aria-label="Proxies, one per line" mono rows={8} value={list} onChange={(e) => setList(e.target.value)} placeholder="Paste your proxies here, one per line" autoFocus spellCheck={false} />
        <Field label="Name" hint={`Named ${base} 1${n > 1 ? `, ${base} 2` : ""}${n > 2 ? ", …" : ""}`}><Input id="bulk_name" value={name} maxLength={70} onChange={(e) => setName(e.target.value)} /></Field>
        <div className="flex items-center gap-2 pt-1">
          <span id="bulk_count" className="text-sm text-mute">{n ? `${n} ${n === 1 ? "proxy" : "proxies"} = ${count(n, "browser")}` : ""}</span>
          <span className="flex-1" />
          <Button type="button" onClick={onClose}>Cancel</Button>
          <Button id="bulk_go" type="submit" variant="primary" loading={busy} disabled={!n || n > 100}>{busy ? "Adding…" : n > 100 ? "Max 100" : n ? `Add ${n} ${n === 1 ? "proxy" : "proxies"}` : "Add"}</Button>
        </div>
      </form>
    </Modal>
  );
}

function ClientCard({ c, sessions, onOpen }: { c: Client; sessions: Profile[]; onOpen: () => void }) {
  const open = sessions.filter((p) => p.running_here || p.running).length;
  return (
    <button type="button" data-client={c.name} onClick={onOpen}
      className="group flex flex-col gap-2 rounded-lg border border-line bg-card p-4 text-left shadow-card transition-colors hover:border-line2 hover:bg-hover/40">
      <div className="flex items-center gap-2.5">
        <span className="grid size-8 shrink-0 place-items-center rounded-md bg-hover text-ink2"><Briefcase className="size-4" aria-hidden /></span>
        <span className="min-w-0 flex-1 truncate font-semibold">{c.name}</span>
      </div>
      {c.notes && <p className="line-clamp-2 text-sm text-mute">{c.notes}</p>}
      <div className="mt-auto flex flex-wrap gap-1.5 pt-1">
        <Pill>{count(sessions.length, "browser")}</Pill>
        {open > 0 && <Pill tone="ok">{open} open</Pill>}
      </div>
    </button>
  );
}

function ClientDetail({ c, onBack }: { c: Client; onBack: () => void }) {
  const { s, canAdmin } = useKestrel(); const nav = useNav();
  const sessions = (s.profiles ?? []).filter((p) => p.client_id === c.id).sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true }));
  const [add, setAdd] = React.useState(false); const [many, setMany] = React.useState(false); const [editC, setEditC] = React.useState(false);
  const [edit, setEdit] = React.useState<Profile | null>(null); const [share, setShare] = React.useState<Profile | null>(null);
  const [pg, setPg] = React.useState<number | null>(null); const [modes, setModes] = React.useState<Record<number, string>>({});
  return (
    <>
      <Button size="sm" variant="ghost" className="-ml-2 mb-2" onClick={onBack}><ArrowLeft aria-hidden /> All clients</Button>
      <PageHead title={c.name} sub={c.notes || "Each browser has its own proxy."}
        actions={<>
          {canAdmin && <Button onClick={() => setEditC(true)}><Pencil aria-hidden /> Edit client</Button>}
          <Button onClick={() => setMany(true)}><ListPlus aria-hidden /> Add proxies</Button>
          <Button variant="primary" onClick={() => setAdd(true)}><Plus aria-hidden /> Add one proxy</Button>
        </>} />
      <p className="mb-3 text-sm text-mute">{count(sessions.length, "browser")} · {sessions.filter((p) => p.running_here).length} open</p>
      <Card role="table" aria-label={`${c.name} browsers`}>
        {sessions.length > 0 ? (
          <>
            <div role="row" data-head className={cn("rounded-t-lg border-b border-line bg-card px-4 py-2 text-xs font-medium text-mute", COLS)}>
              <span role="columnheader" />
              {["Browser", "Reddit", "Proxy"].map((h) => <span key={h} role="columnheader" className="hidden md:block">{h}</span>)}
              <span role="columnheader" className="hidden md:block"><span className="sr-only">Actions</span></span>
            </div>
            <AnimatePresence initial={false}>
              {sessions.map((p) => (
                <AccountRow key={p.id} p={p} mode={modes[p.id] ?? "find"} setMode={(m) => setModes({ ...modes, [p.id]: m })} hasRunners={!!s.runners?.length} canAdmin={canAdmin}
                  onKestrel={() => setPg(p.id)} onEdit={() => setEdit(p)} onShare={() => setShare(p)} />
              ))}
            </AnimatePresence>
          </>
        ) : (
          <EmptyState title="No proxies yet" body="Paste your proxies. Each one gets its own browser."
            action={<div className="flex flex-wrap justify-center gap-2"><Button onClick={() => setMany(true)}><ListPlus aria-hidden /> Add proxies</Button><Button onClick={() => setAdd(true)}><Plus aria-hidden /> Add one proxy</Button></div>} />
        )}
      </Card>
      <AddAccount open={add} onClose={() => setAdd(false)} client={c} />
      <AddFromProxies c={c} open={many} onClose={() => setMany(false)} />
      <ClientDialog open={editC} client={c} onClose={() => setEditC(false)} onDeleted={onBack} />
      <EditAccount p={edit} onClose={() => setEdit(null)} />
      <ShareAccount p={share} onClose={() => setShare(null)} onInvite={() => nav("team", "members")} />
      <KestrelDrawer id={pg} onClose={() => setPg(null)} />
    </>
  );
}

export function ClientsPage() {
  const { s, canAdmin } = useKestrel(); const nav = useNav();
  const clients = s.clients ?? []; const ps = s.profiles ?? [];
  const [openId, setOpenId] = React.useState<number | null>(null);
  const [adding, setAdding] = React.useState(false);
  const open = clients.find((c) => c.id === openId);
  if (open) return <ClientDetail c={open} onBack={() => setOpenId(null)} />;
  const loose = ps.filter((p) => !p.client_id).length;
  return (
    <>
      <PageHead title="Clients" sub="Each client gets its own browsers."
        actions={canAdmin && <Button variant="primary" onClick={() => setAdding(true)}><Plus aria-hidden /> New client</Button>} />
      {clients.length === 0 ? (
        <Card>
          <EmptyState title="No clients yet" body={canAdmin ? "Add a client to get started." : "An owner or admin adds clients. Once they have, they show up here."}
            action={canAdmin && <Button variant="primary" onClick={() => setAdding(true)}><Plus aria-hidden /> Add your first client</Button>} />
        </Card>
      ) : (
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {clients.map((c) => <ClientCard key={c.id} c={c} sessions={ps.filter((p) => p.client_id === c.id)} onOpen={() => setOpenId(c.id)} />)}
        </div>
      )}
      {loose > 0 && clients.length > 0 && (
        <p className="mt-5 text-sm text-mute">{count(loose, "browser")} {loose === 1 ? "has" : "have"} no client.{" "}
          <button type="button" className="font-medium text-ink underline underline-offset-4" onClick={() => nav("accounts")}>See them in Accounts</button> and pick a client in Edit.</p>
      )}
      <ClientDialog open={adding} onClose={() => setAdding(false)} />
    </>
  );
}
