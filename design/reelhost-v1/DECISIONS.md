# reelhost v1 design decisions

Status: approved by the owner on 2026-11-30.

- Prototype: `design/reelhost-v1/prototype/index.html` (open it in a browser; the dark bar at the bottom switches screens and states, and "Decisions" opens the reasoning panel). The bar and panel are prototype-only and are not built.
- Earlier exploration kept for reference: `directions/index.html` (five styles) and `wireframes/index.html` (layout options).
- Tokens, components and rules: `DESIGN.md` at the repo root.

Phase C (library, watch page, signed delivery), Phase D (embeds and API) and Phase E (landing page) build their pages to this file and the prototype.

## Approved layouts

| Screen | Layout | Notes |
|---|---|---|
| Library `/videos` | 1C: poster grid with a Grid / List toggle and a sort menu | Status sits on the poster. List view keeps title, status and actions on phones. |
| Watch `/watch/<id>` | Dark stage with the player, title and meta below, "In this library" rail on the right (stacks under on phones) | Share link, Embed, Edit details, Delete under the title. |
| Share and embed | 2C: one modal with Link, Embed and Privacy tabs | Share link opens the Link tab; Embed opens the Embed tab. |
| Upload | 3B quick modal for one file from `+ Upload`, plus 3A Uploads page for many files | The modal links to the Uploads page for batches. |
| Expired or tampered link | Dark full-page message | "Ask the owner for a new link." |

## Design decisions

| # | Decision | Why | Alternative | Trade-off |
|---|---|---|---|---|
| 1 | Light library and uploads; dark watch, embed and expired-link pages | Owners manage in daylight UI; dark surroundings make the video the brightest thing on screen | Dark everywhere | Two token sets to keep in step |
| 2 | Coral as the only accent (#c63f29 light, #ff6f52 dark) | Marks the primary action and playhead and stays apart from status colours | Amber | None material |
| 3 | Grid by default with a List toggle | Posters make lessons recognisable; the list compares views and dates | Grid only | Two layouts to build |
| 4 | Status on the poster (progress bar, failure reason, Retry) | The owner sees what needs action without opening each video | Status column only | Covers the poster while processing |
| 5 | Status pills carry a dot and a word | Colour is never the only signal | Icon only | None |
| 6 | Tabbed share modal | Clean watch page; room for allowed sites | Inline panel | Covers the video while open |
| 7 | Expiry as 1 hour, 1 day or 7 days with the exact end time shown | Matches the plan's 7-day cap; no date picker | Free date picker | Fewer choices |
| 8 | Two upload paths | Single uploads are fast; batches need per-file progress | Page only | Two entry points |
| 9 | Rejections in plain words with the fix | Owners correct the file without guessing | Generic error | None |
| 10 | Manrope with tabular numerals | Warm and modern; numbers do not jump | System fonts | One font request |
| 11 | Custom player bar with sprite preview and quality menu | Shows the plan's sprite and ladder as real features | Native controls | More code over hls.js |
| 12 | Delete names the video and what is lost | Deletion removes files and breaks embeds | Undo | One extra click |

## States to build

- Library: default, empty ("No videos yet" plus an Upload button), loading (grey poster placeholders), error (inline alert with Try again).
- Video status: Uploaded, Queued, Processing with a percentage, Ready, Failed with the reason and Retry.
- Watch while not ready: the player area shows the status over a dark scrim; meta shows the real status; Share and Embed are disabled with "Sharing and embeds open once the video is ready."
- Watch for a missing video: "Video not found" with a link back to the library.
- Uploads page rows: Uploading with bytes, Processing with the rung, Queued, Ready with Open, Rejected with the reason (too large, not a video, broken file).
- Quick upload modal: pick, uploading (closing asks "Stop this upload?"), done ("Done" and "Open video").
- Share modal: Copy changes to "Copied" for 2 seconds; privacy changes save at once with a "Saved" status line.
- Delete: confirm dialog naming the video.
- Embed on a site not in the list: the browser blocks the frame; the Embed tab explains the allowed-sites list.

## Accessibility requirements (verified in the prototype)

- No horizontal scrolling at 390 px on any screen or state.
- Every focusable element shows a 3 px focus outline.
- Quality menu: Arrow Up and Down, Home, End, Escape, outside click; focus returns to the menu button.
- Seek bar: 24 px tall target; Arrow keys seek 5 s, Home and End jump; preview shows on focus.
- Control borders and overlay text meet WCAG AA (3:1 for components, 4.5:1 for text).
- Every field has a real label; tabs and panels are linked with `aria-controls` and `aria-labelledby`.

## Open items (minor findings from agy's review, not yet in the prototype)

From `.orchestrate/reelhost-v1/agy-uiux-uat-report.md` (local, gitignored):

- Uploads page status pills stretch full width on phones.
- Library empty, loading and error states differ in chrome and counts.
- Player icons mix glyph styles.
- Domain remove buttons are under 24 px.
- Watch error overlay touches the screen edges on phones.
- `color-scheme: dark` is set on admin pages without dark admin tokens; either add dark admin tokens or remove it.
- The account avatar needs a menu with Log out.
- The Uploads page needs empty, loading and error states and a way to dismiss rejected files.
- `<main>` landmarks and labelled `<nav>` on every page; embed textarea height on phones; mock feedback for remaining static controls.

Build these during Phase C to E rather than reworking the prototype.

## Public pages (added 2026-11-30, owner decision)

Anonymous visitors get a dark, browsable site; owner pages keep the approved layouts above.

- Theme: public home, search results, channel pages and the watch page all use the `.rh-dark` tokens from `DESIGN.md`. No new colours.
- Navbar (public): brand, a search box (`role="search"`, labelled "Search videos"), and "Sign in". When the owner is logged in it also shows Library, Uploads and `+ Upload`.
- Home `/`: one intro line with links to the GitHub repo and About; a scrollable row of tag chips (All first, `aria-pressed` on the active chip); Newest and Most viewed as a segmented toggle; the same poster card as the library (poster link, title link, duration badge, channel name and views; no status pills, because only ready videos are public); 24 per page with "Load more".
- Search `/search?q=`: the same grid with "Results for "<query>"" as the heading and an empty state that suggests clearing the search.
- Watch page for viewers: the rail heading is "Up next"; Share, Embed, Edit details and Delete appear only for the owner. A credit line under the description shows creator, licence and source link when a video has them.
- Channel `/c/<channel>`: a header with the channel name and video count above the same grid.
- States: empty home ("No public videos yet"), search with no results, loading uses grey poster placeholders, an unknown channel shows the "not found" page.
- Layout rules: the same 390 px reflow, focus outlines, 24 px minimum targets and AA contrast requirements as the rest of the product.
