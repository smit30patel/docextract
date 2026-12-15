// Field layout for each template, in document order. Mirrors backend/app/templates.py.
// (Postgres JSONB doesn't keep key order, so the UI can't rely on the order of `data`.)
import type { DocType, Json } from "./api";

interface ListLayout {
  label: string;
  item: string;
  fields: string[];
  /** Use this field's value as each item's title (e.g. "Cashier" instead of "Detail 2"). */
  titleField?: string;
}

// Anything printed that the template doesn't have a field for (cashier, store number...).
const OTHER_DETAILS: ListLayout = {
  label: "Other details",
  item: "Detail",
  fields: ["label", "value"],
  titleField: "label",
};

interface Layout {
  fields: string[];
  lists: Record<string, ListLayout>;
}

export const LAYOUTS: Record<DocType, Layout> = {
  invoice: {
    fields: [
      "vendor_name",
      "vendor_address",
      "invoice_number",
      "invoice_date",
      "due_date",
      "currency",
      "line_items",
      "subtotal",
      "tax",
      "total",
      "other_details",
    ],
    lists: {
      line_items: {
        label: "Line items",
        item: "Line",
        fields: ["description", "quantity", "unit_price", "amount"],
      },
      other_details: OTHER_DETAILS,
    },
  },
  receipt: {
    fields: [
      "merchant_name",
      "date",
      "time",
      "items",
      "subtotal",
      "tax",
      "tip",
      "total",
      "payment_method",
      "other_details",
    ],
    lists: {
      items: { label: "Items", item: "Item", fields: ["name", "price"] },
      other_details: OTHER_DETAILS,
    },
  },
  lab_report: {
    fields: [
      "patient_id",
      "collection_date",
      "lab_name",
      "results",
      "other_details",
    ],
    lists: {
      results: {
        label: "Results",
        item: "Test",
        fields: ["test_name", "value", "unit", "reference_range", "flag"],
      },
      other_details: OTHER_DETAILS,
    },
  },
};

export const NUMBER_FIELDS = new Set([
  "quantity",
  "unit_price",
  "amount",
  "subtotal",
  "tax",
  "tip",
  "total",
  "price",
  "value",
]);

export const CHOICES: Record<string, string[]> = {
  flag: ["low", "normal", "high"],
};

export const FIELD_HINTS: Record<string, string> = {
  invoice_date: "YYYY-MM-DD",
  due_date: "YYYY-MM-DD",
  date: "YYYY-MM-DD",
  collection_date: "YYYY-MM-DD",
  time: "HH:MM",
  currency: "3-letter code, e.g. USD",
};

export interface FieldRow {
  path: string;
  name: string;
  value: Json;
}

export type Section =
  | { kind: "fields"; rows: FieldRow[] }
  | {
      kind: "list";
      key: string;
      label: string;
      items: { title: string; rows: FieldRow[] }[];
    };

/** Group a job's data into sections in document order: scalar runs and list blocks. */
export function sections(
  docType: DocType,
  data: Record<string, Json>,
): Section[] {
  const layout = LAYOUTS[docType];
  const out: Section[] = [];
  let run: FieldRow[] = [];
  const flush = () => {
    if (run.length) out.push({ kind: "fields", rows: run });
    run = [];
  };
  for (const key of layout.fields) {
    const list = layout.lists[key];
    if (list) {
      flush();
      const items = Array.isArray(data[key]) ? (data[key] as Json[]) : [];
      out.push({
        kind: "list",
        key,
        label: list.label,
        items: items.map((item, i) => ({
          title:
            (list.titleField &&
              String(
                (item as Record<string, Json>)?.[list.titleField] ?? "",
              )) ||
            `${list.item} ${i + 1}`,
          rows: list.fields.map((f) => ({
            path: `${key}[${i}].${f}`,
            name: f,
            value: (item as Record<string, Json>)?.[f] ?? null,
          })),
        })),
      });
    } else {
      run.push({ path: key, name: key, value: data[key] ?? null });
    }
  }
  flush();
  return out;
}

/** Re-order the data's keys to match the template, for "Copy JSON". */
export function ordered(
  docType: DocType,
  data: Record<string, Json>,
): Record<string, Json> {
  const layout = LAYOUTS[docType];
  const out: Record<string, Json> = {};
  for (const key of layout.fields) {
    const list = layout.lists[key];
    const v = data[key] ?? null;
    out[key] =
      list && Array.isArray(v)
        ? v.map((item) =>
            Object.fromEntries(
              list.fields.map((f) => [
                f,
                (item as Record<string, Json>)?.[f] ?? null,
              ]),
            ),
          )
        : v;
  }
  return out;
}
