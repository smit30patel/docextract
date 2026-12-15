"use client";

import { useState } from "react";
import { toast } from "sonner";
import { Check, Loader2, Pencil, UserCheck, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ConfidenceBadge, ValidationIcon } from "@/components/confidence-badge";
import { cn } from "@/lib/utils";
import { updateField, type Job, type Json } from "@/lib/api";
import {
  displayValue,
  fieldLabel,
  parseInput,
  REVIEW_THRESHOLD,
} from "@/lib/format";
import {
  CHOICES,
  FIELD_HINTS,
  NUMBER_FIELDS,
  sections,
  type FieldRow,
} from "@/lib/fields";

interface Props {
  job: Job;
  editable: boolean;
  onlyFlagged: boolean;
  selected: string | null;
  onSelect: (path: string | null) => void;
  onUpdated: (job: Job) => void;
}

export function FieldsPanel({
  job,
  editable,
  onlyFlagged,
  selected,
  onSelect,
  onUpdated,
}: Props) {
  if (!job.data) return null;
  const flagged = new Set(job.needs_review);
  const failedChecks = (job.validation?.checks ?? []).filter((c) => !c.passed);
  const messagesFor = (path: string) =>
    failedChecks
      .filter((c) => c.fields.includes(path))
      .map((c) => c.message || c.rule);
  const visible = (row: FieldRow) => !onlyFlagged || flagged.has(row.path);

  const rowProps = (row: FieldRow) => ({
    row,
    job,
    editable,
    selected: selected === row.path,
    onSelect,
    onUpdated,
    messages: messagesFor(row.path),
  });

  return (
    <div className="space-y-5">
      {sections(job.document.doc_type, job.data).map((section) => {
        if (section.kind === "fields") {
          const rows = section.rows.filter(visible);
          if (!rows.length) return null;
          return (
            <div
              key={section.rows[0].path}
              className="divide-y rounded-lg border bg-card"
            >
              {rows.map((row) => (
                <FieldRowView key={row.path} {...rowProps(row)} />
              ))}
            </div>
          );
        }
        const items = section.items
          .map((it) => ({ ...it, rows: it.rows.filter(visible) }))
          .filter((it) => it.rows.length);
        if (!items.length && onlyFlagged) return null;
        return (
          <div key={section.key}>
            <h3 className="mb-2 text-sm font-medium">
              {section.label}{" "}
              <span className="font-normal text-muted-foreground">
                ({section.items.length})
              </span>
            </h3>
            {section.items.length === 0 && (
              <p className="rounded-lg border border-dashed p-3 text-sm text-muted-foreground">
                None found.
              </p>
            )}
            <div className="space-y-2">
              {items.map((item) => (
                <div
                  key={item.rows[0]?.path ?? item.title}
                  className="rounded-lg border bg-card"
                >
                  <div className="border-b bg-muted/40 px-3 py-1.5 text-xs font-medium text-muted-foreground">
                    {item.title}
                  </div>
                  <div className="divide-y">
                    {item.rows.map((row) => (
                      <FieldRowView key={row.path} {...rowProps(row)} compact />
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </div>
        );
      })}
      {onlyFlagged && flagged.size === 0 && (
        <p className="rounded-lg border border-dashed p-6 text-center text-sm text-muted-foreground">
          Nothing needs review: every field scored {REVIEW_THRESHOLD} or higher.
        </p>
      )}
    </div>
  );
}

function FieldRowView({
  row,
  job,
  editable,
  selected,
  onSelect,
  onUpdated,
  messages,
  compact = false,
}: {
  row: FieldRow;
  job: Job;
  editable: boolean;
  selected: boolean;
  onSelect: (path: string | null) => void;
  onUpdated: (job: Job) => void;
  messages: string[];
  compact?: boolean;
}) {
  const score = job.field_confidence?.[row.path];
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState("");
  const [saving, setSaving] = useState(false);
  const choices = CHOICES[row.name];
  const isNumber = NUMBER_FIELDS.has(row.name);

  function start() {
    onSelect(row.path);
    if (!editable) return;
    setDraft(row.value === null ? "" : String(row.value));
    setEditing(true);
  }

  async function save(raw: string = draft, confirm = false) {
    const value: Json = confirm
      ? row.value
      : parseInput(raw, isNumber ? 0 : "");
    if (!confirm && value === row.value) {
      setEditing(false);
      return;
    }
    setSaving(true);
    try {
      const updated = await updateField(job.id, row.path, value);
      onUpdated(updated);
      setEditing(false);
      const ok = updated.validation?.passed;
      toast.success(
        `${fieldLabel(row.path)} ${confirm ? "confirmed" : "updated"}`,
        {
          description: ok
            ? "All checks pass."
            : "Checks re-ran: see the red icons.",
        },
      );
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not save");
    } finally {
      setSaving(false);
    }
  }

  const flagged = score ? score.confidence < REVIEW_THRESHOLD : false;

  return (
    <div
      data-testid={`field-${row.path}`}
      data-flagged={flagged || undefined}
      className={cn(
        "group grid grid-cols-[minmax(0,9rem)_1fr_auto_auto] items-center gap-3 px-3",
        compact ? "py-1.5" : "py-2.5",
        selected && "bg-accent/60",
        flagged && !selected && "bg-red-50/40",
      )}
    >
      <span className="truncate text-sm text-muted-foreground" title={row.path}>
        {fieldLabel(row.path)}
      </span>

      {editing ? (
        <form
          className="flex items-center gap-1"
          onSubmit={(e) => {
            e.preventDefault();
            save();
          }}
        >
          {choices ? (
            <select
              autoFocus
              aria-label={fieldLabel(row.path)}
              className="h-8 flex-1 rounded-lg border bg-background px-2 text-sm"
              value={draft}
              onChange={(e) => {
                setDraft(e.target.value);
                save(e.target.value);
              }}
            >
              <option value="">(empty)</option>
              {choices.map((c) => (
                <option key={c}>{c}</option>
              ))}
            </select>
          ) : (
            <Input
              autoFocus
              aria-label={fieldLabel(row.path)}
              value={draft}
              inputMode={isNumber ? "decimal" : undefined}
              placeholder={FIELD_HINTS[row.name]}
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={(e) => e.key === "Escape" && setEditing(false)}
              className="h-8"
            />
          )}
          <Button
            type="submit"
            size="icon-sm"
            aria-label="Save"
            disabled={saving}
          >
            {saving ? <Loader2 className="animate-spin" /> : <Check />}
          </Button>
          <Button
            type="button"
            variant="ghost"
            size="icon-sm"
            aria-label="Cancel"
            onClick={() => setEditing(false)}
          >
            <X />
          </Button>
        </form>
      ) : (
        <button
          type="button"
          onClick={start}
          className={cn(
            "flex min-w-0 items-center gap-2 rounded-md py-0.5 text-left text-sm",
            editable && "hover:text-primary",
          )}
          title={editable ? "Click to edit" : undefined}
        >
          <span
            className={cn(
              "break-words",
              row.value === null && "text-muted-foreground",
            )}
          >
            {displayValue(row.value)}
          </span>
          {score?.human_verified ? (
            <UserCheck
              className="size-3.5 shrink-0 text-primary"
              aria-label="Edited by reviewer"
            />
          ) : null}
          {editable && (
            <Pencil className="size-3 shrink-0 text-muted-foreground opacity-0 group-hover:opacity-100" />
          )}
        </button>
      )}

      {flagged && editable && !editing ? (
        <div className="flex items-center gap-1.5">
          <Button
            size="xs"
            variant="outline"
            disabled={saving}
            onClick={() => save(draft, true)}
            title="The value is right: mark it as checked by a person"
          >
            {saving ? <Loader2 className="animate-spin" /> : <Check />} Confirm
          </Button>
          {score && <ConfidenceBadge score={score} />}
        </div>
      ) : score ? (
        <ConfidenceBadge score={score} />
      ) : (
        <span />
      )}
      {score ? (
        <ValidationIcon
          passes={score.passes_validation >= 1}
          messages={messages}
        />
      ) : (
        <span className="size-4" />
      )}
    </div>
  );
}
