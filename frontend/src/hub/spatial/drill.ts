/**
 * drill.ts — the record-level drill-down contract.
 *
 * The owner's complaint, in their words: *"a click the drill down is worst than anything i ever
 * see it dosent drill down to the depth that i want"*. The audit's own operating-page test agrees
 * and counts it (`F-35`, `WP-07`): 39.1 % of clicks left the page, 21.2 % stayed and did nothing.
 *
 * What was wrong with the old pages was not styling. It was that a row had nowhere to go. A table
 * of "departments" listed a name and a status, and clicking it either navigated away or did
 * nothing, because the page had never been given the record the row was standing in for.
 *
 * This module is the answer, and its whole design is that **depth is unbounded**. A `DrillNode` is
 * a record; a record may contain records; nothing here caps how many levels a caller supplies. A
 * department opens to its agents, an agent to its actions, an action to its permission row, that row
 * to the exact reason it is refused, and the refusal to the source file and line that produces it.
 *
 * Everything here is pure: no React, no fetch, no clock. That keeps the traversal testable, and it
 * keeps the renderer honest — if a level is absent it is because the data does not have it, not
 * because a component decided not to show it.
 */

/** One field of a record. A value of `null` is *unknown* and renders as an em dash. */
export interface DrillField {
  readonly key: string;
  readonly label: string;
  /** `null` means the source did not answer. Never coerce it to `0` or `''`. */
  readonly value: string | number | boolean | null;
  /** Monospace, right-aligned. For ids, paths, digests, amounts. */
  readonly mono?: boolean;
  /** How to read the value, not what to paint it: `ok` / `warn` / `bad` / `muted`. */
  readonly tone?: 'ok' | 'warn' | 'bad' | 'muted';
  /** Where the number came from, shown on demand. Provenance travels with the value. */
  readonly source?: string;
}

/** An action that can be taken on a record, on this page. */
export interface DrillAction {
  readonly id: string;
  readonly label: string;
  /** Destructive actions are physically separated and confirm-gated by the inspector. */
  readonly destructive?: boolean;
  readonly disabledReason?: string;
  readonly run: () => void | Promise<void>;
}

export interface DrillNode {
  readonly id: string;
  readonly title: string;
  /** One line. Not a paragraph — this is a caption, not an explanation. */
  readonly subtitle?: string;
  /** `dept` / `agent` / `action` / `permission` / `event` / `field` … drives the icon and tone. */
  readonly kind?: string;
  readonly fields?: readonly DrillField[];
  readonly children?: readonly DrillNode[];
  /** A child list the inspector may load on expansion instead of up front. */
  readonly loadChildren?: () => Promise<readonly DrillNode[]>;
  readonly actions?: readonly DrillAction[];
  /** True when the record is a measured fact; false when it is declared but unverified. */
  readonly measured?: boolean;
  /** An explicit reason the record carries no further detail — shown where `children` would be. */
  readonly leafReason?: string;
}

/** A path from the root record to the record currently shown. */
export type DrillPath = readonly DrillNode[];

export const at = (path: DrillPath, index: number): DrillNode | undefined => path[index];

export const current = (path: DrillPath): DrillNode | undefined => path[path.length - 1];

/**
 * Descend into `child`, truncating any forward history.
 *
 * A drill-down that branched and then went back must not keep the abandoned branch: the browser's
 * back button would otherwise walk into a record the reader never chose.
 */
export function descend(path: DrillPath, child: DrillNode): DrillPath {
  return [...path, child];
}

/** Go back `n` levels. Going back past the root stops at the root. */
export function ascend(path: DrillPath, n = 1): DrillPath {
  return path.slice(0, Math.max(1, path.length - n));
}

/** The breadcrumb, root first. Always non-empty for a non-empty path. */
export function trail(path: DrillPath): readonly { node: DrillNode; index: number }[] {
  return path.map((node, index) => ({ node, index }));
}

/**
 * Every field across a path that has no value, with where it sits.
 *
 * The inspector renders these as a single "unmeasured" strip rather than scattering em dashes
 * through a table where they read as zeroes. Deduplicating by key is deliberate: the same field
 * missing at four levels is one gap, not four.
 */
export function gapsIn(path: DrillPath): readonly { key: string; label: string; level: number }[] {
  const seen = new Set<string>();
  const gaps: { key: string; label: string; level: number }[] = [];
  path.forEach((node, level) => {
    for (const field of node.fields ?? []) {
      if (field.value !== null && field.value !== undefined) continue;
      if (seen.has(field.key)) continue;
      seen.add(field.key);
      gaps.push({ key: field.key, label: field.label, level });
    }
  });
  return gaps;
}

