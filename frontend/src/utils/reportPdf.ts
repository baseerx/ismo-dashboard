import jsPDF from "jspdf";
import autoTable, { RowInput, Styles } from "jspdf-autotable";

/**
 * A print-ready landscape A4 report: ISMO heading, title, criteria, summary
 * figures, then one or more titled tables. The table header repeats on every
 * page, a row is never split across two pages, and every page carries the
 * report title, generated time and "Page x of y" in its footer.
 */
export type PdfSection = {
  title: string;
  note?: string;
  /** One header row; "\n" breaks a heading over two lines. */
  head: string[];
  body: RowInput[];
  /** Fill colour for a body row (by index), or null for the default. */
  highlight?: (rowIndex: number) => [number, number, number] | null;
  /** Per-column styles (cellWidth, halign, fontStyle, textColor, ...). */
  columnStyles?: Record<number, Partial<Styles>>;
  /** Body / header font size in pt. */
  fontSize?: number;
  headFontSize?: number;
};

export const PDF_PAGE = { width: 841.89, height: 595.28, margin: 28 };
/** Usable table width on a landscape A4 page, in pt. */
export const PDF_TABLE_WIDTH = PDF_PAGE.width - PDF_PAGE.margin * 2;

export function exportReportPdf(options: {
  filename: string;
  title: string;
  subtitle?: string;
  summary?: { label: string; value: string | number }[];
  sections: PdfSection[];
}) {
  const doc = new jsPDF({ orientation: "landscape", unit: "pt", format: "a4" });
  const pageWidth = doc.internal.pageSize.getWidth();
  const pageHeight = doc.internal.pageSize.getHeight();
  const margin = PDF_PAGE.margin;
  let y = 30;

  doc.setFont("helvetica", "normal");
  doc.setFontSize(9);
  doc.setTextColor(102, 112, 133);
  doc.text("Independent System & Market Operator (ISMO)", margin, y);
  y += 18;
  doc.setFont("helvetica", "bold");
  doc.setFontSize(15);
  doc.setTextColor(29, 41, 57);
  doc.text(options.title, margin, y);
  y += 6;

  if (options.subtitle) {
    doc.setFont("helvetica", "normal");
    doc.setFontSize(8.5);
    doc.setTextColor(71, 84, 103);
    const lines = doc.splitTextToSize(options.subtitle, pageWidth - margin * 2);
    doc.text(lines, margin, y + 10);
    y += 10 + lines.length * 10.5;
  }

  if (options.summary?.length) {
    const boxWidth = (pageWidth - margin * 2) / options.summary.length;
    y += 4;
    options.summary.forEach((item, i) => {
      const x = margin + i * boxWidth;
      doc.setDrawColor(208, 213, 221);
      doc.setFillColor(245, 247, 250);
      doc.rect(x, y, boxWidth, 38, "FD");
      doc.setFont("helvetica", "bold");
      doc.setFontSize(14);
      doc.setTextColor(29, 41, 57);
      doc.text(String(item.value), x + 8, y + 17);
      doc.setFont("helvetica", "normal");
      doc.setFontSize(7.5);
      doc.setTextColor(102, 112, 133);
      doc.text(doc.splitTextToSize(item.label, boxWidth - 16)[0], x + 8, y + 30);
    });
    y += 48;
  }

  options.sections.forEach((section) => {
    if (y > pageHeight - 110) {
      doc.addPage();
      y = 30;
    }
    doc.setFont("helvetica", "bold");
    doc.setFontSize(11);
    doc.setTextColor(29, 41, 57);
    doc.text(section.title, margin, y + 8);
    y += 13;
    if (section.note) {
      doc.setFont("helvetica", "normal");
      doc.setFontSize(7.8);
      doc.setTextColor(102, 112, 133);
      const lines = doc.splitTextToSize(section.note, pageWidth - margin * 2);
      doc.text(lines, margin, y + 6);
      y += lines.length * 9.5;
    }
    const fontSize = section.fontSize ?? 7.5;
    autoTable(doc, {
      startY: y + 3,
      head: [section.head],
      body: section.body.length ? section.body : [[{ content: "No employees match.", colSpan: section.head.length }]],
      theme: "grid",
      tableWidth: PDF_TABLE_WIDTH,
      margin: { left: margin, right: margin, top: 30, bottom: 32 },
      showHead: "everyPage",
      rowPageBreak: "avoid",
      styles: {
        font: "helvetica",
        fontSize,
        cellPadding: { top: 3, bottom: 3, left: 3, right: 3 },
        textColor: [29, 41, 57],
        lineColor: [208, 213, 221],
        lineWidth: 0.4,
        overflow: "linebreak",
        valign: "middle",
      },
      headStyles: {
        fillColor: [31, 58, 95],
        textColor: 255,
        fontStyle: "bold",
        fontSize: section.headFontSize ?? fontSize,
        halign: "center",
        valign: "middle",
      },
      alternateRowStyles: { fillColor: [248, 249, 251] },
      columnStyles: section.columnStyles ?? {},
      didParseCell: (data) => {
        if (data.section !== "body" || !section.highlight || !section.body.length) return;
        const fill = section.highlight(data.row.index);
        if (fill) data.cell.styles.fillColor = fill;
      },
    });
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    y = (doc as any).lastAutoTable.finalY + 16;
  });

  const pages = doc.getNumberOfPages();
  const stamp = new Date().toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" });
  for (let page = 1; page <= pages; page++) {
    doc.setPage(page);
    doc.setDrawColor(208, 213, 221);
    doc.line(margin, pageHeight - 24, pageWidth - margin, pageHeight - 24);
    doc.setFont("helvetica", "normal");
    doc.setFontSize(7.5);
    doc.setTextColor(102, 112, 133);
    doc.text(`ISMO HRIS  |  ${options.title}  |  Generated ${stamp}`, margin, pageHeight - 14);
    doc.text(`Page ${page} of ${pages}`, pageWidth - margin, pageHeight - 14, { align: "right" });
  }
  doc.save(options.filename);
}

