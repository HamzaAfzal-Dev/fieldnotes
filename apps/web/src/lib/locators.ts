/** Server locators count Unicode code points; DOM offsets count UTF-16 units. */
export function quoteRanges(text: string, quote: string, base: number) {
  const ranges: { start: number; end: number }[] = [];
  if (!quote) return ranges;
  for (
    let offset = text.indexOf(quote);
    offset >= 0 && ranges.length < 100;
    offset = text.indexOf(quote, offset + 1)
  ) {
    const start = base + Array.from(text.slice(0, offset)).length;
    ranges.push({ start, end: start + Array.from(quote).length });
  }
  return ranges;
}
export function selectedQuote(
  container: HTMLElement,
  text: string,
  base: number,
) {
  const selection = window.getSelection();
  if (!selection || selection.rangeCount !== 1 || selection.isCollapsed)
    return null;
  const range = selection.getRangeAt(0);
  if (
    !container.contains(range.startContainer) ||
    !container.contains(range.endContainer)
  )
    return null;
  const prefix = range.cloneRange();
  prefix.selectNodeContents(container);
  prefix.setEnd(range.startContainer, range.startOffset);
  const quote = range.toString();
  const before = prefix.toString();
  if (text.slice(before.length, before.length + quote.length) !== quote)
    return null;
  const start = base + Array.from(before).length;
  return { quote, start, end: start + Array.from(quote).length };
}
