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
             100cqh is its fixed height. 110px covers the print header and the table head, 20px the row padding,
             6px the padding and gap around each line, 1.25 the line height. Text only shrinks when the busiest
             row would not fit (never below 8px). */
          .print-fit-v {
            container-type: size;
            --print-dish-fit: min(var(--print-dish-size), max(8px, calc((((100cqh - 110px) / 7 - 20px) / var(--print-lines) - 6px) / 1.25)));
            --print-meta-fit: min(var(--print-meta-size), calc(var(--print-dish-fit) * 0.86));
          }
          .print-fit-v .print-dish-title { font-size: var(--print-dish-fit) !important; }
          .print-fit-v .print-meta-text { font-size: var(--print-meta-fit) !important; }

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
