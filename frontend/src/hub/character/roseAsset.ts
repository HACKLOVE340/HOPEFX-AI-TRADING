/**
 * Rose — the presence character (owner choice 2026-11-30; ADR 0066, CC0 VRM first).
 *
 * The file is not committed (2.4 MB, over the large-file limit). It is fetched
 * by `python scripts/fetch_presence_character.py` into
 * `frontend/public/presence/rose.vrm` (gitignored) and served at `url`. The
 * loader re-checks this sha256 and the file's own CC0 licence before parsing,
 * so a swapped or re-licensed file is refused rather than drawn.
 *
 * The same pin lives in the fetch script; `tests/unit/test_presence_character_asset_is_pinned.py`
 * holds them equal.
 */

export interface CharacterAsset {
  name: string;
  /** Where the browser fetches it on this host. */
  url: string;
  /** Where it was downloaded from. */
  sourceUrl: string;
  sha256: string;
  size: number;
  licence: 'CC0-1.0';
  author: string;
  collection: string;
  registry: string;
}

export const ROSE: CharacterAsset = {
  name: 'Rose',
  url: '/presence/rose.vrm',
  sourceUrl: 'https://arweave.net/raw/Ea1KXujzJatQgCFSMzGOzp_UtHqB1pyia--U3AtkMAY',
  sha256: '8e44e5638ffdf935e5d6fa990aa6cba428269f342f2db024c2961ee286a41e5f', // pragma: allowlist secret
  size: 2_400_964,
  licence: 'CC0-1.0',
  author: 'Polygonal Mind',
  collection: '100Avatars Round 1 (100avatars-r1)',
  registry: 'https://www.opensourceavatars.com',
};
