export function downloadCsv<T extends object>(filename: string, rows: T[]): void {
  if (!rows.length) {
    return;
  }

  const headers = Object.keys(rows[0] as Record<string, unknown>);
  const body = rows.map((row) =>
    headers
      .map((header) => {
        const value = (row as Record<string, unknown>)[header] ?? "";
        const text = String(value).replaceAll('"', '""');
        return `"${text}"`;
      })
      .join(",")
  );

  const csv = [headers.join(","), ...body].join("\n");
  const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.setAttribute("download", filename);
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(url);
}
