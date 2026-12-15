---
name: HotspotZone Portal
description: Captive portal for a paid Wi-Fi hotspot with bKash checkout
colors:
  hotspot-green: "#0b6e4f"
  hotspot-green-deep: "#07543c"
  signal-green: "#2e7d32"
  amber-ink: "#8d6e00"
  brick-red: "#c62828"
  paper-canvas: "#f5f8f6"
  card-white: "#ffffff"
  ink: "#10231c"
  muted-slate: "#4c5f57"
  hairline: "#dbe5df"
typography:
  display:
    fontFamily: "system-ui, -apple-system, Segoe UI, Roboto, sans-serif"
    fontSize: "1.35rem"
    fontWeight: 700
    lineHeight: 1.2
  title:
    fontFamily: "system-ui, -apple-system, Segoe UI, Roboto, sans-serif"
    fontSize: "1.05rem"
    fontWeight: 600
    lineHeight: 1.3
  body:
    fontFamily: "system-ui, -apple-system, Segoe UI, Roboto, sans-serif"
    fontSize: "1rem"
    fontWeight: 400
    lineHeight: 1.5
  label:
    fontFamily: "system-ui, -apple-system, Segoe UI, Roboto, sans-serif"
    fontSize: "0.9rem"
    fontWeight: 600
    lineHeight: 1.2
  lede:
    fontFamily: "system-ui, -apple-system, Segoe UI, Roboto, sans-serif"
    fontSize: "0.95rem"
    fontWeight: 400
    lineHeight: 1.5
  meta:
    fontFamily: "system-ui, -apple-system, Segoe UI, Roboto, sans-serif"
    fontSize: "0.88rem"
    fontWeight: 400
    lineHeight: 1.4
  micro:
    fontFamily: "system-ui, -apple-system, Segoe UI, Roboto, sans-serif"
    fontSize: "0.8rem"
    fontWeight: 600
    lineHeight: 1.2
rounded:
  card: "14px"
  control: "10px"
  mark: "12px"
  pill: "999px"
spacing:
  xs: "4px"
  sm: "8px"
  md: "16px"
  lg: "24px"
components:
  button-primary:
    backgroundColor: "{colors.hotspot-green}"
    textColor: "{colors.card-white}"
    rounded: "{rounded.control}"
    padding: "12px 16px"
    height: "48px"
  button-primary-hover:
    backgroundColor: "{colors.hotspot-green-deep}"
  button-secondary:
    backgroundColor: "transparent"
    textColor: "{colors.ink}"
    rounded: "{rounded.control}"
    padding: "12px 16px"
    height: "48px"
  card:
    backgroundColor: "{colors.card-white}"
    rounded: "{rounded.card}"
    padding: "18px"
  input:
    backgroundColor: "{colors.card-white}"
    textColor: "{colors.ink}"
    rounded: "{rounded.control}"
    padding: "12px 14px"
    height: "48px"
---

# Design System: HotspotZone Portal

## Overview

**Creative North Star: "The Corner Kiosk"**

A small, honest counter: the customer walks up with a phone, sees the prices plainly, pays, and gets exactly what was paid for. The interface is one narrow column with one decision per screen, readable in daylight and forgiving on a cheap phone.

This system refines the incumbent portal rather than replacing it. The calm green accent, system sans-serif and flat hairline cards stay; hierarchy, states and accessibility improve. There is no imagery, because a captive portal must load with no internet and no external assets.

**Key Characteristics:**
- One column, at most 460px wide, phone-first and centred on desktop.
- Flat surfaces separated by 1px hairlines, never by shadows.
- One green accent; status colours only for status.
- System fonts only, so the page renders before any payment page is reachable.
- Large touch targets (≥40px, 48px for primary controls) and visible focus.

## Colors

Quiet, paper-like neutrals with a single green voice and three status inks.

