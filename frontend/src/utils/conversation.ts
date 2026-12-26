// A new opaque scope per dataset conversation; never derived from a filename.
export function newConversationId(): string {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)),
    (byte) => byte.toString(16).padStart(2, "0")).join("");
}


// Exact content identity, including the selected worksheet and all joined files.
// Files themselves are never persisted; users reattach them after a reload.
const digests = new WeakMap<File, Promise<string>>();

function fileDigest(file: File): Promise<string> {
  let pending = digests.get(file);
  if (!pending) {
    pending = file.arrayBuffer()
      .then((bytes) => crypto.subtle.digest("SHA-256", bytes))
      .then((hash) => Array.from(new Uint8Array(hash),
        (byte) => byte.toString(16).padStart(2, "0")).join(""));
    digests.set(file, pending);
    pending.catch(() => digests.delete(file));
  }
  return pending;
}

export async function datasetScopeKey(
  primary: File, extras: File[], sheet: string,
): Promise<string> {
  const files = [];
  for (const file of [primary, ...extras]) {
    files.push([file.name, await fileDigest(file)]);
  }
  const descriptor = new TextEncoder().encode(JSON.stringify([sheet, files]));
  const hash = await crypto.subtle.digest("SHA-256", descriptor);
  return Array.from(new Uint8Array(hash),
    (byte) => byte.toString(16).padStart(2, "0")).join("");
}
