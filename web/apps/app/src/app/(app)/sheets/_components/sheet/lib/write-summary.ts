/** What a many-row write left undone, as ONE sentence: the cells the
 * server skipped for their type (the first one's reason named) and the
 * cells the grid never sent (past the loaded rows, or in a column no
 * person writes). Null when everything landed. */
export function notWrittenSentence(
  done: string,
  typeSkips: { count: number; firstReason: string | null },
  placeSkips: number,
): string | null {
  const total = typeSkips.count + placeSkips;
  if (total === 0) return null;
  const cells = total === 1 ? "1 cell" : `${total.toLocaleString("en-US")} cells`;
  const parts = [`${cells} not ${done}.`];
  // The server's reason may end without a stop; the next part needs one.
  const reason = typeSkips.firstReason?.trim();
  if (reason) parts.push(/[.!?]$/.test(reason) ? reason : `${reason}.`);
  if (placeSkips > 0) {
    const who = typeSkips.count > 0 ? "Others" : placeSkips === 1 ? "It" : "They";
    parts.push(`${who} fell past the loaded rows or in a column that can't be edited.`);
  }
  return parts.join(" ");
}
