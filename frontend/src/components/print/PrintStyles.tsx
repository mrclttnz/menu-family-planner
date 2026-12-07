import React from 'react'

/** Dynamic @page rules, A4 physical canvas height and typography scaling for the weekly print. */
export const PrintStyles: React.FC<{ landscape: boolean }> = ({ landscape }) => (
  <>
      {/* Dynamic @page print CSS rules & A4 Physical Canvas Height & Typography Scaling */}
      <style>{`
        @media print {
          @page {
            size: A4 ${landscape ? 'landscape' : 'portrait'};
            margin: 4mm;
          }
          .print-page-box {
            height: ${landscape ? '198mm' : '285mm'} !important;
            max-height: ${landscape ? '198mm' : '285mm'} !important;
          }

          /* Font size scaling modes */
          .print-scale-normal {
            --print-day-title-size: 15px;
            --print-meal-header-size: 13px;
            --print-dish-size: 14px;
            --print-meta-size: 12px;
            --print-badge-size: 10.5px;
          }
          .print-scale-large {
            --print-day-title-size: 18px;
            --print-meal-header-size: 15px;
            --print-dish-size: 16.5px;
            --print-meta-size: 13.5px;
            --print-badge-size: 12px;
          }
          .print-scale-xlarge {
            --print-day-title-size: 21px;
            --print-meal-header-size: 17.5px;
            --print-dish-size: 19px;
            --print-meta-size: 15px;
            --print-badge-size: 13.5px;
          }

          /* Vertical grid: always fit the 7 rows on one A4 page. The page box is a size container, so
             100cqh is its fixed height. Text only shrinks when the busiest row would not fit (never below 8px).
             The fixed heights are named here; if PrintHeader.tsx or the table head of the vertical grid
             (CalendarView.tsx) change height, update --print-v-chrome (#79). */
          .print-fit-v {
            container-type: size;
            /* PrintHeader (title row, its bottom padding, border and margin) + the meal-type table head */
            --print-v-chrome: 110px;
            /* One day row beyond its text lines: cell padding (print:py-2 on the cells = 16px) plus borders and
               slack; measured in headless Chromium (S43), not derived */
            --print-v-row-pad: 20px;
            /* Padding and gap around each text line inside a cell */
            --print-v-line-pad: 6px;
            --print-v-line-height: 1.25;
            --print-dish-fit: min(var(--print-dish-size), max(8px, calc((((100cqh - var(--print-v-chrome)) / 7 - var(--print-v-row-pad)) / var(--print-lines) - var(--print-v-line-pad)) / var(--print-v-line-height))));
            --print-meta-fit: min(var(--print-meta-size), calc(var(--print-dish-fit) * 0.86));
          }
          .print-fit-v .print-dish-title { font-size: var(--print-dish-fit) !important; }
          .print-fit-v .print-meta-text { font-size: var(--print-meta-fit) !important; }

          /* Fridge planner: every day box fits its own content. The page box is a size container; a box gets
             (page height - 56px header - 8px grid gap) / 2 rows, minus 24px padding, 36px day header and 8px per
             meal card (padding and gap). Text grows up to 1.2x the chosen size on light days and shrinks (never
             below 8px) on busy ones; 1.5 is the line height plus the gap between lines. */
          .print-fit-f {
            container-type: size;
            --print-fridge-avail: calc((100cqh - 56px - 8px) / 2 - 24px - 36px);
          }
          .print-fit-f .print-fridge-box {
            --print-dish-fit: clamp(
              8px,
              calc((var(--print-fridge-avail) - var(--print-box-meals) * 20px) / var(--print-box-lines) / 1.5),
              calc(var(--print-dish-size) * 1.2)
            );
            --print-meta-fit: min(calc(var(--print-meta-size) * 1.2), calc(var(--print-dish-fit) * 0.86));
          }
          .print-fit-f .print-fridge-box .print-dish-title { font-size: var(--print-dish-fit) !important; }
          .print-fit-f .print-fridge-box .print-meta-text { font-size: var(--print-meta-fit) !important; }
          .print-fit-f .print-fridge-box .print-meal-header { font-size: calc(var(--print-dish-fit) * 0.92) !important; }

          /* Handwriting lines of the reminder box: one ruled line every 28px over the whole free height */
          .print-writing-lines {
            background-image: repeating-linear-gradient(to bottom, transparent 0, transparent 27px, #cbd5e1 27px, #cbd5e1 28px);
          }

          /* Ink saver profile: black on white, thin dark rules, no fills */
          .print-mono, .print-mono * {
            color: #000 !important;
            background-color: #fff !important;
            border-color: #444 !important;
            box-shadow: none !important;
          }
          .print-mono .print-writing-lines {
            background-image: repeating-linear-gradient(to bottom, transparent 0, transparent 27px, #888 27px, #888 28px);
          }

          /* Semantic typography classes for print */
          .print-day-header {
            font-size: var(--print-day-title-size) !important;
            line-height: 1.2 !important;
            font-weight: 700 !important;
          }
          .print-meal-header {
            font-size: var(--print-meal-header-size) !important;
            line-height: 1.2 !important;
            font-weight: 700 !important;
          }
          .print-dish-title {
            font-size: var(--print-dish-size) !important;
            line-height: 1.25 !important;
            font-weight: 600 !important;
          }
          .print-meta-text {
            font-size: var(--print-meta-size) !important;
            line-height: 1.2 !important;
          }
          .print-badge-text {
            font-size: var(--print-badge-size) !important;
          }
        }
      `}</style>
  </>
)
