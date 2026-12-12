# import_flow.py
#
# Copyright 2022-2023 kramo
# Copyright 2023 Geoffrey Coulaud
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""The import as the user sees it: a progress dialog, then a summary toast
(with undo) and, if something went wrong, what and where to fix it."""

import logging
from typing import Callable, Optional

from gi.repository import Adw, GLib, Gtk

from cartridges import shared
from cartridges.importer.importer import Importer, ImportSummary
from cartridges.importer.registry import enabled_sources
from cartridges.store.store import Store

# Actions that must wait while importing: they change the same games
BLOCKED_ACTIONS = ("import", "add_game", "preferences")


class ImportFlow:
    def __init__(self, app: Adw.Application, store: Store,
                 open_preferences: Callable[..., Optional[Adw.PreferencesDialog]]) -> None:
        self.app = app
        self.store = store
        self.open_preferences = open_preferences
        self.importer: Optional[Importer] = None
        self.summary_toast: Optional[Adw.Toast] = None
        self.dialog: Optional[Adw.Dialog] = None
        self.progressbar: Optional[Gtk.ProgressBar] = None

    @property
    def window(self) -> Optional[Gtk.Window]:
        return self.app.get_active_window()

    @property
    def running(self) -> bool:
        return self.importer is not None and self.importer.running

    def start(self, quiet: bool = False) -> None:
        """Import from the enabled sources. Quiet imports (on startup) say
        nothing when nothing changed."""
        if self.running:
            return
        if self.summary_toast:
            self.summary_toast.dismiss()
        self.importer = Importer(self.store, enabled_sources(), shared.schema.get_boolean("remove-missing"))
        self.importer.connect("progress", lambda _i, fraction: self.progressbar and
                              self.progressbar.set_fraction(fraction))
        self.importer.connect("finished", lambda _i, summary: self._finished(summary, quiet))
        self._set_actions_enabled(False)
        self._show_dialog()
        self.importer.run()

    def undo(self) -> bool:
        if self.importer is None or self.running or not self.importer.can_undo:
            return False
        self.importer.undo()
        if self.summary_toast:
            self.summary_toast.dismiss()
        return True

    # -- while importing --
    def _set_actions_enabled(self, enabled: bool) -> None:
        for name in BLOCKED_ACTIONS:
            if action := self.app.lookup_action(name):
                action.set_enabled(enabled)

    def _show_dialog(self) -> None:
        self.progressbar = Gtk.ProgressBar(margin_start=12, margin_end=12)
        self.dialog = Adw.Dialog(
            child=Adw.StatusPage(title=_("Importing Games…"), child=self.progressbar),
            content_width=350,
            can_close=False,
        )
        # Closing the dialog closes the app, as closing the window would
        self.dialog.connect("close-attempt", lambda *_: self.window and self.window.close())
        self.dialog.present(self.window)

    # -- afterwards --
    def _finished(self, summary: ImportSummary, quiet: bool) -> None:
        logging.info("Import finished: %d added, %d removed", summary.added, summary.removed)
        if self.dialog is not None:
            self._close_dialog(self.dialog)
            self.dialog = None
        self.progressbar = None
        self._set_actions_enabled(True)
        self.summary_toast = self._summary_toast(summary)
        if not (quiet and not summary.added and not summary.removed) and self.window:
            self.window.add_toast(self.summary_toast)
        if summary.errors:
            self._show_errors(summary.errors)
        else:
            self._expire_toast()

    def _close_dialog(self, dialog: Adw.Dialog, tries: int = 30) -> None:
        """libadwaita ignores closing a dialog that is still opening (a quick
        import): keep trying for a moment."""
        dialog.force_close()
        if tries and self.window and self.window.get_visible_dialog() == dialog:
            GLib.timeout_add(100, lambda: self._close_dialog(dialog, tries - 1) and False)

    def _summary_toast(self, summary: ImportSummary) -> Adw.Toast:
        toast = Adw.Toast(timeout=0, priority=Adw.ToastPriority.HIGH)
        if summary.added:
            # The variable is the number of games.
            title = ngettext("{} game imported", "{} games imported", summary.added).format(summary.added)
        else:
            title = _("No new games found")
        if summary.removed:
            # The variable is the number of games. This text comes after "{0} games imported".
            title += ngettext(", {} removed", ", {} removed", summary.removed).format(summary.removed)
        toast.set_title(title)

        if summary.added or summary.removed:
            toast.set_button_label(_("Undo"))
            toast.connect("button-clicked", lambda *_: self.undo())
        else:
            toast.set_button_label(_("Preferences"))
            toast.connect("button-clicked", lambda *_: self.open_preferences(page_name="import"))
        return toast

    def _expire_toast(self, *_args: object) -> None:
        """The summary stays until the user has read the warnings, then 5 s."""
        if self.summary_toast:
            GLib.timeout_add_seconds(5, self.summary_toast.dismiss)

    def _show_errors(self, errors: list[tuple[str, str]]) -> None:
        dialog = Adw.AlertDialog(heading=_("Warning"))
        dialog.add_response("close", _("Dismiss"))
        dialog.add_response("preferences", _("Preferences"))
        dialog.set_default_response("preferences")
        if len(errors) == 1:
            dialog.set_heading(errors[0][0])
            dialog.set_body(errors[0][1])
        else:
            list_box = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["boxed-list"],
                                   margin_top=9)
            for title, subtitle in errors:
                list_box.append(Adw.ActionRow(title=title, subtitle=subtitle))
            dialog.set_body(_("The following errors occured during import:"))
            dialog.set_extra_child(list_box)
        dialog.connect("response", self._error_response)
        dialog.present(self.window)

    def _error_response(self, _dialog: Adw.AlertDialog, response: str) -> None:
        if response == "preferences" and (prefs := self.open_preferences(page_name="import")):
            prefs.connect("closed", self._expire_toast)
        else:
            self._expire_toast()
