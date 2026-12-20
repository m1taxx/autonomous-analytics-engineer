// A new opaque scope per dataset conversation; never derived from a filename.
export function newConversationId(): string {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)),
    (byte) => byte.toString(16).padStart(2, "0")).join("");
}
