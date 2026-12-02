/** Cells as a spreadsheet copies and pastes them: a tab between cells,
 * a line break between rows. The writer and the reader live here
 * together, since a quoting rule one side knows and the other does not
 * turns a copy back into different text. */

/** One cell as copied: quoted (its quotes doubled) only when it holds a
 * tab or a line break, or starts with a quote, the cases a reader would
 * split or unwrap. A quote inside a value stays as it is, so one cell
 * pastes into an email or a chat as itself. */
export function tsvField(value: string): string {
  return /[\t\r\n]/.test(value) || value.startsWith('"') ? `"${value.replaceAll('"', '""')}"` : value;
}

/** Whether pasted text is copied cells to read with `parseCells`, by the
 * writer's own rule: anything else is one value, written as it reads. */
export function isCells(text: string): boolean {
  return /[\t\r\n]/.test(text) || text.startsWith('"');
}

const FIELD_END = new Set(["\t", "\n", "\r"]);

/** Where a quoted field that starts at `open` closes, or -1 when the
 * quote does not open one: a field is quoted only when its closing
 * quote is followed by a tab, a line break or the end. Any other
 * leading quote is the text's own (`"Acme" Inc`). */
function quotedEnd(text: string, open: number): number {
  let at = open + 1;
  while (at < text.length) {
    if (text[at] === '"' && text[at + 1] === '"') {
      at += 2;
      continue;
    }
    if (text[at] === '"') {
      const next = text[at + 1];
      return next === undefined || FIELD_END.has(next) ? at : -1;
    }
    at += 1;
  }
  return -1;
}

/** Copied text as rows of cells. A trailing line break (a spreadsheet
 * adds one) ends the last row rather than starting an empty one. */
export function parseCells(text: string): string[][] {
  const rows: string[][] = [];
  let row: string[] = [];
  let field = "";
  // A field has begun in this row: an empty quoted one ("") counts.
  let begun = false;
  let at = 0;
  while (at < text.length) {
    const char = text[at]!;
    const end = char === '"' && field === "" ? quotedEnd(text, at) : -1;
    if (end !== -1) {
      const inner = text.slice(at + 1, end);
      field = inner.replaceAll('""', '"');
      begun = true;
      at = end + 1;
      continue;
    }
    if (char === "\t") {
      row.push(field);
      field = "";
      begun = true;
    } else if (char === "\n" || char === "\r") {
      if (char === "\r" && text[at + 1] === "\n") at += 1;
      row.push(field);
      rows.push(row);
      row = [];
      field = "";
      begun = false;
    } else {
      field += char;
      begun = true;
    }
    at += 1;
  }
  if (begun || row.length > 0) {
    row.push(field);
    rows.push(row);
  }
  return rows;
}
