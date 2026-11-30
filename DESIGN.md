# Design system: reelhost

Approved 2026-11-30. The approved prototype is `design/reelhost-v1/prototype/index.html`, and the screen-by-screen spec is `design/reelhost-v1/DECISIONS.md`. This file is binding for every page.

## Product and audience

- Domain: self-hosted video hosting with HLS streaming, signed links and embeds.
- Users: course authors and small creators who upload and share their own videos, and viewers who watch through links and embeds. Desktop first for owners; phone and desktop for viewers.
- Usage context: owners manage a library in short sessions. Viewers watch for 10 to 40 minutes.
- Core jobs: upload a video and see that it is processing; find a video and its status; play it in good quality; hand out a link or an embed.
- Audience needs: readable status at a glance, plain-word errors, keyboard access to every player control, and numbers that do not jump while progress updates.

## Vibe

"A look with a mix of B" in the owner's words. Direction A (Screening room, close to Vimeo) gives the calm, light library and upload pages. Direction B (Media shelf, close to Plex) gives the dark, immersive watch page with a soft glow behind the player and poster depth. Built as a customised Bootstrap 5.3, not a different framework.

## Tokens

All colours are CSS variables. Light tokens sit on `:root`; dark tokens on `.rh-dark`, which wraps the watch page, the embed player, the expired-link page and any modal opened from them.

- Fonts: Manrope (Google Fonts) for everything; IBM Plex Mono for links, embed code and IDs.
- Type scale: 24 / 18 / 15 / 14 / 13 / 12. Weights 400, 500, 600, 800. Headings 800 with -0.01em tracking.
- Numbers: `font-variant-numeric: tabular-nums` on durations, views, sizes and progress. Dates as `26 Nov 2026`; views with `toLocaleString("en-MY")`.

| Token | Light | Dark | Use |
|---|---|---|---|
| `--rh-canvas` | #f6f6f4 | #111316 | Page background |
| `--rh-surface` | #ffffff | #1a1d22 | Navbar, cards, modals, inputs |
| `--rh-raised` | #ffffff | #23272e | Hover rows, chips |
| `--rh-text` | #16191d | #eef0f3 | Body text |
| `--rh-muted` | #5b636c | #9aa3ad | Labels, meta lines |
| `--rh-line` | #e2e3e0 | #2b3038 | Decorative dividers only |
| `--rh-control` | #7d848b | #6c737d | Borders of inputs, buttons, toggles, radios (3:1 or more) |
| `--rh-accent` | #c63f29 | #ff6f52 | Primary buttons, active tab, checked radio |
| `--rh-accent-bright` | #e8553e | #ff6f52 | Playhead, progress fill, focus outline |
| `--rh-on-accent` | #ffffff | #1a0a05 | Text on accent |
| `--rh-ok` / `-soft` | #1d7a46 / #dff3e7 | #6fd39a / #173426 | Ready |
| `--rh-warn` / `-soft` | #9a5800 / #fdefd9 | #f2b35b / #3a2a12 | Processing |
| `--rh-bad` / `-soft` | #b42318 / #fde4e1 | #ff8a7a / #3d1c18 | Failed, rejected |
| `--rh-idle` / `-soft` | #5b636c / #eceeec | #9aa3ad / #262a31 | Uploaded, queued |
| `--rh-bad-fill` / `--rh-on-bad` | #b42318 / #ffffff | #ff8a7a / #1a0a05 | Destructive buttons |

- Spacing: 4 / 8 / 12 / 16 / 24 / 32 / 48.
- Radius: sm 6, md 8, lg 12. Pills 999.
- Shadows: light cards `0 1px 2px rgba(16,24,40,.06), 0 1px 3px rgba(16,24,40,.08)`; dark posters `0 8px 20px rgba(0,0,0,.45)`; player `0 24px 60px rgba(0,0,0,.55)`.
- Overlays on video or posters: `rgba(17,19,22,.78)` scrim with #eef0f3 text.
- Density: comfortable. Controls are at least 40 px tall; inline targets at least 24 px.
- Icons: plain text glyphs in v1; no icon font.

## Components

- Navbar: surface background, brand `reel` + coral `host`, links with a 2 px coral underline on the active page, `+ Upload` primary button on the right. Below 576 px the links move to a second scrollable row.
- Buttons: `.btn-rh` primary (accent), `.btn-ghost` secondary (surface with control border), `.btn-bad` destructive. One primary button per area.
- Status pill: dot plus word, never colour alone (Ready, Uploaded, Queued, Processing N%, Failed, Rejected). The Processing dot pulses unless reduced motion is set.
- Segmented toggle (`.seg`): grid or list, expiry choices. `aria-pressed` on each button; no `overflow: hidden`.
- Poster card: `<article>` with the poster and title as links, status overlay on the poster, Retry as a separate button.
- List view: table inside a horizontal scroll wrapper; length, privacy and views columns hide below 576 px.
- Player: hls.js with a custom control bar. 24 px tall seek area (5 px track), sprite preview on hover and focus, quality menu (Auto plus each built rung) with full keyboard support.
- Modals: Bootstrap modals that take the tokens of the screen that opened them. Share modal has Link, Embed and Privacy tabs.
- Forms: real `<label for>` on every field, inline help with `aria-describedby`, errors in plain words next to the field.
- Focus: 3 px `--rh-accent-bright` outline with 2 px offset on every focusable element.

## Do / Don't

- Do keep one accent colour; status colours are reserved for status.
- Do write rejection and error messages that say how to fix the problem.
- Do disable sharing and embedding until a video is ready, with a line saying why.
- Do respect `prefers-reduced-motion`.
- Don't show internal paths, stack traces or ffmpeg command lines to users.
- Don't put interactive elements inside links.
- Don't use `--rh-line` for control borders; use `--rh-control`.
- Don't use Bootstrap's default blue anywhere.

## Decision log

- 2026-11-30 reelhost v1: light admin pages and a dark watch page, because owners manage in daylight UI while dark surroundings let the video lead (alternative: dark everywhere).
- 2026-11-30 reelhost v1: coral as the only accent, because amber would clash with the Processing colour (alternative: B's amber).
- 2026-11-30 reelhost v1: poster grid with a list toggle (layout 1C), because posters make lessons recognisable and the list helps compare views and dates (alternatives: grid only, table only).
- 2026-11-30 reelhost v1: share and embed in one tabbed modal (layout 2C), because it keeps the watch page clean and has room for the allowed-sites list (alternatives: inline panel, side panel).
- 2026-11-30 reelhost v1: quick single-file upload modal plus a multi-file Uploads page (layouts 3B and 3A), because single uploads should be fast and batches need per-file progress (alternative: page only).
- 2026-11-30 reelhost v1: fixed 15 critical and major accessibility and layout findings from agy's review before approval (phone nav, reflow, nested controls, menu keyboard support, dark modals, control contrast, focus, seek bar).

## Likes / Dislikes

- Likes: Vimeo and Plex; a customised Bootstrap 5 rather than stock Bootstrap.
- Dislikes: directions that only differ by colour (A and E looked too alike).
