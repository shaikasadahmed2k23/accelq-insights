import { ChevronDown, Plus } from "lucide-react";
import { useState, type FormEvent } from "react";

import { ApiError } from "../api/client";
import { useCreateView, useSavedViews } from "../api/queries";
import type { SavedView } from "../api/types";
import { Dialog } from "../components/Dialog";
import { Popover } from "../components/Popover";
import { filtersFromView, toApiQuery } from "../filters/filters";
import { useFilters } from "../filters/useFilters";
import { useToast } from "../lib/toast";

/** Dropdown of saved views (GET /api/views) and "Save current view" (POST /api/views). */
export function SavedViews() {
  const { filters, replaceSearch } = useFilters();
  const views = useSavedViews(filters.tenant_id);
  const create = useCreateView(filters.tenant_id);
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [dialogOpen, setDialogOpen] = useState(false);
  const [name, setName] = useState("");

  const load = (view: SavedView) => {
    replaceSearch(filtersFromView(view.filters));
    setOpen(false);
    toast(`Loaded “${view.name}”`);
  };

  const save = async (event: FormEvent) => {
    event.preventDefault();
    const { tenant_id: _tenant, ...query } = toApiQuery(filters);
    await create.mutateAsync({ name: name.trim(), filters: query });
    setDialogOpen(false);
    setName("");
    toast("View saved");
  };

  const saveError = create.error instanceof ApiError && create.error.status === 409 ? "A view with this name already exists." : create.error?.message;

  return (
    <>
      <Popover
        open={open}
        onOpenChange={setOpen}
        align="right"
        className="w-72 py-1"
        trigger={
          <button
            type="button"
            aria-haspopup="menu"
            aria-expanded={open}
            onClick={() => setOpen(!open)}
            className="inline-flex h-9 items-center gap-2 rounded border border-border bg-surface px-3 text-[14px] text-text hover:bg-subtle"
          >
            Saved views
            <ChevronDown className="h-4 w-4 text-muted" aria-hidden />
          </button>
        }
      >
        <div role="menu" aria-label="Saved views">
          {views.isPending && <p className="px-3 py-2 text-[13px] text-muted">Loading…</p>}
          {views.isError && <p className="px-3 py-2 text-[13px] text-muted">Couldn't load saved views.</p>}
          {views.data?.data.length === 0 && <p className="px-3 py-2 text-[13px] text-muted">No saved views yet.</p>}
          {views.data?.data.map((view) => (
            <button
              key={view.id}
              type="button"
              role="menuitem"
              onClick={() => load(view)}
              className="block w-full truncate px-3 py-2 text-left text-[13px] text-text hover:bg-subtle"
            >
              {view.name}
            </button>
          ))}
          <div className="mt-1 border-t border-border pt-1">
            <button
              type="button"
              role="menuitem"
              onClick={() => {
                setOpen(false);
                create.reset();
                setDialogOpen(true);
              }}
              className="flex w-full items-center gap-2 px-3 py-2 text-left text-[13px] font-medium text-text hover:bg-subtle"
            >
              <Plus className="h-3.5 w-3.5" aria-hidden />
              Save current view
            </button>
          </div>
        </div>
      </Popover>

      <Dialog open={dialogOpen} title="Save current view" onClose={() => setDialogOpen(false)}>
        <form onSubmit={(e) => void save(e)} className="space-y-4">
          <label className="block space-y-1.5">
            <span className="text-[13px] font-medium">Name</span>
            <input
              autoFocus
              required
              maxLength={200}
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g. Payments – staging, last 30 days"
              className="h-9 w-full rounded border border-border px-3 text-[14px] outline-none focus:border-accent"
            />
          </label>
          <p className="text-[13px] text-muted">Saves the current date range and filters. Anyone with access can load it.</p>
          {saveError && (
            <p role="alert" className="text-[13px] text-fail">
              {saveError}
            </p>
          )}
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setDialogOpen(false)} className="h-9 rounded border border-border px-3.5 text-[14px] font-medium hover:bg-subtle">
              Cancel
            </button>
            <button
              type="submit"
              disabled={!name.trim() || create.isPending}
              className="h-9 rounded bg-accent px-3.5 text-[14px] font-medium text-white hover:bg-accent-hover disabled:bg-neutral"
            >
              {create.isPending ? "Saving…" : "Save view"}
            </button>
          </div>
        </form>
      </Dialog>
    </>
  );
}
