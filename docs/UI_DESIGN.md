# UI Design Guidelines (`docs/UI_DESIGN.md`)
## Project: Menu Design

Result of the UI polish pass (Slice S43, "unslop" method): every size, color, word and icon is deliberate, features and layout are unchanged. The rules below are enforced where possible by `frontend/src/designRules.test.ts`.

## 1. Direction
- **Product**: weekly meal planning for a family, based on tastes and attendance.
- **Character**: warm, orderly, readable at a glance (also from a phone, in the kitchen).
- **World**: home kitchen, notebook of recipes. It shows in the warm neutral ramp, not in tinted surfaces.
- **Moments (where color lives)**: the user-chosen brand color (accent), dish tags and status chips, the compatibility indicator. Everything else is neutral.
- **Signature**: the compatibility status dot (`CompatibilityStatus.tsx`): amber = a diner dislikes the dish, green = loved by all, grey = fine. Used only for compatibility.

## 2. Tokens
| Area | Rule |
| :--- | :--- |
| Neutrals | Tailwind `slate` is overridden in `frontend/tailwind.config.js` with a warm neutral ramp (50 `#f9f8f6` … 950 `#12110f`). Three text roles: `slate-900` primary, `slate-600/500` secondary, `slate-400` muted. |
| Accent | `brand-*` CSS variables (user theme, S19). Used for the primary action, the selection and links, not for chrome or icons. |
| Font | Figtree Variable (`@fontsource-variable/figtree`, self-hosted, bundled by Vite; no external request), system font fallback. Tabular figures on by default (`index.css`). |
| Type scale | Minimum 12px (`text-xs`). Weights 400/500; 600 (`font-semibold`) only for titles. No uppercase or tracked labels, no italic, no `bold`. |
| Spacing | 4px grid: use Tailwind steps `0.5, 1, 2, 3, 4, 5, 6, 8…`; no `1.5/2.5/3.5` steps and no off-grid `[Npx]` values (multiple of 4) on paddings, margins, gaps, positions (`inset`, `top`…) and sizes (`w`, `h`, min/max). Tokens with a `print:` variant (in any position, e.g. `md:print:`) keep their own print sizes. |
| Icons | `lucide-react` only, 16px (`w-4 h-4`) in controls, 12px inline in dense meta text, text color of the surrounding role. No emoji or text glyphs (`✕ ✓ ➔ >>`) as icons, in code or in i18n strings. |
| Radius | Controls `rounded-md`, cards `rounded-lg`/`rounded-xl`, pills `rounded-full`. Inner radius = outer radius − padding. |
| Surfaces | White cards on `slate-50`, hairline borders (`slate-200`). No hue gradients, no colored shadows, no backdrop blur. |
| Motion | `transition-colors` (or a named property list) only; no `transition-all`, no `hover:scale-*`, no looping animation except the loading spinner. |
| Password fields | Every password input is a `PasswordInput` (eye button to show or hide the text, state per field, #166); a raw `type="password"` fails `designRules.test.ts`. |
| Failed actions | A failed save, delete or load never ends in `console.error` alone: call `reportError(context, err)` (`src/notify.ts`), which logs and shows a dismissible alert (`ErrorToast`, closes after 10 s). Places that already show their own feedback (form error, inline state) keep it. A failed data load shows the banner with Try again (#156) |
| Copy | No exclamation marks, no emoji (pictographs, flags and symbols such as ⏳ included: a loading state uses the `Loader2` icon), no trailing period on short labels; confirmations are never the browser's own `window.confirm` but the in-app dialog of `useConfirm` (`src/useConfirm.tsx`: title, message, Cancel, and a red Delete button for destructive actions; focus starts on Cancel; enforced by `designRules.test.ts`); `confirm`/`alert` texts and fallback strings (`err.message || t('...')`, never `|| 'Save failed'`) come from the locale files like any other string (#129, #133). Messages sent by the backend (`services/compatibility.py`) follow the same rule. |
| Modals | The panel of every modal (full-screen `fixed inset-0` overlay with a `bg-slate-900/NN` backdrop) has `role="dialog"`, `aria-modal="true"` and a name: `aria-labelledby` pointing to the `id` of its title (`aria-label` when it has no visible title); title ids are unique across the app. `designRules.test.ts` recognizes an overlay only by a literal `className` string and a `bg-slate-900/NN` backdrop: keep new modals on that pattern. Tests find modals with `getByRole('dialog', { name })`, not by class (#124). Keyboard behaviour comes from `useModalDialog(panelRef, { open, onClose, closeDisabled })` (`frontend/src/useModalDialog.ts`), one call per dialog: focus moves in on open, Tab stays inside, Esc closes unless `closeDisabled` (a save or import in progress; the modal's X and Cancel are disabled by the same flag), focus returns to the opener; only the topmost dialog handles keys. A modal opened from another one is portaled to `document.body` (`TagColorPicker`, `ThemeSelector`). The login gate (`AuthModal`) has no `onClose`, so Esc does nothing there (#127). A modal with a second step inside it (the quick create form of the slot dish picker) maps Esc to that step's Cancel: back to the first step with focus on its search field, a second Esc closes (#134); the step keeps its draft until the modal closes (#138). |

## 3. How to verify a change
1. `cd frontend && npm test` (includes `designRules.test.ts`), `npm run typecheck`, `npm run lint`.
2. Look at it in the browser: Today's Table, Meal Plan, Recipe Catalog, Family, at 1440px and 390px; check print preview of the Meal Plan after touching `print:` classes.

## 3b. Navigation (#179)

- One list of entries, in `SideNav`: **Views** (Today's Table, Meal Plan), **Configuration** (Recipe Catalog, Family Members, Default Attendance), **Settings** (Theme, Language, Change Password; each of Theme and Language opens its own dialog, so a longer language list scrolls instead of growing the panel) and Log Out apart. The header (`Navbar`) only holds the panel toggle, the brand, the household and the signed-in user.
- Desktop (>= `md`): a collapsible left column, open by default; the choice is kept in `localStorage` (`menu_design_nav_open`), except that every login (not a session restored by refresh) starts with the panel closed. Languages are listed in `SUPPORTED_LANGUAGES` (`LanguageSelector.tsx`), each by its own name. Mobile: closed overlay opened by the hamburger, a modal dialog (focus kept inside, Esc, backdrop, scroll lock) closed on every selection.
- Keyboard: Ctrl+B (Cmd+B on Mac) toggles the desktop panel; it is ignored while a dialog is open (Esc belongs to the dialogs) and below `md`. The header toggle carries `aria-keyshortcuts` and the shortcut in its tooltip.
- Colours: the panel is `bg-brand-800` (never the extremes 50/900) with `brand-100` entries and captions, white on hover and for the active entry, which sits on a translucent white pill (`bg-white/[0.08]`). `themeUtils.contrast.test.ts` checks AA (4.5) for every theme preset and several custom colours; a pure yellow custom colour is a known exception.
- The panel and the header are `print:hidden`. The backdrop uses `bg-slate-800/40`, not `bg-slate-900/NN`, because the modal-overlay rule in `designRules.test.ts` reserves the latter for dialogs wrapped in an overlay `div`.

## 4. Out of scope (possible follow-ups)
- Replacing the repeated inline class strings with shared components (Button, Badge, Card): `CalendarView.tsx` (2.5k lines) and `DishesView.tsx` still repeat them.
- Dark theme.
- Accessibility audit (keyboard focus rings, contrast of user-chosen brand colors): see #75.
