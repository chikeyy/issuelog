# IssueLog: the change log writes itself before you issue

IssueLog is a Revit add-in (pyRevit) with two buttons, plus a PDF route for any CAD tool.

- **Save Issue.** Press it when you issue drawings. It records every sheet, the views on each sheet, every element and its values, and the schedules placed on sheets.
- **Change Log.** Press it before the next issue. It compares the model with the saved issue and writes the change log sheet by sheet (HTML, CSV and Markdown). It can also place revision clouds around every change, under a new revision.
- **PDF route** (`pdf/pdfdiff.py`). It compares two PDF sets (old issue and new issue), clouds the changed areas on the new set and writes the same kind of log. It works for AutoCAD, Archicad and Vectorworks firms, and for drawings received from others.

## Install (anyone's machine)
Ship `dist/IssueLog_1.0.0.zip`. The user unzips it and double-clicks **Install IssueLog.bat**.
- If pyRevit is missing, the installer says so, opens the pyRevit download page and stops.
- Otherwise it copies `IssueLog.extension` to `%APPDATA%\pyRevit\Extensions`, where pyRevit loads it on its own. It unblocks the files, checks the copy, and keeps an existing `config.json`.
- **Uninstall IssueLog.bat** removes it. Saved issues and logs are not touched.
- **Compare PDFs.bat** runs the PDF route. On first run it sets up a private Python environment (needs Python 3 and internet once).

`config.json` (in the installed extension):
- `support_email` or `issues_url`: where Report / Request sends. **Empty by default.** With no address set, the report is saved as a file for the user to send.
- `snapshot_folder`: one shared folder for issues.
- Cloud padding and minimum size, in mm on paper.

## Report / Request button
This writes a report to `%APPDATA%\IssueLog\reports`. It includes the user's text, the IssueLog, Revit, pyRevit and Python versions, and (for bugs) the last error log. It then opens the mail program or issue page if one is set in config.

Any unexpected error in a button is saved to `%APPDATA%\IssueLog\logs`. The user sees a plain message that offers to send a bug report, never a raw traceback.

## Daily use
1. Issue the set, then press **Save Issue** and name it ("IFC Rev B", "Bulletin 03"). The snapshot goes to `<model folder>/<model>_IssueLog/`.
2. Work as usual.
3. Before the next issue, press **Change Log** and pick the saved issue.
   - The log opens in the browser and is saved beside the snapshots (`log_<date>.html/.csv/.md`).
   - Answer "Yes" to place clouds. One new revision holds all of them, and undo removes them in one step.

PDF route:
```
python pdf/pdfdiff.py OLD.pdf NEW.pdf out_dir            # pages paired by sheet number on the page
python pdf/pdfdiff.py old_folder new_folder out_dir      # files paired by name
       [--method vector|raster|both] [--gap 12]
```

## What counts as a change
| Listed and clouded | Listed under "Follow-on changes", not clouded | Ignored |
|---|---|---|
| Element added, removed or moved (>= 25 mm) | Values Revit works out itself (area, volume, perimeter, dimension values) | Edited by, workset, IFC GUID, images |
| Type swapped, level changed | Shifts under 25 mm with nothing else edited (joins re-cleaning after a type swap) | Element-ID churn |
| Any editable parameter (Mark, Name, Comments, fire rating...) | Muntins, trims and frames added or removed with their door or window | The title-block revision schedule |
| Text note wording | | |
| Type parameter edits (cloud on every placed instance) | | |
| Rows changed in schedules on sheets (sheet index, door and window schedules) | | |
| Sheet added, removed, renamed or renumbered; views placed or taken off | | |

Clouds are sized on paper: 6 mm clear around the change and at least 25 mm across. Clouds close to each other merge. A cloud is placed in every sheet view where the element shows, clipped to the crop region. 3D views and schedules can't take clouds, so those changes appear in the log only.

## Test results (Snowdon Towers sample, Revit 2024, headless)
Nine edits were made on purpose: door moved, door mark changed, wall type swapped, window deleted, room renamed, text note reworded, wall added, furniture comment changed, sheet renamed.

| Route | Result |
|---|---|
| Model route, change list | recall 9/9. Every item listed was real: 9 edits plus 5 schedule rows they changed (door schedule, window schedule, room finish, sheet index, occupancy areas). Other values moved by the edits are listed separately as follow-on changes. Diff time 1.1 s |
| Clouds | 207 one per element vs 76 merged, covering the same changes, so merging is the default. 80 clouds (final run) were read back from Revit across 38 sheets |
| PDF route, vector | right sheet 90% of the time, 97% of flagged sheets correct, on 42 exported sheets. The one "false" sheet (G000) really changed: its sheet index lists the renamed sheet. The misses were changes with no visible effect on that sheet (parameter-only edits, 3D views) |
| PDF route, raster | right sheet 92% of the time, 97% of flagged sheets correct, with fewer, larger areas |

Reproduce:
```
python -m unittest discover -s tests                     # 13 offline tests
pyrevit run tests/revit_e2e.py --revit=2024              # opens C:\tmp\issuelog_e2e\model.rvt (copy of the sample)
python tests/eval_e2e.py C:\tmp\issuelog_e2e\out         # scores both routes (needs a non-LIGHT run)
```
Note: `pyrevit run` can't read the version header of 2024 files, so the script opens the model itself.

## Files
- `IssueLog.extension/lib/issuelog_core.py`: diff, sentences, grouping, reports and cloud maths. Pure Python, runs on IronPython 2.7 and CPython 3.
- `IssueLog.extension/lib/issuelog_revit.py`: snapshot, clouds and PDF export (Revit API).
- `IssueLog.extension/lib/issuelog_store.py`: where snapshots are kept.
- `IssueLog.extension/IssueLog.tab/Issue Log.panel/*`: the two buttons.
- `pdf/pdfdiff.py`: the PDF route.
- `tests/`: unit tests, the Revit end-to-end test and the scorer.

## QA (red-team loop, 2026-12-17)
- The headless scenario suite `tests/revit_qa.py` passes 10/10 on **Revit 2024** and 10/10 on **Revit 2023**. It covers:
  - day one with no issues,
  - a family file,
  - two saves in the same second,
  - no edits (no empty revision),
  - edits followed by clouds placed twice (replaced, not doubled),
  - another model's issue (refused),
  - a damaged issue file,
  - an unsaved project,
  - bug and feature reports,
  - an Arabic label.
- Offline: 21 unit tests, including teammates on a workshared model sharing the central folder, a read-only folder, cloud models, path characters in labels, and two Revit UI languages.
- Breaks found and fixed:
  - another model's issue was accepted because the sample models share a project-info id;
  - a German and an English Revit gave thousands of false changes (parameters were keyed by display name);
  - old- and new-format snapshots gave 50 false type changes (now refused).

## Known limits
- Snowdon Towers (15,800 elements, 55 sheets) takes about 60 to 200 s per snapshot. Each snapshot is about 21 MB of JSON. Models ten times bigger are untested.
- Revit 2025 and 2026 are untested.
- The ribbon dialogs (the buttons in the Revit window) are untested by hand. The logic behind them is tested headless.
- Linked models are not read yet. Changes inside a link show only through the PDF route.
- A row edited in a schedule on a sheet is clouded around the whole schedule, not the row.
- Worksharing: Save Issue works on a local file. Keep snapshots in a shared folder so the whole team compares against the same issue.
