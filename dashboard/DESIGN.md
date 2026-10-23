---
name: JellyPanel
description: Monochrome operational dashboard with restrained glass surfaces and native controls.
colors:
  bg: "#080808"
  surface: "#191919"
  text: "#f5f5f5"
  muted: "#ababab"
  line: "rgb(255 255 255 / .13)"
  accent: "#f0f0f0"
  selected-text: "#151515"
  glass: "rgb(24 24 24 / .56)"
  control: "rgb(255 255 255 / .065)"
  surface-2: "rgb(255 255 255 / .075)"
  accent-bg: "rgb(255 255 255 / .08)"
  edge: "rgb(255 255 255 / .075)"
  reflection: "rgb(255 255 255 / .07)"
  light-bg: "#e9e9e9"
  light-surface: "#f7f7f7"
  light-text: "#151515"
  light-muted: "#5c5c5c"
  light-line: "rgb(0 0 0 / .12)"
  light-accent: "#202020"
  light-selected-text: "#fff"
  light-glass: "rgb(255 255 255 / .64)"
  light-control: "rgb(255 255 255 / .42)"
  light-surface-2: "rgb(0 0 0 / .045)"
  light-accent-bg: "rgb(0 0 0 / .055)"
  light-edge: "rgb(255 255 255 / .85)"
  light-reflection: "rgb(255 255 255 / .65)"
typography:
  headline:
    fontFamily: '-apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif'
    fontSize: "clamp(32px, 3.1vw, 44px)"
    fontWeight: 600
    lineHeight: 1.13
    letterSpacing: "-.03em"
  title:
    fontFamily: '-apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif'
    fontSize: "18px"
    fontWeight: 600
    lineHeight: 1.35
    letterSpacing: "-.02em"
  body:
    fontFamily: '-apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif'
    fontSize: "14px"
    lineHeight: 1.6
    letterSpacing: "0"
  label:
    fontFamily: '-apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif'
    fontSize: "12px"
    lineHeight: 1.65
  metric:
    fontFamily: '-apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif'
    fontSize: "clamp(32px, 2.8vw, 40px)"
    fontWeight: 550
    lineHeight: 1.16
    letterSpacing: "-.03em"
rounded:
  badge: "7px"
  field: "10px"
  control: "12px"
  control-surface: "16px"
  mobile-panel: "18px"
  surface: "20px"
spacing:
  compact: "8px"
  control-gap: "12px"
  group-gap: "16px"
  section-gap: "20px"
  block-gap: "24px"
  surface-inset: "28px"
components:
  button-primary:
    backgroundColor: "{colors.accent}"
    textColor: "{colors.selected-text}"
    rounded: "{rounded.control}"
    padding: "9px 15px"
    height: "42px"
  button-subtle:
    backgroundColor: "{colors.control}"
    textColor: "{colors.text}"
    rounded: "{rounded.control}"
    padding: "9px 15px"
    height: "42px"
  button-danger:
    backgroundColor: "rgb(255 255 255 / .13)"
    textColor: "#fff"
    rounded: "{rounded.control}"
    padding: "9px 15px"
    height: "42px"
  field:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.text}"
    rounded: "{rounded.field}"
    padding: "10px 12px"
    height: "44px"
  control-surface:
    backgroundColor: "{colors.glass}"
    textColor: "{colors.text}"
    rounded: "{rounded.control-surface}"
    padding: "28px"
  badge:
    textColor: "{colors.text}"
    rounded: "{rounded.badge}"
    padding: "5px 8px"
  chip-active:
    backgroundColor: "{colors.accent}"
    textColor: "{colors.selected-text}"
    rounded: "{rounded.control}"
    padding: "7px 12px"
---

# Design System: JellyPanel

## Overview

**Creative North Star: "JellyPanel control center"**

This is the descriptive record of the existing dashboard, not a new visual identity. The incumbent interface uses neutral black and white, system typography, restrained translucent surfaces, and native operational controls. It supports Turkish administration on desktop and phone.