/**
 * Absent dates written as ranges of consecutive working days, so a long date
 * range stays short: ["2026-09-11", "2026-09-14", "2026-09-15", "2026-10-02"]
 * -> "11-15 Sep, 2 Oct". A Friday followed by the next Monday continues a
 * range (the weekend between is not a working day); any other gap ends it.
 */
export function dateRanges(dates: string[]): string {
  if (!dates.length) return "-";
  const parse = (s: string) => new Date(`${s}T00:00:00`);
  const sorted = [...dates].sort();
  const runs: [Date, Date][] = [];
  let start = parse(sorted[0]);
  let prev = start;
  for (const value of sorted.slice(1)) {
    const d = parse(value);
    const gap = Math.round((d.getTime() - prev.getTime()) / 86400000);
    if (gap === 1 || (gap === 3 && prev.getDay() === 5 && d.getDay() === 1)) {
      prev = d;
      continue;
    }
    runs.push([start, prev]);
    start = prev = d;
  }
  runs.push([start, prev]);
  // Fixed names: browsers differ ("Sep" vs "Sept") with toLocaleString.
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const month = (d: Date) => MONTHS[d.getMonth()];
  const multiYear = sorted[0].slice(0, 4) !== sorted[sorted.length - 1].slice(0, 4);
  const dm = (d: Date) => `${d.getDate()} ${month(d)}${multiYear ? ` ${String(d.getFullYear()).slice(2)}` : ""}`;
  return runs
    .map(([a, b]) => {
      if (a.getTime() === b.getTime()) return dm(a);
      if (a.getMonth() === b.getMonth() && a.getFullYear() === b.getFullYear())
        return `${a.getDate()}-${dm(b)}`;
      return `${dm(a)} - ${dm(b)}`;
    })
    .join(", ");
}