### Primary
- **Hotspot Green** (#0b6e4f): the brand mark, primary buttons, prices and links. Hover deepens to **Hotspot Green Deep** (#07543c).

### Secondary
- **Signal Green** (#2e7d32): the connected state and positive messages.
- **Amber Ink** (#8d6e00): a package that is active but whose device is not connected, and payment-review notices.
- **Brick Red** (#c62828): errors only.

### Neutral
- **Paper Canvas** (#f5f8f6): the page behind the cards.
- **Card White** (#ffffff): every card and input surface.
- **Ink** (#10231c): headings and primary text.
- **Muted Slate** (#4c5f57): secondary text and metadata (≥4.5:1 on both neutrals).
- **Hairline** (#dbe5df): borders and dividers.

### Named Rules
**The One Accent Rule.** Green is the only decorative colour. Success, warning and danger colours appear only to describe a state, never to decorate.

**The Dark Counter Rule.** In dark mode the canvas becomes #0c1512, the card #14201c, the ink #e9f2ee, the muted text #a7b8b1, the hairline #2a3a34; the accent lightens to #5fd0a6 with #062018 text on it. Contrast holds in both themes.

## Typography

**Display / Body / Label Fonts:** the platform UI stack (`system-ui, -apple-system, "Segoe UI", Roboto, sans-serif`), with no webfont: the captive portal must be readable before the internet is available.

### Hierarchy
- **Display** (700, 1.35rem, 1.2): the HotspotZone brand line only.
- **Title** (600, 1.05rem, 1.3): card headings such as "Sign in" and "Buy a package".
- **Body** (400, 1rem, 1.5): descriptions, status text and messages; measure stays well under 75ch.
- **Label** (600, 0.9rem, 1.2): form labels and small button text.
- **Meta** (400, 0.88rem): package duration, "signed in as" and other secondary lines.
- **Price** (700, 1rem, tabular numerals): the taka amount, always with ৳.

### Named Rules
**The 16px Input Rule.** Inputs are at least 16px, because iOS zooms the page when a smaller field gets focus.

## Layout

A single column with `max-width: 460px`, centred, page padding `20px 16px 40px`. Cards stack with a 14px gap and 18px inner padding. The spacing rhythm is 4 / 8 / 16 / 24px; more space above a heading than below it. There are no breakpoints: the same layout simply narrows to the phone and stays centred on desktop.

## Elevation & Depth

Flat by intent. There are no shadows anywhere; depth comes from the hairline border and the Card White surface sitting on Paper Canvas.

**Shadow Vocabulary:** none.

### Named Rules
**The Paper Rule.** If two elements need a shadow to be told apart, fix the layout or the contrast instead.

## Shapes

Cards are 14px rounded rectangles with a 1px Hairline border. Controls are 10px rounded. Status pills are fully round (999px). The brand mark is a 44px square with a 12px radius. Nothing is clipped or overlapped.

## Components

**Buttons.** Primary: Hotspot Green fill, white text, 48px tall, 10px radius, full width in a card; hover deepens, active nudges down 1px, disabled drops to 55% opacity with a not-allowed cursor. Secondary: transparent with a hairline border and Ink text. Link button: underlined muted text for "Log out".

**Inputs.** Card White, 1px Hairline, 10px radius, 48px tall, 16px text. Focus shows a 2px Hotspot Green outline offset by 2px, never a removed outline.

**Cards.** Card White, 1px Hairline, 14px radius, 18px padding. Never nest a card inside a card.

**Status Pill.** A round chip with an 8px dot, a hairline border and a short label: "Connected" (Signal Green), "Package active" (Amber Ink), "No package" (Muted Slate).

**Package Row.** A hairline-separated row: name and price on one baseline, then duration and the bKash button. Prices use tabular numerals.

**Messages.** Inline text under the action that caused it, `aria-live="polite"`, tinted with the status ink. Errors name the problem and what to do next.

## Do's and Don'ts

### Do:
- **Do** keep every interactive target at least 40px, 48px for primary controls.
- **Do** use ৳ with a tabular numeral price wherever money appears.
- **Do** show hover, focus-visible, active, disabled, loading, error and empty states.
- **Do** keep the page functional with no external requests: inline CSS, JS, SVG and system fonts only.
- **Do** hold 4.5:1 for body text and 3:1 for large text in both themes.

### Don't:
- **Don't** add shadows, gradients, glass or nested cards.
- **Don't** use emoji or Unicode glyphs as icons; draw a consistent 2px-stroke SVG.
- **Don't** put a kicker or eyebrow above a heading.
- **Don't** use grey text on a coloured surface; tint from the surface hue.
- **Don't** add a second navigation for the same destination.
