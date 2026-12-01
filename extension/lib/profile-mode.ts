// Is this extension running inside a Kestrel profile? Kestrel puts a kestrel.json beside the extension it installs; a store install has none.
// Inside Kestrel the browser's traffic goes out through the account's proxy, so anything that isn't Reddit has to be done by Kestrel's agent
// (on the person's own connection), not by this browser.
export const inKestrelProfile = (): Promise<boolean> =>
  fetch(chrome.runtime.getURL('kestrel.json'))
    .then((r) => r.ok)
    .catch(() => false); // a local file in the extension's own package: cheap, so not cached

export const PROFILE_SITE_MESSAGE =
  "In a Kestrel profile, the agent reads your website, not this browser: the browser is on the account's proxy, and your site would see that proxy. " +
  'Ask Claude to run agent_setup, or run `kestrel agent setup` in a terminal.';
