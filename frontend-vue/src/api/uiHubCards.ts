/**
 * @module api/uiHubCards
 * @description Declarative UI Hub cards, owned outside uCore.
 *
 * A product installs `$UDOS_HOME/ui-hub/cards/<id>.json` and uCore serves it at
 * `GET /api/ui-hub/cards`. Two consumers:
 *
 *   - the Dashboard renders the cards beside the built-in surfaces;
 *   - the router uses `matchCard` to send a card's path (`/social/…`) to the
 *     absolute origin it names, so a product gets a uCore URL without uCore
 *     learning a route per product.
 *
 * Nothing here knows what "social" is: the id, title, icon and target all come
 * from the installed document.
 */
import { UCORE_BASE } from "./base";

export interface UiHubCard {
  schema: string;
  id: string;
  title: string;
  description?: string;
  icon: string;
  color?: string;
  kind: "surface" | "external";
  route: string;
  aliases?: string[];
  target?: string;
  health?: { url?: string; method?: "GET" | "HEAD" };
  order?: number;
  section?: "apps" | "extensions";
  owner?: string;
  repository?: string;
}

export interface UiHubCardReport {
  cards: UiHubCard[];
  invalid: Array<{ file: string; problems: string[] }>;
  conflicts: Array<{ id: string; route: string; held_by: string }>;
  /**
   * True when the report never arrived (HTTP failure, timeout or an
   * unreachable backend). Distinct from "the backend answered and no cards
   * are installed": the dashboard names the unavailable lane instead of
   * silently showing built-ins only — the reviewer's "preview shows the
   * dashboard, no Social card appears" symptom.
   */
  unavailable?: boolean;
}

const EMPTY: UiHubCardReport = { cards: [], invalid: [], conflicts: [], unavailable: true };

/** Cards rarely change between page loads; a short cache keeps a 404 cheap. */
const CACHE_MS = 15_000;
let cached: { at: number; report: UiHubCardReport } | null = null;
let inflight: Promise<UiHubCardReport> | null = null;

export async function fetchUiHubCards(force = false): Promise<UiHubCardReport> {
  if (!force && cached && Date.now() - cached.at < CACHE_MS) return cached.report;
  if (inflight) return inflight;

  inflight = (async () => {
    try {
      const response = await fetch(`${UCORE_BASE}/api/ui-hub/cards`, {
        signal: AbortSignal.timeout(3000),
      });
      if (!response.ok) return { ...EMPTY, unavailable: true };
      const data = await response.json();
      const report: UiHubCardReport = {
        cards: Array.isArray(data?.cards) ? data.cards : [],
        invalid: Array.isArray(data?.invalid) ? data.invalid : [],
        conflicts: Array.isArray(data?.conflicts) ? data.conflicts : [],
        unavailable: false,
      };
      cached = { at: Date.now(), report };
      return report;
    } catch {
      // uCore unreachable or slow: the dashboard keeps its built-in cards,
      // but the report says so — never a silent empty lane.
      return { ...EMPTY, unavailable: true };
    } finally {
      inflight = null;
    }
  })();

  return inflight;
}

/** Forget the cache — used after an install or removal so the card appears at once. */
export function resetUiHubCardsCache(): void {
  cached = null;
  inflight = null;
}

function pathOf(route: string): string {
  return (route.split(/[?#]/)[0] || "/").replace(/\/+$/, "") || "/";
}

/**
 * The card that owns `path`, and what is left of the path after its route.
 *
 * Longest route wins, so a card at `/social/studio` is not swallowed by a card at
 * `/social`. A trailing segment boundary is required (`/social` matches
 * `/social/posts` but not `/socialite`).
 */
export function matchCard(
  cards: UiHubCard[],
  path: string,
): { card: UiHubCard; rest: string } | null {
  const target = pathOf(path);
  let best: { card: UiHubCard; rest: string } | null = null;

  for (const card of cards) {
    const routes = [card.route, ...(card.aliases || [])];
    for (const route of routes) {
      const base = pathOf(route);
      if (base === "/") continue;
      if (target !== base && !target.startsWith(`${base}/`)) continue;
      const rest = target.slice(base.length);
      if (!best || base.length > pathOf(best.card.route).length) {
        best = { card, rest };
      }
    }
  }

  return best;
}

/**
 * Where a card sends the browser, preserving the deep link.
 *
 * `/social/posts?tab=scheduled` on a card targeting `https://x.example` becomes
 * `https://x.example/posts?tab=scheduled`. The card's own route segment is
 * dropped: it exists so uCore can own the URL, not because the remote app serves
 * it.
 */
export function cardDestination(card: UiHubCard, rest: string, search = "", hash = ""): string {
  const base = (card.target || "").replace(/\/+$/, "");
  return `${base}${rest}${search}${hash}`;
}
