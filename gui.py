"""Window (GUI) for the Failure Logger, built with tkinter (comes with Python)."""

import os
import subprocess
import traceback
import sys
import tkinter as tk
from datetime import datetime
from tkinter import filedialog, messagebox, simpledialog, ttk

from core import (HEADERS, PATTERN_PRESETS, DuplicateSerialError, FailureLogger,
                  LoggerError, set_data_dir)

OTHER = "Other (type below)"
ALL = "(All)"


def open_folder(path):
    if sys.platform.startswith("win"):
        os.startfile(path)  # noqa: (Windows only)
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])


class ListEditor(ttk.Frame):
    """A list box with Add / Remove / Up / Down buttons. Calls on_change(list)."""

    def __init__(self, master, on_change, height=8):
        super().__init__(master)
        self.on_change = on_change
        self.box = tk.Listbox(self, height=height, exportselection=False)
        self.box.grid(row=0, column=0, rowspan=5, sticky="nsew")
        sb = ttk.Scrollbar(self, orient="vertical", command=self.box.yview)
        sb.grid(row=0, column=1, rowspan=5, sticky="ns")
        self.box.configure(yscrollcommand=sb.set)
        for i, (text, cmd) in enumerate((("Add...", self.add), ("Edit...", self.edit),
                                         ("Remove", self.remove), ("Move up", lambda: self.move(-1)),
                                         ("Move down", lambda: self.move(1)))):
            ttk.Button(self, text=text, command=cmd, width=11).grid(
                row=i, column=2, padx=(6, 0), pady=1, sticky="n")
        self.rowconfigure(4, weight=1)
        self.columnconfigure(0, weight=1)

    def set(self, items):
        self.box.delete(0, "end")
        for item in items:
            self.box.insert("end", item)

    def items(self):
        return list(self.box.get(0, "end"))

    def _selected(self):
        sel = self.box.curselection()
        return sel[0] if sel else None

    def _changed(self, select=None):
        if self.on_change(self.items()) is not False and select is not None:
            self.box.selection_clear(0, "end")
            self.box.selection_set(select)

    def add(self):
        text = simpledialog.askstring("Add", "New entry:", parent=self)
        if text and text.strip():
            self.box.insert("end", text.strip())
            self._changed(self.box.size() - 1)

    def edit(self):
        i = self._selected()
        if i is None:
            return
        text = simpledialog.askstring("Edit", "Entry:", initialvalue=self.box.get(i),
                                      parent=self)
        if text and text.strip():
            self.box.delete(i)
            self.box.insert(i, text.strip())
            self._changed(i)

    def remove(self):
        i = self._selected()
        if i is not None:
            self.box.delete(i)
            self._changed()

    def move(self, step):
        i = self._selected()
        if i is None or not 0 <= i + step < self.box.size():
            return
        text = self.box.get(i)
        self.box.delete(i)
        self.box.insert(i + step, text)
        self._changed(i + step)


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Failure Logger")
        # Show unexpected errors in a pop-up (the .bat opens it without a console).
        self.report_callback_exception = lambda *exc: messagebox.showerror(
            "Unexpected error", "".join(traceback.format_exception(*exc))[-1500:])
        self.minsize(760, 560)
        try:
            self.lg = FailureLogger()
        except LoggerError as e:
            messagebox.showerror("Failure Logger", str(e))
            self.destroy()
            raise SystemExit(1)

        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=8, pady=8)
        self.tab_log = ttk.Frame(nb, padding=10)
        self.tab_search = ttk.Frame(nb, padding=10)
        self.tab_units = ttk.Frame(nb, padding=10)
        self.tab_settings = ttk.Frame(nb, padding=10)
        nb.add(self.tab_log, text="Log failure")
        nb.add(self.tab_search, text="Search & reports")
        nb.add(self.tab_units, text="Units & reasons")
        nb.add(self.tab_settings, text="Settings")
        nb.bind("<<NotebookTabChanged>>", lambda e: self.refresh_all())

        self.build_log_tab()
        self.build_search_tab()
        self.build_units_tab()
        self.build_settings_tab()
        self.refresh_all()

    # ------------------------------------------------------------ helpers

    def error(self, e):
        messagebox.showerror("Failure Logger", str(e), parent=self)

    def refresh_all(self):
        units = self.lg.list_units()
        self.unit_cb["values"] = units
        if self.unit_var.get() not in units:
            self.unit_var.set(units[0] if units else "")
        self.on_unit_selected()
        self.rep_unit_cb["values"] = [ALL] + units + self.lg.list_units(archived=True)
        self.rep_type_cb["values"] = [ALL] + self.lg.test_types
        self.type_cb["values"] = [""] + self.lg.test_types
        self.refresh_units_tab()
        self.refresh_settings_tab()

    @staticmethod
    def make_tree(parent, columns, height=10):
        frame = ttk.Frame(parent)
        tree = ttk.Treeview(frame, columns=columns, show="headings", height=height)
        for c in columns:
            tree.heading(c, text=c)
            tree.column(c, width=90 if c in ("Date", "Time", "Test Type") else 130,
                        stretch=True)
        sb = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=sb.set)
        tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        return frame, tree

    # ------------------------------------------------------------ log tab

    def build_log_tab(self):
        t = self.tab_log
        self.unit_var, self.serial_var = tk.StringVar(), tk.StringVar()
        self.date_var, self.time_var = tk.StringVar(), tk.StringVar()
        self.type_var, self.reason_var = tk.StringVar(), tk.StringVar()
        self.other_var, self.operator_var = tk.StringVar(), tk.StringVar()
        self.notes_var, self.status_var = tk.StringVar(), tk.StringVar()

        form = ttk.Frame(t)
        form.pack(fill="x")
        form.columnconfigure(1, weight=1)
        r = 0

        def row(label, widget, hint=""):
            nonlocal r
            ttk.Label(form, text=label).grid(row=r, column=0, sticky="w", pady=3)
            widget.grid(row=r, column=1, sticky="ew", pady=3)
            if hint:
                ttk.Label(form, text=hint, foreground="gray").grid(
                    row=r, column=2, sticky="w", padx=6)
            r += 1
            return widget

        self.unit_cb = row("Unit type *", ttk.Combobox(form, textvariable=self.unit_var,
                                                        state="readonly"))
        self.unit_cb.bind("<<ComboboxSelected>>", lambda e: self.on_unit_selected())
        self.serial_entry = row("Serial number *", ttk.Entry(form, textvariable=self.serial_var),
                                "required")
        row("Date", ttk.Entry(form, textvariable=self.date_var), "YYYY-MM-DD  (blank = today)")
        row("Time", ttk.Entry(form, textvariable=self.time_var), "HH:MM  (blank = now)")
        self.type_cb = row("Test type", ttk.Combobox(form, textvariable=self.type_var,
                                                      state="readonly"), "e.g. EOL / Verification")
        self.reason_cb = row("Failure reason", ttk.Combobox(form, textvariable=self.reason_var,
                                                             state="readonly"))
        self.reason_cb.bind("<<ComboboxSelected>>", lambda e: self.on_reason_selected())
        rb = ttk.Frame(form)
        rb.grid(row=r - 1, column=2, sticky="w", padx=6)
        ttk.Button(rb, text="Add reason...", command=self.reason_add).pack(side="left")
        ttk.Button(rb, text="Remove reason", command=self.reason_remove).pack(
            side="left", padx=4)
        self.other_entry = row("Other reason", ttk.Entry(form, textvariable=self.other_var,
                                                         state="disabled"))
        self.save_other_btn = ttk.Button(form, text="Save to list", state="disabled",
                                         command=self.reason_save_other)
        self.save_other_btn.grid(row=r - 1, column=2, sticky="w", padx=6)
        row("Operator", ttk.Entry(form, textvariable=self.operator_var), "remembered")
        row("Notes", ttk.Entry(form, textvariable=self.notes_var))

        btns = ttk.Frame(t)
        btns.pack(fill="x", pady=8)
        ttk.Button(btns, text="Log failure  (Enter)", command=self.do_log).pack(side="left")
        ttk.Button(btns, text="Clear", command=self.clear_form).pack(side="left", padx=6)
        ttk.Label(btns, textvariable=self.status_var, foreground="green").pack(
            side="left", padx=10)

        ttk.Label(t, text="Recent entries for this unit:").pack(anchor="w")
        frame, self.recent_tree = self.make_tree(t, HEADERS, height=8)
        frame.pack(fill="both", expand=True)

        for w in form.winfo_children():
            if isinstance(w, (ttk.Entry, ttk.Combobox)):
                w.bind("<Return>", lambda e: self.do_log())
        self.serial_entry.focus_set()

    def on_unit_selected(self):
        unit = self.unit_var.get()
        reasons = self.lg.get_reasons(unit) if unit else []
        self.reason_cb["values"] = [""] + reasons + [OTHER]
        if self.reason_var.get() not in self.reason_cb["values"]:
            self.reason_var.set("")
        self.on_reason_selected()
        self.refresh_recent()

    def on_reason_selected(self):
        is_other = self.reason_var.get() == OTHER
        self.other_entry.configure(state="normal" if is_other else "disabled")
        self.save_other_btn.configure(state="normal" if is_other else "disabled")
        if is_other:
            self.other_entry.focus_set()
        else:
            self.other_var.set("")

    def _add_reason_to_unit(self, text):
        """Add a reason to the selected unit's list and select it."""
        unit = self.unit_var.get()
        text = (text or "").strip()
        if not unit:
            return self.error("Choose a unit type first.")
        if not text:
            return
        if text == OTHER:
            return self.error("That name is reserved.")
        reasons = self.lg.get_reasons(unit)
        if text.lower() in (x.lower() for x in reasons):
            return self.error(f"'{text}' is already in the list for {unit}.")
        try:
            self.lg.set_reasons(unit, reasons + [text])
        except LoggerError as e:
            return self.error(e)
        self.on_unit_selected()
        self.reason_var.set(text)
        self.on_reason_selected()
        self.refresh_units_tab()
        self.status_var.set(f"Added reason '{text}' to {unit}")

    def reason_add(self):
        unit = self.unit_var.get()
        if not unit:
            return self.error("Choose a unit type first.")
        text = simpledialog.askstring("Add failure reason",
                                      f"New failure reason for {unit}:", parent=self)
        self._add_reason_to_unit(text)

    def reason_save_other(self):
        self._add_reason_to_unit(self.other_var.get())

    def reason_remove(self):
        unit, reason = self.unit_var.get(), self.reason_var.get()
        if not unit or reason in ("", OTHER):
            return self.error("Choose the failure reason to remove from the list first.")
        if not messagebox.askyesno(
                "Remove failure reason",
                f"Remove '{reason}' from the list for {unit}?\n\n"
                "Failures already logged with this reason are not changed.", parent=self):
            return
        try:
            self.lg.set_reasons(unit, [x for x in self.lg.get_reasons(unit) if x != reason])
        except LoggerError as e:
            return self.error(e)
        self.reason_var.set("")
        self.on_unit_selected()
        self.refresh_units_tab()
        self.status_var.set(f"Removed reason '{reason}' from {unit}")

    def refresh_recent(self):
        self.recent_tree.delete(*self.recent_tree.get_children())
        unit = self.unit_var.get()
        if not unit:
            return
        try:
            rows = self.lg.read_rows(unit)
        except (LoggerError, OSError):
            return
        for r in reversed(rows[-50:]):
            self.recent_tree.insert("", "end", values=[r.get(h, "") for h in HEADERS])

    def clear_form(self):
        for v in (self.serial_var, self.date_var, self.time_var, self.notes_var,
                  self.other_var):
            v.set("")
        self.reason_var.set("")
        self.on_reason_selected()
        self.serial_entry.focus_set()

    def do_log(self):
        unit = self.unit_var.get()
        if not unit:
            return self.error("Add a unit type first (Units & reasons tab).")
        reason = self.reason_var.get()
        if reason == OTHER:
            reason = self.other_var.get().strip()
            if not reason:
                return self.error("Type the 'Other' failure reason.")
        kwargs = dict(unit=unit, serial=self.serial_var.get(), date=self.date_var.get(),
                      time=self.time_var.get(), test_type=self.type_var.get(),
                      reason=reason, operator=self.operator_var.get(),
                      notes=self.notes_var.get())
        try:
            try:
                row = self.lg.log_failure(**kwargs)
            except DuplicateSerialError as e:
                if not messagebox.askyesno("Duplicate serial number",
                                           f"{e}\n\nLog it again anyway?", parent=self):
                    return
                row = self.lg.log_failure(allow_duplicate=True, **kwargs)
        except LoggerError as e:
            return self.error(e)
        self.status_var.set(f"Logged {row['Serial Number']} at {row['Time']}")
        self.after(5000, lambda: self.status_var.set(""))
        self.clear_form()
        self.refresh_recent()

    # ------------------------------------------------------------ search tab

    def build_search_tab(self):
        t = self.tab_search
        box = ttk.LabelFrame(t, text="Find a serial number (all units)", padding=8)
        box.pack(fill="both", expand=True)
        top = ttk.Frame(box)
        top.pack(fill="x")
        self.search_var = tk.StringVar()
        self.partial_var = tk.BooleanVar(value=False)
        self.search_arch_var = tk.BooleanVar(value=True)
        e = ttk.Entry(top, textvariable=self.search_var, width=30)
        e.pack(side="left")
        e.bind("<Return>", lambda ev: self.do_search())
        ttk.Button(top, text="Search", command=self.do_search).pack(side="left", padx=6)
        ttk.Checkbutton(top, text="Partial match", variable=self.partial_var).pack(side="left")
        ttk.Checkbutton(top, text="Include archived",
                        variable=self.search_arch_var).pack(side="left", padx=6)
        frame, self.search_tree = self.make_tree(box, ["Unit"] + HEADERS, height=7)
        frame.pack(fill="both", expand=True, pady=(6, 0))

        rep = ttk.LabelFrame(t, text="Report", padding=8)
        rep.pack(fill="both", expand=True, pady=(8, 0))
        top = ttk.Frame(rep)
        top.pack(fill="x")
        self.rep_unit, self.rep_type = tk.StringVar(value=ALL), tk.StringVar(value=ALL)
        self.rep_from, self.rep_to = tk.StringVar(), tk.StringVar()
        ttk.Label(top, text="Unit").pack(side="left")
        self.rep_unit_cb = ttk.Combobox(top, textvariable=self.rep_unit, state="readonly",
                                        width=16)
        self.rep_unit_cb.pack(side="left", padx=(2, 8))
        ttk.Label(top, text="Test type").pack(side="left")
        self.rep_type_cb = ttk.Combobox(top, textvariable=self.rep_type, state="readonly",
                                        width=12)
        self.rep_type_cb.pack(side="left", padx=(2, 8))
        ttk.Label(top, text="From").pack(side="left")
        ttk.Entry(top, textvariable=self.rep_from, width=11).pack(side="left", padx=(2, 8))
        ttk.Label(top, text="To").pack(side="left")
        ttk.Entry(top, textvariable=self.rep_to, width=11).pack(side="left", padx=(2, 8))
        ttk.Button(top, text="Run report", command=self.do_report).pack(side="left")
        self.report_text = tk.Text(rep, height=10, font=("Courier", 10), wrap="none")
        self.report_text.pack(fill="both", expand=True, pady=(6, 0))

    def do_search(self):
        self.search_tree.delete(*self.search_tree.get_children())
        try:
            rows = self.lg.search_serial(self.search_var.get(),
                                         self.search_arch_var.get(), self.partial_var.get())
        except LoggerError as e:
            return self.error(e)
        for r in rows:
            unit = r["Unit"] + (" (archived)" if r["Archived"] else "")
            self.search_tree.insert("", "end", values=[unit] + [r.get(h, "") for h in HEADERS])
        if not rows:
            messagebox.showinfo("Search", "No matches found.", parent=self)

    def do_report(self):
        unit = None if self.rep_unit.get() in ("", ALL) else self.rep_unit.get()
        ttype = None if self.rep_type.get() in ("", ALL) else self.rep_type.get()
        try:
            rep = self.lg.report(unit, self.rep_from.get(), self.rep_to.get(), ttype)
        except LoggerError as e:
            return self.error(e)
        self.report_text.delete("1.0", "end")
        self.report_text.insert("1.0", self.lg.format_report(rep))

    # ------------------------------------------------------------ units tab

    def build_units_tab(self):
        t = self.tab_units
        t.columnconfigure(0, weight=1)
        t.columnconfigure(1, weight=1)
        t.rowconfigure(0, weight=1)

        left = ttk.LabelFrame(t, text="Active unit types", padding=8)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        self.units_box = tk.Listbox(left, exportselection=False, height=10)
        self.units_box.pack(fill="both", expand=True)
        self.units_box.bind("<<ListboxSelect>>", lambda e: self.on_units_select())
        b = ttk.Frame(left)
        b.pack(fill="x", pady=(6, 0))
        ttk.Button(b, text="Add new...", command=self.unit_add).pack(side="left")
        ttk.Button(b, text="Rename...", command=self.unit_rename).pack(side="left", padx=4)
        ttk.Button(b, text="Archive", command=self.unit_archive).pack(side="left")

        ttk.Label(left, text="Archived unit types:").pack(anchor="w", pady=(10, 0))
        self.archived_box = tk.Listbox(left, exportselection=False, height=5)
        self.archived_box.pack(fill="both", expand=True)
        ttk.Button(left, text="Restore", command=self.unit_restore).pack(anchor="w", pady=(6, 0))

        right = ttk.LabelFrame(t, text="Failure reasons for selected unit", padding=8)
        right.grid(row=0, column=1, sticky="nsew")
        self.reasons_label = ttk.Label(right, text="Select a unit on the left.")
        self.reasons_label.pack(anchor="w")
        self.reasons_editor = ListEditor(right, self.on_reasons_changed, height=14)
        self.reasons_editor.pack(fill="both", expand=True, pady=(6, 0))
        ttk.Label(right, foreground="gray",
                  text=f"'{OTHER}' is always offered when logging.").pack(anchor="w")

    def _sel_unit(self, box=None):
        box = box or self.units_box
        sel = box.curselection()
        return box.get(sel[0]) if sel else None

    def refresh_units_tab(self):
        keep = self._sel_unit()
        self.units_box.delete(0, "end")
        for i, u in enumerate(self.lg.list_units()):
            self.units_box.insert("end", u)
            if u == keep:
                self.units_box.selection_set(i)
        self.archived_box.delete(0, "end")
        for u in self.lg.list_units(archived=True):
            self.archived_box.insert("end", u)
        self.on_units_select()

    def on_units_select(self):
        unit = self._sel_unit()
        if unit:
            self.reasons_label.configure(text=f"Unit: {unit}")
            self.reasons_editor.set(self.lg.get_reasons(unit))
        else:
            self.reasons_label.configure(text="Select a unit on the left.")
            self.reasons_editor.set([])

    def on_reasons_changed(self, items):
        unit = self._sel_unit()
        if not unit:
            self.error("Select a unit first.")
            self.reasons_editor.set([])
            return False
        try:
            self.lg.set_reasons(unit, items)
        except LoggerError as e:
            self.error(e)
            return False
        self.on_unit_selected()

    def unit_add(self):
        name = simpledialog.askstring(
            "New unit type", "Name of the new unit type\n"
            f"(file will be: {self.lg.filename_for('<name>')})", parent=self)
        if not name:
            return
        try:
            self.lg.add_unit(name)
        except LoggerError as e:
            return self.error(e)
        self.unit_var.set(name.strip())
        self.refresh_all()

    def unit_rename(self):
        unit = self._sel_unit()
        if not unit:
            return self.error("Select a unit to rename.")
        new = simpledialog.askstring("Rename unit type", f"New name for '{unit}':",
                                     initialvalue=unit, parent=self)
        if not new or new.strip() == unit:
            return
        try:
            self.lg.rename_unit(unit, new)
        except LoggerError as e:
            return self.error(e)
        if self.unit_var.get() == unit:
            self.unit_var.set(new.strip())
        self.refresh_all()

    def unit_archive(self):
        unit = self._sel_unit()
        if not unit:
            return self.error("Select a unit to archive.")
        if not messagebox.askyesno("Archive", f"Move '{unit}' to the archive?\n"
                                   "Its data is kept and it can be restored.", parent=self):
            return
        try:
            self.lg.archive_unit(unit)
        except LoggerError as e:
            return self.error(e)
        self.refresh_all()

    def unit_restore(self):
        unit = self._sel_unit(self.archived_box)
        if not unit:
            return self.error("Select an archived unit to restore.")
        try:
            self.lg.restore_unit(unit)
        except LoggerError as e:
            return self.error(e)
        self.refresh_all()

    # ------------------------------------------------------------ settings tab

    def build_settings_tab(self):
        t = self.tab_settings
        t.columnconfigure(0, weight=1)

        f = ttk.LabelFrame(t, text="Data folder (can be a shared network drive)", padding=8)
        f.grid(row=0, column=0, sticky="ew")
        f.columnconfigure(0, weight=1)
        self.dir_var = tk.StringVar()
        ttk.Entry(f, textvariable=self.dir_var, state="readonly").grid(row=0, column=0,
                                                                         sticky="ew")
        ttk.Button(f, text="Change...", command=self.change_dir).grid(row=0, column=1, padx=4)
        ttk.Button(f, text="Open", command=lambda: open_folder(self.lg.data_dir)).grid(
            row=0, column=2)

        f = ttk.LabelFrame(t, text="File naming pattern", padding=8)
        f.grid(row=1, column=0, sticky="ew", pady=8)
        self.pattern_var, self.preview_var = tk.StringVar(), tk.StringVar()
        cb = ttk.Combobox(f, textvariable=self.pattern_var, values=PATTERN_PRESETS, width=30)
        cb.grid(row=0, column=0, sticky="w")
        ttk.Button(f, text="Apply (renames files)", command=self.apply_pattern).grid(
            row=0, column=1, padx=6)
        ttk.Label(f, textvariable=self.preview_var, foreground="gray").grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(4, 0))
        ttk.Label(f, foreground="gray",
                  text="Pick a preset or type your own. It must contain {unit}.").grid(
            row=2, column=0, columnspan=2, sticky="w")
        self.pattern_var.trace_add("write", lambda *a: self.update_preview())

        f = ttk.LabelFrame(t, text="Test types (shown when logging)", padding=8)
        f.grid(row=2, column=0, sticky="ew")
        self.types_editor = ListEditor(f, self.on_types_changed, height=5)
        self.types_editor.pack(fill="x")

        f = ttk.LabelFrame(t, text="Backups & export", padding=8)
        f.grid(row=3, column=0, sticky="ew", pady=8)
        ttk.Label(f, text="Backups kept per unit (0 = off):").pack(side="left")
        self.backups_var = tk.StringVar()
        sp = ttk.Spinbox(f, from_=0, to=1000, width=6, textvariable=self.backups_var,
                         command=self.save_backups)
        sp.pack(side="left", padx=4)
        sp.bind("<FocusOut>", lambda e: self.save_backups())
        ttk.Button(f, text="Open backups",
                   command=lambda: (os.makedirs(self.lg.backup_dir, exist_ok=True),
                                    open_folder(self.lg.backup_dir))).pack(side="left", padx=4)
        ttk.Button(f, text="Export all to Excel...", command=self.export).pack(side="right")

    def refresh_settings_tab(self):
        self.dir_var.set(self.lg.data_dir)
        self.pattern_var.set(self.lg.pattern)
        self.types_editor.set(self.lg.test_types)
        self.backups_var.set(str(self.lg.settings.get("max_backups", 20)))

    def update_preview(self):
        p = self.pattern_var.get()
        if "{unit}" in p:
            self.preview_var.set("Example: " + p.replace("{unit}", "PSU-200") + ".csv")
        else:
            self.preview_var.set("Pattern must contain {unit}")

    def change_dir(self):
        path = filedialog.askdirectory(parent=self, initialdir=self.lg.data_dir,
                                       title="Choose data folder")
        if not path:
            return
        try:
            set_data_dir(path)
            self.lg = FailureLogger()
        except (LoggerError, OSError) as e:
            return self.error(e)
        self.refresh_all()

    def apply_pattern(self):
        new = self.pattern_var.get()
        if new == self.lg.pattern:
            return
        if not messagebox.askyesno("Change pattern",
                                   "All unit files (including archived) will be renamed "
                                   f"to match '{new}'. Continue?", parent=self):
            return
        try:
            moves = self.lg.set_pattern(new)
        except LoggerError as e:
            return self.error(e)
        messagebox.showinfo("Pattern changed", f"{len(moves)} file(s) renamed.", parent=self)
        self.refresh_all()

    def on_types_changed(self, items):
        try:
            self.lg.set_test_types(items)
        except LoggerError as e:
            self.error(e)
            return False
        self.type_cb["values"] = [""] + self.lg.test_types
        self.rep_type_cb["values"] = [ALL] + self.lg.test_types

    def save_backups(self):
        try:
            self.lg.set_max_backups(self.backups_var.get())
        except (ValueError, LoggerError):
            self.backups_var.set(str(self.lg.settings.get("max_backups", 20)))

    def export(self):
        path = filedialog.asksaveasfilename(
            parent=self, defaultextension=".xlsx", filetypes=[("Excel", "*.xlsx")],
            initialfile=f"failures_{datetime.now():%Y-%m-%d}.xlsx")
        if not path:
            return
        try:
            self.lg.export_xlsx(path, include_archived=False)
        except LoggerError as e:
            return self.error(e)
        messagebox.showinfo("Export", f"Saved {path}", parent=self)


def main():
    App().mainloop()
    return 0


if __name__ == "__main__":
    main()
