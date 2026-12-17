Your contractor isn't a detective.

An architect asked estimators on Reddit what makes bid day hard.

The top answer got 177 votes:
"Not clouding all your changes and offering a change log."

A missed cloud costs someone money. First it's the contractor. Then it's you.

So I built a fix. It's called IssueLog. It runs inside Revit.

Here's how it works:

1. You issue drawings. You press Save Issue.
2. You keep working.
3. Before the next issue, you press Change Log.

IssueLog checks the model against your last issue. It finds each change. It clouds each one on every sheet that shows it. Then it writes the change log, sheet by sheet.

It doesn't guess from PDFs. It reads the model. So it knows door S14 moved 600 mm north. It knows window 87 is gone.

I tested it on Autodesk's Snowdon Towers sample. That's 15,785 elements on 55 sheets.

I made 9 edits.
It found all 9.
It also caught 5 schedule rows that changed with them.
It placed 80 clouds.
I drew none by hand.

It works in Revit 2023 and 2024. It installs with a double-click. It needs the free pyRevit add-in.

Want it for your next issue?
Comment LOG and I'll send you the link.
