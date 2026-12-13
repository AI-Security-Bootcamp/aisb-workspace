// Binary data in widget messages. Our WebSocket carries JSON, so buffers
// travel as base64 text; the widget library wants them as bytes.

/** Bytes are turned into text this many at a time: one call with a large buffer would overflow the stack. */
const CHUNK = 0x8000;

export function base64ToBytes(text: string): DataView {
  const binary = atob(text);
  const bytes = new Uint8Array(binary.length);
  for (let index = 0; index < binary.length; index++) bytes[index] = binary.charCodeAt(index);
  return new DataView(bytes.buffer);
}

/** Accepts a whole buffer or a view of part of one (a typed array, a DataView). */
export function bytesToBase64(buffer: ArrayBuffer | ArrayBufferView): string {
  const bytes =
    buffer instanceof ArrayBuffer
      ? new Uint8Array(buffer)
      : new Uint8Array(buffer.buffer, buffer.byteOffset, buffer.byteLength);
  let binary = "";
  for (let start = 0; start < bytes.length; start += CHUNK) {
    binary += String.fromCharCode(...bytes.subarray(start, start + CHUNK));
  }
  return btoa(binary);
}
