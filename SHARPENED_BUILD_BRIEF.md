# Sharpened build brief: pre-issue change log (2026-12-17)

The original request was: "your goal is to build this tool /sharpen".

1. **What a top add-in developer would do that wasn't asked.**
   - Fix exactly what counts as "a change" before writing any UI.
   - Make the engine work headless, and score it on a real model against edits whose answers are known.
   - Prefer catching every real change over avoiding false hits, because a missed change is the contractor's lost money. Then filter the noise: element-ID churn, view-only edits, derived values.
   - Take the snapshot automatically at each issue, so the user never has to keep the old model.
   - Put the clouds where the element shows on a sheet.
   - Write the log in the form the industry already reads: one sheet at a time, with plain sentences.
2. **Rawest material.**
   - A real model with real sheets: Snowdon Towers Sample Architectural (Revit 2024), with a copy edited in known ways as the answer key.
   - Its own sheets exported to PDF before and after the edits.
   - The Revit API element data: UniqueId, parameters, location, bounding box, and what each sheet view shows.
3. **Methods and tools.**
   - pyRevit: installed, with nothing to compile (there is no .NET SDK on this machine).
   - `pyrevit run` for headless tests on the real model.
   - Snapshot JSON keyed by UniqueId, and `FilteredElementCollector(doc, view.Id)` for what each view shows.
   - `RevisionCloud.Create` placed in each view's own plane.
   - PyMuPDF for a PDF-to-PDF route, so firms on AutoCAD or Archicad can use it too.
   - A diff core that runs on both Python 2.7 and 3, so the same code runs inside Revit and in the unit tests.
4. **What proves it right, apart from us.**
   - Recall and precision against the known edits.
   - Clouds that Revit itself reports on the right sheets after the run.
   - An exported sheet PDF that shows the clouds.
   - The PDF route finding the same edits from the two exports.

**Rewritten prompt:** "Build the pre-issue change log as a pyRevit extension plus a Python core and a PDF route. Snapshot the Snowdon Towers sample, apply a fixed set of known edits headlessly, snapshot again, then diff, write the log and place the clouds. Export the sheets before and after, and run the PDF diff on them. Report recall and precision for both routes, and the cloud count per sheet read back from Revit. For each choice an experiment can settle (snapshot detail, cloud per element vs merged clusters, parameter noise filters), try both options and keep the one the numbers favour. Leave the name, the price and the UI look to me."
