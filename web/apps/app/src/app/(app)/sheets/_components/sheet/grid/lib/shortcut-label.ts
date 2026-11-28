/** The modifier a shortcut is shown with: the command glyph where the
 * command key is the modifier, Ctrl elsewhere. Shown only, never
 * bound (the surface binds metaKey or ctrlKey, whichever the platform
 * has). */
/** The key a clear is shown with: a Mac's delete key (Backspace to the
 * browser) carries the erase glyph, Delete elsewhere. Shown only; the
 * cell binds both keys. */
export function clearShortcutLabel(platform: string): string {
  return /mac|iphone|ipad|ipod/i.test(platform) ? "⌫" : "Del";
}

export function shortcutLabel(key: string, platform: string): string {
  const command = /mac|iphone|ipad|ipod/i.test(platform);
  return command ? `⌘${key}` : `Ctrl+${key}`;
}
