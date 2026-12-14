# Arcana, Gas & Waterworks Inc. — Website

Official website for AG&W Inc., deployed to [agw-game.com](https://agw-game.com) via GitHub Pages.

## Structure

- `src/` — Static site source (HTML, CSS, JS, assets)
- `.github/workflows/deploy.yml` — Auto-deploys `src/` to GitHub Pages on push to `main`

## Local Development

Open `src/index.html` in a browser, or serve it:

```bash
npx serve src
```

## Deployment

Push to `main` and GitHub Actions handles the rest. The `src/CNAME` file configures the custom domain.

### DNS Setup

Point `agw-game.com` to GitHub Pages:

| Type  | Name | Value                        |
|-------|------|------------------------------|
| A     | @    | 185.199.108.153              |
| A     | @    | 185.199.109.153              |
| A     | @    | 185.199.110.153              |
| A     | @    | 185.199.111.153              |
| CNAME | www  | shawnr.github.io             |

Then enable GitHub Pages in repo Settings > Pages > Source: GitHub Actions.

## Translations (English + Ukrainian)

The English pages in `src/` are the only pages anyone edits. `src/uk/` is
**generated**: never edit it by hand. Plan and decisions:
`agw-game/docs/UKRAINIAN_WEBSITE_PLAN.md` in the game repo.

```bash
python3 tools/l10n_site.py build          # after ANY change to an English page or a script's text
python3 tools/l10n_site.py check          # before every push; fails on anything missing or stale
python3 tools/l10n_site.py check --draft  # same, but untranslated text is only counted
python3 tools/l10n_site.py status --list  # what still needs translating, by page
```

Python 3.8+, no packages. `build` is safe to run any time; a second run changes nothing.

How it works:

- `build` cuts every English page into pieces (a paragraph, a heading, a
  table cell, an `alt` / `title` / `aria-label` / `placeholder`, the page
  title and meta descriptions), writes the list to `l10n/catalog.json`, and
  writes `src/uk/...` with each piece swapped for its translation from
  `l10n/uk.json`. A piece with no translation yet stays in English.
- Inline tags inside a piece become numbered placeholders: `See <1>the unlock
  table</1>.` A translation must keep the same placeholders (and any
  `{name}` slots); `check` fails if it doesn't.
- `l10n/uk.json` maps English text to Ukrainian. Changing an English
  sentence makes it a new piece: `check` then names the old translation as
  stale, and the new sentence as missing.
- Assets (images, CSS, JS, music, fonts) are not copied; the Ukrainian pages
  point back at the English ones.
- Text set by the scripts lives in each page's `<template id="l10n-js">`
  (`<p data-k="key">Text</p>`) and is read by `src/lang.js` (`window.agwT`).
  Each script lists the keys it uses in a `/* l10n keys: ... */` comment;
  `check` makes sure every page that loads the script has them. Plural forms
  Ukrainian needs beyond English's two go in `l10n/uk.json` as
  `"@fm.results.few"` / `"@fm.results.many"`.
- `translate="no"` on an element keeps it in English on every page (track
  titles, product names).
- `build` also keeps two marked blocks up to date in every page (English
  and Ukrainian): `<!-- l10n:head -->` (canonical, `hreflang`, `og:locale`)
  and `<!-- l10n:switch -->` (the language link). Place an empty
  `<!-- l10n:switch --><!-- /l10n:switch -->` pair where a new page's link
  should go; the head block is added on its own.
- Fonts: VT323 and Almendra have no Cyrillic, so Ukrainian pages use
  Terminus Bold (`src/assets/fonts/`, OFL) and Philosopher (`html:lang(uk)`
  in `style.css`).

Adding a page: write the English page, add the switch marker pair, run
`build`, translate the new pieces, run `check`.
