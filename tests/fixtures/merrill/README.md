# Synthetic Merrill export fixtures

These files were authored with invented account IDs, quantities and financial
values. They mirror the four exact documented header rows, UTF-8 BOM, M/D/YYYY
dates, parenthesized negatives, unavailable `--`, and the empty trailing realized
column. The activity description header and values intentionally contain spaces.

Cash-sweep identifiers and the delisted Fisker CUSIP are the public security
identifiers explicitly required by the parser contract. Every account ID begins
with `SYNTH-`; internal security IDs and all monetary values are invented.

The overlapping activity fixture verifies deduplication while retaining both
occurrences of an identical dividend. Stock distributions and due bills never
rebuild holdings or tax lots. Native classifications stay unavailable unless an
explicit sourced or user-confirmed asset-type record exists.
