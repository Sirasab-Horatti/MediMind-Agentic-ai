# MediMind 13.5 — Visual Assessment Evaluation

Evaluation of the new results dashboard against the 13.5 brief. Screenshots are in
`docs/screenshots/13.5-*.png`.

## Method

* Frontend: Vite dev server at `http://127.0.0.1:5173` against the live backend at
  `http://127.0.0.1:8000`, one disposable patient account.
* Four assessments were produced through the real API (mild, more-information,
  medical-review, emergency) and rendered in the app.
* Checked at 1280 × 900 and 390 × 844.
* Production build and the automated contract tests are reported in
  `docs/final-report-13.5.md`.

## States reviewed

| Category | Rendered | How it looked |
| --- | --- | --- |
| Mild — low concern | yes, desktop | Green ring with a check, six cards, reported/denied/not-assessed chips, medicine fallback. |
| More information needed | DOM at 390 px (screenshot not captured) | Blue ring (`mm-hero--info`), six cards, warning chips marked "not assessed", medicine label "More information needed". No horizontal overflow. |
| Medical review recommended | yes, 390 px (and DOM at 1280) | Amber ring with a stethoscope, "No warning signs reported" in green, cause not established. |
| Urgent medical attention | yes, desktop | Red ring with a warning triangle, emergency banner, emergency actions, medicine withheld. |

## What works well

1. **The answer is above the fold.** At 1280 px the hero and all six summary cards fit
   in one screen; the headline is readable in about two seconds.
2. **No numbers anywhere.** The ring is a full circle with an icon — there is no score,
   percentage or probability to misread. Colours map to assessment status only.
3. **Uncertainty is visible.** "Not assessed (treated as unknown)" is a first-class
   group, so a skipped warning question reads as unknown, not as a denial.
4. **The medicine section is honest.** With both seeded medicines awaiting clinical
   review, the page shows "Medicine information for these symptoms is awaiting clinical
   review", general safety text, and the "not a prescription" policy line — no drug,
   no dose, no recommendation.
5. **Emergency results do not hide the next step.** The result says "Seek urgent
   medical care now", lists 108, and explicitly withholds medicine.

## Problems found during the visual pass, and fixes

| Problem | Fix |
| --- | --- |
| The status icon inside the ring was stretched to the ring size and rotated, so the check looked like a chevron. | Ring sizing now applies only to the progress circle; the centre icon is 44 px and unrotated. |
| The medicine badge said "Medicine information — professional advice recommended" even when nothing was shown. | Labels are now per status: "Awaiting clinical review", "More information needed", "Withheld — emergency care first", etc. |
| A mild result showed the urgent-signs list inside a red alarm panel. | The panel is red only when a warning sign was reported or the result is urgent; otherwise it is a muted grey panel with the same content. |
| Emergency results showed "No self-care measures are suggested for this result." | The section now lists the three emergency actions (call 108, do not drive, stay with someone). |
| `allowed` could be true while no option was listed (leaked test data in the engine). | `allowed` is now true only when at least one option survived the safety checks. |
| Green (`#12b76a`, 2.62:1) and amber (`#f79009`, 2.35:1) ring strokes were below the 3:1 non-text contrast guidance on white. | Ring strokes are now `#068f52` (4.15:1) and `#c2690a` (3.95:1). |

Measured text contrast (WCAG ratio, normal text needs 4.5:1):

| Text on background | Ratio |
| --- | --- |
| `#067647` on `#ecfdf3` (mild chip) | 5.40 |
| `#1d4ed8` on `#eff6ff` (info chip) | 6.16 |
| `#b54708` on `#fffaeb` (review chip) | 5.20 |
| `#b42318` on `#fef3f2` (urgent chip) | 6.05 |
| `#0f172a` on `#ffffff` (body) | 17.85 |
| `#475569` on `#f8fafc` (muted panel) | 7.24 |

## Mobile (390 px)

* The summary grid collapses to one column, the hero stacks, and the ring shrinks.
* `document.scrollWidth` stays below the viewport width: no horizontal scrolling on the
  mild, more-information and review results.
* The app header at 390 px is crowded: the "Preliminary Assessment Only" pill overlaps
  the page title and the menu button. This header is pre-existing app chrome, not part
  of the 13.5 change; it was not modified.

## Limitations

* The information-needed result was verified by its DOM and labels at 390 px; a
  screenshot could not be captured for it because the preview surface became
  unavailable mid-session.
* Layout was checked at two widths, not on a physical phone, and not with a screen
  reader. The ring uses `role="img"` with a text label, sections use real headings, and
  the detailed assessment is a native `<details>` element, but no assistive-technology
  pass was run.
* "Reported as not present" includes exposure questions such as "sick contact". The
  label is accurate (the patient denied it) but it is not a symptom; a future pass
  could split exposure answers from symptom answers.