/**
 * How deep the tree can go from a node, and how many records it holds.
 *
 * Used by the inspector's header ("4 levels · 27 records") so depth is a visible property rather
 * than something the reader discovers by clicking. `loadChildren` is counted as one unknown level.
 */
export function measure(node: DrillNode): { depth: number; records: number } {
  let depth = 0;
  let records = 0;
  const walk = (n: DrillNode, d: number): void => {
    records += 1;
    depth = Math.max(depth, d);
    for (const child of n.children ?? []) walk(child, d + 1);
    if (!n.children?.length && n.loadChildren) depth = Math.max(depth, d + 1);
  };
  walk(node, 1);
  return { depth, records };
}

/**
 * A stable, human-readable key for a path, usable in the URL.
 *
 * Ids are slugged rather than encoded so a pasted link stays legible; collisions within one level
 * are not possible because ids are unique per record in the adapters.
 */
export function pathKey(path: DrillPath): string {
  return path.map((n) => n.id.replace(/[^a-zA-Z0-9._-]+/g, '-')).join('/');
}

/** Inverse of `pathKey`, resolved against a known tree. Unknown segments stop the walk. */
export function resolvePath(root: DrillNode, key: string): DrillPath | null {
  const segments = key.split('/').filter(Boolean);
  if (!segments.length) return null;
  if (segments[0] !== root.id.replace(/[^a-zA-Z0-9._-]+/g, '-')) return null;
  const path: DrillNode[] = [root];
  for (const segment of segments.slice(1)) {
    const parent = path[path.length - 1];
    if (!parent) return null;
    const child = (parent.children ?? []).find((c) => c.id.replace(/[^a-zA-Z0-9._-]+/g, '-') === segment);
    if (!child) return null;
    path.push(child);
  }
  return path;
}

/**
 * The node's own records, as rows — for the level list beside the inspector.
 *
 * A node with `children` is navigable; a node without them is a leaf, and the inspector must say
 * why rather than showing an empty chevron. That distinction is the difference between a control
 * and a decoration, so it is computed here rather than in JSX.
 */
export function childrenOf(node: DrillNode): readonly DrillNode[] {
  return node.children ?? [];
}

export function hasDeeper(node: DrillNode): boolean {
  return childrenOf(node).length > 0 || Boolean(node.loadChildren);
}

/**
 * The payload, walked. Objects and arrays become records; a primitive becomes a record whose single
 * field is the value and whose floor says the walk ends because a value is not a collection.
 *
 * This is what gives every other adapter unbounded depth: the labels above can be checked against
 * the bytes the server actually sent, instead of being taken on trust.
 */
export function payloadTree(label: string, value: unknown, id: string, depth = 0): DrillNode {
  const kind = Array.isArray(value) ? 'array' : value === null ? 'null' : typeof value;
  const entries: [string, unknown][] = Array.isArray(value)
    ? value.map((item, index) => [String(index), item])
    : value && typeof value === 'object'
      ? Object.entries(value as Record<string, unknown>)
      : [];

  if (entries.length === 0) {
    // An empty collection is a real answer, and the sentence must say which one it is: an empty
    // array (zero records), an empty object (the source sent no fields), or a null (no answer).
    const emptyCollection = Array.isArray(value) || (typeof value === 'object' && value !== null);
    const subtitle = emptyCollection
      ? `${kind} · 0 ${kind === 'array' ? 'entries' : 'fields'} — an empty answer, not a failure`
      : kind === 'null'
        ? 'null — the source returned no value'
        : `${kind} · ${String(value)}`;
    return {
      id,
      title: label,
      subtitle,
      kind: 'value',
      measured: value !== null && value !== undefined,
      fields: [
        {
          key: 'value',
          label: 'value',
          value: value === null || value === undefined ? null : emptyCollection ? `${kind} · 0` : String(value),
          mono: true,
        },
      ],
      leafReason: emptyCollection
        ? 'The collection is empty. Zero records is an answer; a failed read is a different record and is marked as one.'
        : 'The walk ends here: this is a value, not a collection. A null is the source not answering, not a zero.',
    };
  }

  return {
    id,
    title: label,
    subtitle: `${kind === 'array' ? `${entries.length} entries` : `${entries.length} fields`}`,
    kind: 'record',
    measured: true,
    children: entries.map(([key, child]) => payloadTree(key, child, `${id}/${key}`, depth + 1)),
  };
}

