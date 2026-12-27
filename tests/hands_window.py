"""A small window of Windows itself, for trying out the hands. It writes down what arrives, one JSON line each.

hands_window.py <title> <file> [--hang] [--other-at <n>]. With --hang it answers nothing any more after the next press of
"Save". With --other-at another window comes to the front as soon as there are n letters in Notes.
"""
from __future__ import annotations

import json
import sys
import threading
import time
from pathlib import Path
from typing import Any

TITLE, FILE, HANGS = sys.argv[1], Path(sys.argv[2]), "--hang" in sys.argv
OTHER_AT = int(sys.argv[sys.argv.index("--other-at") + 1]) if "--other-at" in sys.argv else -1


def note(what: str, value: object = "") -> None:
    with FILE.open("a", encoding="utf-8") as file:
        file.write(json.dumps({"what": what, "value": value}, ensure_ascii=False) + "\n")


def open_window() -> None:
    import clr

    clr.AddReference("System.Windows.Forms")
    clr.AddReference("System.Drawing")
    from System.Drawing import Point, Size
    from System.Windows.Forms import (
        Application, Button, CheckBox, ComboBox, ComboBoxStyle, Form, FormStartPosition, GroupBox, Label, ListBox, MessageBox,
        MessageBoxButtons, NumericUpDown, OpenFileDialog, RadioButton, TextBox, TrackBar,
    )

    def add(to: Any, control: Any, name: str, x: int, y: int, width: int = 180, height: int = 24, text: str = "") -> Any:
        control.AccessibleName, control.Text = name, text
        control.Location, control.Size = Point(x, y), Size(width, height)
        to.Controls.Add(control)
        return control

    def new_form(title: str) -> Any:
        form = Form()
        form.Text, form.StartPosition, form.Location, form.Size = title, FormStartPosition.Manual, Point(40, 40), Size(640, 560)
        return form

    form = new_form(TITLE)
    title = add(form, TextBox(), "Title", 10, 10)
    title.TextChanged += lambda *_: note("title", title.Text)
    notes = add(form, TextBox(), "Notes", 10, 44, 280, 60)
    notes.Multiline = notes.AcceptsReturn = True
    notes.TextChanged += lambda *_: (note("notes", notes.Text), len(notes.Text) == OTHER_AT and show_other(f"{TITLE} again"))
    secret = add(form, TextBox(), "Password", 10, 112, text="hunter2")
    secret.UseSystemPasswordChar = True
    secret.TextChanged += lambda *_: note("password")
    fixed = add(form, TextBox(), "Order number", 210, 112, 80, text="A-17")
    fixed.ReadOnly = True
    colours = add(form, ListBox(), "Colours", 10, 146, 120, 60)
    colours.Items.AddRange(["Red", "Green", "Blue", *(f"Shade {n}" for n in range(40))])
    colours.SelectedIndexChanged += lambda *_: note("colour", str(colours.SelectedItem))
    size = add(form, ComboBox(), "Size", 150, 146, 120)
    size.DropDownStyle = ComboBoxStyle.DropDownList
    size.Items.AddRange(["Small", "Medium", "Large"])
    size.SelectedIndexChanged += lambda *_: note("size", str(size.SelectedItem))
    town = add(form, ComboBox(), "Town", 150, 180, 120)
    town.Items.AddRange(["Pune", "Delhi"])
    town.TextChanged += lambda *_: note("town", town.Text)
    town.SelectedIndexChanged += lambda *_: note("town chosen", str(town.SelectedItem))
    town.SelectionChangeCommitted += lambda *_: note("town meant", str(town.SelectedItem))
    group = add(form, GroupBox(), "", 10, 214, 280, 56, "Delivery")
    group.AccessibleName = None
    for place, name in enumerate(("Fast", "Slow")):
        choice = add(group, RadioButton(), None, 10 + 110 * place, 22, 100, text=name)
        choice.CheckedChanged += lambda sender, _: sender.Checked and note("option", sender.Text)
    tick = add(form, CheckBox(), None, 10, 280, text="Remember me")
    tick.CheckedChanged += lambda *_: note("tick", tick.Checked)
    loudness = add(form, TrackBar(), "Loudness", 10, 310, 180, 40)
    loudness.Maximum = 100
    loudness.ValueChanged += lambda *_: note("loudness", loudness.Value)
    copies = add(form, NumericUpDown(), "Copies", 210, 310, 80)
    copies.ValueChanged += lambda *_: note("copies", str(copies.Value))
    state = add(form, Label(), None, 10, 360, 400, text="Nothing saved yet")

    def button(name: str, y: int, press: Any) -> Any:
        found = add(form, Button(), None, 320, y, 200, 26, name)
        found.Click += lambda *_: (note("press", name), press())
        return found

    def save() -> None:
        state.Text = f"Saved {title.Text}"
        if HANGS:
            time.sleep(600)

    def ask() -> None:
        note("answer", str(MessageBox.Show(form, "Delete 3 chats?", "Chats", MessageBoxButtons.YesNo)))

    def show_other(title: str) -> None:
        other = new_form(title)
        add(other, Button(), None, 10, 10, text="Close this one").Click += lambda *_: other.Close()
        other.Show()

    later: list[Any] = []

    def show_later() -> None:
        from System.Windows.Forms import Timer

        timer = Timer()
        timer.Interval = 1000
        timer.Tick += lambda *_: (timer.Stop(), show_other(f"{TITLE} later"))
        later.append(timer)
        timer.Start()

    button("Save", 10, save)
    button("Clear chats", 44, ask)
    button("Open another", 78, lambda: show_other(f"{TITLE} again"))
    button("Open one later", 112, show_later)
    button("Pick a file", 146, lambda: OpenFileDialog().ShowDialog(form))
    button("", 180, lambda: None)
    greyed = button("Undo", 214, lambda: None)
    greyed.Enabled = False
    button("Close window", 248, form.Close)
    form.Shown += lambda *_: note("ready", form.Handle.ToInt64())
    Application.Run(form)


def main() -> None:
    import clr  # noqa: F401  (System is there only after it)
    from System.Threading import ApartmentState, Thread, ThreadStart

    thread = Thread(ThreadStart(open_window))
    # Message boxes and file dialogs need it.
    thread.SetApartmentState(ApartmentState.STA)
    thread.Start()
    while not thread.Join(200):
        threading.Event().wait(0.05)


if __name__ == "__main__":
    main()
