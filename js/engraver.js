// Decode only. The receiving chart keeps the transferable geometry, so a
// late tile cannot replace a newer view or invalidate the current sheet.
import { decodeCoast } from "./geo.js";

self.onmessage = ({ data: { id, bytes } }) => {
  try {
    const cells = decodeCoast(bytes), transfer = [];
    for (const { lines, rings } of cells) {
      transfer.push(lines.data.buffer, lines.blocks.buffer, rings.data.buffer, rings.blocks.buffer);
    }
    postMessage({ id, cells }, transfer);
  } catch (error) { postMessage({ id, error: String(error) }); }
};