Dense information is organized with headings, quiet metadata, separators, and explicit state labels. Its light appearance reverses the neutral hierarchy while retaining the same component geometry. This document applies to dashboard/ only; the root Akış application has a separate design system.

**Key Characteristics:**
- Monochrome dark and light appearances.
- System typography with tabular operational numbers.
- Rounded containers and line-separated records.
- Explicit timestamps, evidence, and missing-data states.
- Desktop sidebar and mobile bottom navigation.

Evidence: ui/dashboard.html, ui/dashboard.css, ui/control-center.css, and ui/control-center.js; reconciled with the nine dashboard review PNGs in ../.impeccable/review/dashboard/. PRODUCT.md and the surface contract confirm preservation of the incumbent system.

## Colors

The palette uses neutral brightness and opacity rather than a chromatic accent.

### Primary

The accent and selected-text tokens provide inverse foreground/background pairs for primary actions, selected filters, and user chat messages. Active navigation uses a neutral gradient with opposite text in each appearance.

### Neutral

Background, surface, glass, and control distinguish the page, opaque fallback, translucent container, and interactive fill. Text and muted separate primary information from supporting metadata. Line separates rows and outlines fields; edge and reflection provide restrained material highlights.

Light-prefixed tokens record the existing light-theme replacements for the corresponding default tokens. Source CSS keeps the same custom-property names and replaces their values under the light-theme attribute.

**The Monochrome Status Rule.** Communicate status with explicit words and supporting symbols; the incumbent success, warning, and danger variables are neutral shades, not green, amber, and red hues.

## Typography

**Display and Body Font:** Native system stack, including Segoe UI on Windows. There is no separately selected display face or imported web font.

The ramp is compact: captions and controls below ordinary body text, restrained section headings, a larger page heading, and prominent resource values. The system typeface is an incumbent compatibility choice, not a recommendation for a new visual world.

### Hierarchy

- **Headline:** Responsive page title; balanced wrapping.
- **Title:** Existing panel heading role; smaller on phones. Extended control-center headings use the observed adjacent size (19px desktop, 17px mobile toolbar).
- **Body:** General interface text. Record explanations and introductions commonly step down to (13px), with line heights around (1.7–1.8).
- **Label:** Field labels and metadata. Table headings and badges use (11px); record titles use (15px).
- **Metric:** Large resource values; phone values resolve to (32px). Units remain smaller and quieter.

**The Stable Numbers Rule.** Use tabular numbers for metrics, timestamps, durations, tables, and evidence facts, as the shipped dashboard does.

## Layout

The desktop workspace sits beside a fixed, independently scrollable sidebar. The incumbent wide sidebar is (218px); narrower layouts reduce it around (1100px) and collapse it to an icon rail at (850px). The workspace maximum width is (1800px). The mobile transition at (650px) removes the side margin and uses page gutters of (18px).

Control-center summaries use three columns, weighted (1.2fr / 1fr / 1fr), with (28px) gaps. At (900px) they stack with separator lines. Dedicated operational sections use full-width containers; incident and audit records flow as line-separated rows rather than nested cards.

Maintenance fields form two columns with a maximum form width of (740px), becoming one column on phones. Control-center surfaces reduce padding from (28px) to (23px) at (900px), then (20px 16px) at (650px). Field text increases to (16px) on phones. Wide tables preserve columns using horizontal scrolling and a mobile scroll hint; their mobile minimum width is (560px).

Mobile navigation exposes four main destinations and a fifth More control. The remaining destinations live in an expandable bottom sheet. The bar respects the bottom safe area, and main content reserves bottom space. The overview places the operational summary before resource metrics on phones. These are observed adaptations, not a universal page-order template.

## Elevation & Depth

The interface combines tonal layering with restrained glass. Main panels use a low-opacity diagonal reflection, a border, a subtle inset top edge, and backdrop blur (14px). The sidebar carries a stronger directional reflection. Control-center surfaces use the glass fill and a simple border without inheriting the full panel blur treatment.

