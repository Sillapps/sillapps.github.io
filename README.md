# sillapps.github.io

The Sillapps site, served by GitHub Pages at https://sillapps.com (`CNAME`).
This repo is the **only source of truth** for every public page of the Sillapps apps:
the app repos (`~/Developer/sillapps-*`) keep no copy, they point here (their `CLAUDE.md`).

## Never move or rename

These URLs are used outside the site: keep them exactly where they are.

- `app-ads.txt`: authorized sellers for AdMob (`google.com, pub-9295141541441834, DIRECT, f08c47fec0942fa0`), must stay at https://sillapps.com/app-ads.txt.
- `ads.txt`: same line, for AdSense (site `sillapps.com` added on 2026-11-30 so the data sites `carburants`, `scioperi` and `energie.sillapps.com` can show ads). It validates the domain only: sillapps.com itself loads no ad code.
- `google13ee2aa53b0a0847.html`: Search Console verification. `robots.txt`, `sitemap.xml` (add every new page).
- `<app>/privacy.html` (and `privacidad.html`): privacy policy URLs declared in the Play Console.
- Data read by installed apps: `placa-hoy/rules.json`, `placa-hoy/rules-v2.json`, `beneficios/calendars.json`, and the calendar feeds `beneficios/agenda/**/*.ics` that iPhones subscribe to (written by `tool/build_calendars.py` of sillapps-beneficios).
- `neon-overload/download/`: redirect to Google Play, linked from outside.
- `eco-claims-pocket/`: legacy pages of Hora Barata's package (old name), online but unlisted.

## Layout

- `index.html`: neutral Sillapps home page, one card per app. Each card is themed like its app (`data-app` on the card).
- `<app>/`: app page (`index.html`), privacy policy, `icon-192.png`, `og.jpg` (share image), screenshots.
- `legal.html` (FR/ES/EN legal notice), `impressum.html` (German Impressum): neutral theme.
- `brand/index.html`: brand kit page (https://sillapps.com/brand/, noindex) listing every logo form with downloads; `brand/README.md` describes each file, `brand/sillapps-brand-kit.zip` has them all.
- `brand/`: Sillapps logo ("A2", chosen 2026-09-30): a white "S" of linked nodes on an ink square, the nodes in app colors (cyan, yellow, pink, green), with a light outline so the square stays visible on dark backgrounds. `mark.svg` (logo), `favicon.svg` (simplified for 16-32 px: thicker S, two nodes; also used for the small "Sillapps" pills), `mark-mono.svg` (one color), `mark-180.png` (apple-touch, full bleed), `mark-512.png` (structured data), `og.jpg` (home share image). `/favicon.ico` (16/32/48) at the root for browsers that ask for it. Name: "Sillapps" in Space Grotesk 700.
- `brand/play/`: Google Play developer page assets (`developer-icon-512.png`, `developer-header.jpg` 4096×2304), uploaded by hand in the Play Console.
- `brand/social/`: profile picture for YouTube, Instagram and TikTok (`avatar-1080.png`, full bleed, fits the round crop) and YouTube channel art (`youtube-banner-2560x1440.jpg`, text inside the 1546×423 safe area).
- `brand/badges/`: the official Google Play badges (en, es-419, es, de), unmodified, served from here so that showing a badge sends nothing to Google (the link to the store only opens on a click).
- `404.html`: page shown by GitHub Pages for any unknown URL (noindex).
- `fonts/`: the apps' fonts as subset woff2, declared in `fonts/fonts.css`. Served from here on purpose: no Google Fonts, so no visitor IP goes to a third party.
- `styles.css`: shared layout and components, then one theme per app.

## Themes

A page picks its app theme with `<html lang="…" data-app="<slug>">` and loads
`/fonts/fonts.css` then `/styles.css`. The `[data-app="<slug>"]` block of `styles.css` holds the app's
colors, fonts, radius, hero art (`--art`) and top stripe (`--stripe`), copied from the app's
`lib/src/core/theme.dart` (Neon Overload: `lib/shared/neon_palette.dart`; Fusecore: `lib/shared/ui/reactor_ui.dart`; Stelami: `lib/ink/ink.dart`; Cactolo: `lib/src/theme/theme.dart`). Without `data-app`,
the neutral Sillapps theme applies (light, dark when the device is dark).

Shared components: `.play-badge`, `.soon-badge`, `.chips`, `.shots`, `.shot-wide`, `.faq`,
`.feature-list`, `.data-table`, `.meta-card`, `.notice-card`, `.section`, `.stack`. The app icon sits at the
top right of every page (`.app-mark`). Bump `?v=` on both stylesheet links when `styles.css` changes.

## Generated pages

- `beneficios/<slug>/index.html` (Dia do Pagamento calendar pages): written by `beneficios/build_pages.py` from `beneficios/calendars.json`, rerun every hour by the same workflow (`scioperi-oggi.yml`), so they follow each new calendar and each payment day that passes. It also rewrites the `beneficios:pages` blocks of `beneficios/index.html` and `sitemap.xml`. Edit the script, not the HTML; slugs are permanent (`PUBLISHED_SLUGS` in `beneficios/test_build_pages.py`). Tests: `python3 -m unittest beneficios/test_build_pages.py`.
- `scioperi/index.html`: rebuilt every hour by `scioperi/build_oggi.py` (`.github/workflows/scioperi-oggi.yml`). Edit the script, not the HTML. The MIT list answers only from Italy: the page and `push/scioperi.py` read it through the Cloudflare Worker `scioperi-relay` (account sillapps.pro, placement AWS eu-south-1 = Milan, two fixed URLs only), see `RELAY` in the script.
- `placa-hoy/<city>/index.html`, the city list of `placa-hoy/index.html` and the city block of `sitemap.xml`: `python3 placa-hoy/build_pages.py` (also run every hour by the same workflow, which drops the periods that ended).
- `fuel-alert/turkiye/**`, `fuel-alert/thailand/**`, `fuel-alert/malaysia/` (Pompada's fuel price pages, in Turkish, Thai and Malay), the `fuel-alert:pages` blocks of `fuel-alert/index.html` and `sitemap.xml`: `python3 fuel-alert/build_pages.py` (EPDK, PTT OR, Bangchak, data.gov.my; about 6 minutes), run three times a day by `.github/workflows/fuel-alert-prices.yml`. A source that fails leaves its pages as they were. Edit the script, not the HTML; slugs are permanent. Style: `fuel-alert/prices.css` (bump its `?v=` in the script's `CSS`). Tests: `python3 -m unittest fuel-alert/test_build_pages.py`.
- `<lastmod>` of the other `sitemap.xml` URLs: `python3 tools/sitemap_lastmod.py` after changing a page (date of the page's last commit, or today if uncommitted). Google only trusts `lastmod` when it is accurate.
- Links to an app page from its own folder use `./`, never `index.html` (Google indexed `hora-barata/index.html` as a duplicate of `/hora-barata/`).

## Push

`push/`: server side of the apps' push alerts (Firebase Cloud Messaging topics, project sillapps-push, 0 $), sent by scheduled workflows (`push-fuel-wa.yml`). See `push/README.md`. The workflows authenticate with Workload Identity Federation (`push/setup_wif.sh`, run once): no key in the repo or its secrets.

## Local preview

```bash
python3 -m http.server 8765 --bind 127.0.0.1
```
