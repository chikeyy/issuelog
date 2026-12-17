# -*- coding: utf-8 -*-
"""Shared UI glue for the buttons: friendly errors, one place for the report-a-bug offer."""
import os
import traceback

import issuelog_app as app


def run_safely(fn, where, doc=None):
    """Run a button. UserError -> plain message. Anything else -> saved error log + offer to report it."""
    from pyrevit import forms, script
    try:
        return fn()
    except app.UserError as ex:
        forms.alert(u"%s" % ex, title="IssueLog")
    except SystemExit:
        raise
    except Exception:
        tb = traceback.format_exc()
        try:
            path = app.write_error(tb, where, doc)
        except Exception:
            path = None
        if forms.alert(u"Something went wrong in %s.\n\nNothing in the model was changed by the failed step. "
                       u"An error log was saved%s.\n\nSend a bug report now?"
                       % (where, (u":\n" + path) if path else u""),
                       title="IssueLog", yes=True, no=True):
            open_report(u"bug", u"It failed in %s." % where, path, doc)


def open_report(kind, text, err_path, doc=None):
    from pyrevit import forms
    path, url = app.make_report(kind, text, err_path, doc)
    if url:
        os.startfile(url)
    os.startfile(os.path.dirname(path))
    forms.alert(u"Your report is saved here:\n%s\n\n%s" % (
        path, u"Your email program opened with it. Attach the file if the message is cut short." if url and
        url.startswith(u"mailto:") else (u"The issue page opened. Paste the file's text there." if url else
                                         u"Send this file to the person who gave you IssueLog.")),
        title="IssueLog")