Ordinary buttons and panels avoid substantial outer shadows. Floating chat is the depth exception: an ambient shadow separates it from the dashboard. Reduced-transparency mode replaces supported translucent containers with the opaque surface token; panel fallback rules also cover browsers without backdrop filtering.

**The Quiet Surface Rule.** Use borders and tonal fills for normal operational grouping; retain the stronger ambient shadow for floating chat.

## Shapes

Controls use softly rounded rectangles, with compact badges and slightly larger container corners. The control-center surface uses the control-surface radius; incumbent panels use the surface radius and reduce on mobile. Fields use the field radius; buttons and active filter chips use the control radius.

Rows and table cells stay flat inside their container. Existing SVG symbols use fine strokes with rounded caps and joins; they accompany text rather than substituting for operational labels.

## Components

### Buttons

Primary buttons use the inverse accent pair; subtle buttons use a neutral control fill and line border. Danger buttons remain monochrome, with their intent carried by the label and supporting text. General controls have a minimum height (42px), and maintenance submissions use (44px). Hover changes the neutral fill; primary hover darkens slightly. Active controls have a brief scale response. Disabled buttons dim to (0.55 opacity) and indicate waiting.

Keyboard focus uses a visible outline (2px) with an offset (3px) in the final shared styling. Color and border transitions are short; reduced-motion mode disables transitions and animations.

### Chips and status badges

Selected filter chips use the inverse accent pair. Control-center status badges use an outlined, compact neutral rectangle with a written state. A good state is ordinary foreground text; warning and failure shades remain neutral and theme-aware.

### Cards / Containers

Use one rounded control-center surface around a coherent operational section. Internal incident and audit entries use separators, explanatory text, wrapped facts, and adjacent actions. Existing paired panels may share one unified outer surface with a divider; they do not each acquire a second border.

### Inputs / Fields

Native inputs and selects use a surface fill, line border, inherited type, and persistent external labels. Control-center fields have the field radius and control padding from the frontmatter. Focus uses the accent outline. Native color-scheme follows dark/light appearance. Search placeholders use the muted foreground at full opacity.

### Navigation

The active desktop item has contrasting text over a moving neutral gradient selection surface. Hover adds a control fill to unselected items. The mobile bar uses five equal columns and compact labels; More opens additional named destinations. Selection motion uses the incumbent easing and becomes static for reduced-motion preferences.

### Records, tables, and graphs

Incident and audit rows keep titles, states, details, and timing facts together. Tables use quiet header text, tabular numbers, line separators, and explicit units. Resource graphs use an accent solid line and muted dashed secondary series, with text labels and a table disclosure.

**The Evidence State Rule.** Preserve explicit unknown, unmeasured, delayed, and error states. Failed refreshes warn that retained data may be stale; missing timing and backup evidence do not become successful or zero values.

### Loading and chat

First-load skeletons reserve component geometry; later refreshes retain data. The skeleton sweep and typing dots stop for reduced motion. Chat reuses neutral theme tokens, places user messages in the inverse accent pair, and keeps assistant text on control fill. Its composer has a visible group focus outline.

## Do's and Don'ts

### Do:
- **Do** retain neutral theme pairs and explicit status labels.
- **Do** group related records with separators inside a shared surface.
- **Do** keep native form semantics, visible field labels, SVG symbols, and focus outlines.
- **Do** preserve table columns with local scrolling on narrow screens.
- **Do** retain missing-data and stale-data wording alongside timestamps.

### Don't:
- **Don't** introduce chromatic success/warning/error styling into this incumbent monochrome panel.
- **Don't** infer successful verification from a missing measurement.
- **Don't** replace operational record lists with nested decorative cards.
- **Don't** treat screenshot data, incidental audit identifiers, or transient button states as reusable design tokens.

Not canonized: the incumbent system display face and the very small mobile navigation labels are compatibility/craft debt rather than a display-font or minimum-label-size rule for future surfaces. Screenshot-specific records and incidental values are excluded.
