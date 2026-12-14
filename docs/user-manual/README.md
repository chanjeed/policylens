# PolicyLens User Manual

[Open the English PDF](../PolicyLens_User_Manual_EN.pdf)

## Rebuild from the repository root

Use Node.js, the Playwright installation in `frontend/node_modules` and its Chromium browser. Run `node docs/user-manual/build.cjs`. This regenerates the PDF from local files without connecting to PolicyLens. The build writes a temporary HTML file alongside the source and removes it after printing.

## Update a page

Edit `guide.txt`. A chapter starts with `##` followed by the title, role and contents description separated by vertical bars. Each `#` heading starts a new page. Follow it with the page introduction. The remaining lines use these prefixes.

| Prefix | Content |
| --- | --- |
| @ | Screenshot name without the extension, then a vertical bar and its caption |
| - | A numbered instruction corresponding to one screen marker |
| : | Reference term, then a vertical bar and its explanation |
| + | What to verify |
| ! | Caution or clarification |

Wrap on-screen labels in single asterisks. Keep one item per line. Page numbers, internal links and instructions are generated in reading order. Review every page after a layout change.

## Refresh images

Use an isolated local demo database, synthetic submissions and public or synthetic policy PDFs. Never capture unmasked records, credentials or browser chrome. Use the workbench flows in `frontend/tests` as a reference. Select an English browser locale, wait for data to settle and capture the relevant region at twice its CSS pixel resolution.

Save PNGs in `screens/`. For each image, `screens.json` stores its CSS width and height, followed by the target rectangles in step order. Each rectangle uses left, top, width and height relative to the captured region. Check the paired FAX example and the marker positions in `build.cjs` after replacing images. The build checks marker bounds, instruction counts, aspect ratios, missing images and page overflow.

## Training examples

Set `POLICYLENS_BROWSER_EVIDENCE` to a fresh directory when running `frontend/tests/information-requests.mjs` and `frontend/tests/fax-preview.mjs`. Use the named panel captures for the two request examples and intake checks. For `analysis-choice`, run `frontend/tests/ai-draft.mjs` with `POLICYLENS_DRAFT_CASE` set to a synthetic lumbar MRI FAX case with both records unresolved. Use `ai-draft.png` after checking that the source is AI and the internal warning stays outside the message.

The local 7B model lacked sufficient Docker memory during this capture. The clinical assessment examples use the citation-matching approach from `backend/tests/services/analysis/test_analysis.py` with deterministic selections for the bundled lumbar MRI A and E PDFs. The application handled document processing, copilot questions, decisions and the policy workflow. The policy chapter demonstrates manual entry after automated extraction was unavailable. MRI-1042 illustrates incomplete evidence. MRI-1043 illustrates a separate two-signature approval. References and queue counts are examples specific to the training session.
