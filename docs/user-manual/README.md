# PolicyLens reviewer manual

[Open the English PDF](../customer/04-user-guide/PolicyLens_User_Manual.pdf)

The walkthrough uses the local workbench with four synthetic cases. MRI-1042 covers missing evidence, MRI-1044 a policy change, MRI-1045 an eligible nurse approval and MRI-1043 a second physician signature. All answers and case data are simulated. These screenshots demonstrate the frontend. They cannot verify clinical accuracy, backend authorization or model performance.

## Refresh the screens

Run a local production build of the current frontend on loopback, using its installed dependencies. From the repository root, run the following with a fresh staging directory and your local port.

```sh
node docs/user-manual/capture.cjs http://127.0.0.1:34861 .artifacts/manual-refresh
```

The script intercepts API requests with synthetic fixtures, blocks other origins, fixes the clock and records the visible controls at twice their CSS resolution. It derives the numbered markers from the controls' positions. Update the fixtures alongside changes to role capabilities, event names and API response shapes. Inspect each image before replacing the published set.

Replace the PNGs in `screens/` with only the staged PNGs, and put the staged `screens.json` beside `build.cjs`. Update the two customer illustrations in `../customer/03-architecture/assets/` from `reply.png` (answer.png) and `files.png` (masked.png). Check slides 4 and 5 against `rules.png` and `reply.png` and re-export the presentation if needed.

## Edit and verify

Edit `guide.txt` in reading order. Each `##` line specifies the section label, role and contents hint. Start the next title with `#`, then add an introduction. Use `@` for an image and caption, `-` for each numbered action, `:` for a description, `+` for a check and `!` for a caution. Text below the internal reference divider stays out of the PDF.

Run `node docs/user-manual/build.cjs`. The build checks for unused and missing pictures, marker counts, bounds, aspect ratios and page overflow. Check the contents links and visual alignment in the rendered PDF. Keep the business and architecture page references synchronized with the new PDF.
