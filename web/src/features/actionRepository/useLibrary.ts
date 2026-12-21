"use client";

import { useQuery } from "@tanstack/react-query";

import { getAction, listGenericActions, type Action } from "@/lib/actionsClient";

/** The feed changes at most every few minutes (docs/actions.md). */
const STALE_MS = 5 * 60_000;

/** The public repository's actions: generic ones, in generic wording. */
export function useLibrary() {
  return useQuery({
    queryKey: ["actions", "generic"],
    queryFn: ({ signal }) => listGenericActions(signal),
    staleTime: STALE_MS,
    select: (list) => list.items,
  });
}

/** One action, shown from the list's copy at once when the list is loaded. */
export function useLibraryAction(id: string) {
  const library = useLibrary();
  const listed = library.data?.find((action) => action.id === id);
  const single = useQuery({
    queryKey: ["actions", "generic", id],
    queryFn: ({ signal }) => getAction(id, signal),
    staleTime: STALE_MS,
    enabled: !listed && !library.isPending,
  });
  const action: Action | null | undefined = listed ?? single.data;
  return {
    action,
    loading: action === undefined && (library.isPending || single.isPending),
    error: action === undefined && single.isError,
    next: nextOf(library.data ?? [], id),
  };
}

function nextOf(actions: Action[], id: string): Action | null {
  const index = actions.findIndex((action) => action.id === id);
  return index < 0 || actions.length < 2 ? null : actions[(index + 1) % actions.length];
}
