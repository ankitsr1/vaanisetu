const FORMULA_PREFIX_RE = /^[\t\r ]*[=+\-@\t\r]/;

export function sanitizeCsvCell(raw: string | number | null | undefined): string {
  const stripped = String(raw ?? '').replace(/\0/g, '');
  return FORMULA_PREFIX_RE.test(stripped) ? "'" + stripped : stripped;
}

export function encodeCsvCell(raw: string | number | null | undefined): string {
  const safe = sanitizeCsvCell(raw);
  return '"' + safe.replace(/"/g, '""') + '"';
}

export function formatCsvRow(
  cells: ReadonlyArray<string | number | null | undefined>,
): string {
  return cells.map((cell) => encodeCsvCell(cell)).join(',');
}
