import { Gunzip } from "fflate";
import { Decompress } from "fzstd";

const HEADER_SIZE = 17;
const MAX_WINDOW = 8 * 1024 * 1024;
const MAX_INPUT = 256 * 1024;

export function blendCompression(bytes: Uint8Array) {
  if (bytes[0] === 0x1f && bytes[1] === 0x8b) return "gzip";
  if (
    bytes[0] === 0x28 &&
    bytes[1] === 0xb5 &&
    bytes[2] === 0x2f &&
    bytes[3] === 0xfd
  )
    return "Zstandard";
  return null;
}

// Bound the decoder allocation BEFORE parsing a Zstandard frame. Only the
// initial frame is visited: the callback aborts after the header is available.
function boundedZstdFrame(bytes: Uint8Array) {
  if (bytes.length < 6) return false;
  const flags = bytes[4];
  if (flags & 8) return false;
  const single = Boolean(flags & 32);
  const dictionaryBytes = [0, 1, 2, 4][flags & 3];
  const sizeFlag = flags >>> 6;
  const sizeBytes = sizeFlag ? 2 ** sizeFlag : single ? 1 : 0;
  const sizeOffset = (single ? 5 : 6) + dictionaryBytes;
  if (bytes.length < sizeOffset + sizeBytes) return false;
  if (
    dictionaryBytes &&
    bytes.subarray(sizeOffset - dictionaryBytes, sizeOffset).some(Boolean)
  )
    return false;
  let contentSize = 0;
  for (let i = sizeBytes - 1; i >= 0; i--)
    contentSize = contentSize * 256 + bytes[sizeOffset + i];
  if (sizeFlag === 1) contentSize += 256;
  const base = 2 ** (10 + (bytes[5] >>> 3));
  const windowSize = single ? contentSize : base + (base / 8) * (bytes[5] & 7);
  if (!(windowSize > 0 && windowSize <= MAX_WINDOW)) return false;
  let offset = sizeOffset + sizeBytes;
  while (offset + 3 <= Math.min(bytes.length, MAX_INPUT)) {
    const block =
      bytes[offset] | (bytes[offset + 1] << 8) | (bytes[offset + 2] << 16);
    const type = (block >>> 1) & 3;
    if (type === 3) return false;
    offset += 3 + (type === 1 ? 1 : block >>> 3);
    if (block & 1) {
      offset += flags & 4 ? 4 : 0;
      return offset <= Math.min(bytes.length, MAX_INPUT) ? offset : false;
    }
  }
  return false;
}

// This checks a header only, not scene integrity, and never loads Blender.
export function readBlendHeader(bytes: Uint8Array): string | null {
  const compression = blendCompression(bytes);
  if (!compression)
    return new TextDecoder().decode(bytes.subarray(0, HEADER_SIZE));
  if (compression === "Zstandard") {
    const frameEnd = boundedZstdFrame(bytes);
    if (!frameEnd) return null;
    bytes = bytes.subarray(0, frameEnd);
  }
  const prefix = new Uint8Array(HEADER_SIZE);
  let length = 0;
  const done = {};
  const consume = (chunk: Uint8Array) => {
    const count = Math.min(chunk.length, HEADER_SIZE - length);
    prefix.set(chunk.subarray(0, count), length);
    length += count;
    if (length === HEADER_SIZE) throw done;
  };
  const decoder =
    compression === "gzip" ? new Gunzip(consume) : new Decompress(consume);
  try {
    for (
      let offset = 0;
      offset < Math.min(bytes.length, MAX_INPUT);
      offset += 256
    ) {
      const end = Math.min(offset + 256, bytes.length, MAX_INPUT);
      decoder.push(bytes.subarray(offset, end), end === bytes.length);
    }
  } catch (error) {
    if (error !== done) return null;
  }
  return length >= 12
    ? new TextDecoder().decode(prefix.subarray(0, length))
    : null;
}
