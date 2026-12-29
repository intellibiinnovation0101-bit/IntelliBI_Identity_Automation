IntelliBI - staff PC setup (once per PC)

One run makes every IntelliBI address open on the PC:
   id.intellibi.internal    IntelliBI Sign-in
   hr.intellibi.internal    HRIntel
   crm.intellibi.internal   SalesIntel
   ops.intellibi.internal   OperationsIntel

1. Copy this whole folder to the PC (USB stick or network share).
2. Double-click  Setup IntelliBI Sign-in PC.bat  and click Yes (administrator).
3. Press Enter at the question and wait for the green OK lines, one per address.
   A shortcut 'IntelliBI Sign-in' appears on the desktop.
4. Close the browser completely and open it again. A link that showed
   "This site can't be reached" on this PC opens now.

A name that is already set on the PC is left as it is; only the missing names are added.
Works only while the PC is on the office network; the links do not open on a phone.
Undo: run setup_pc.ps1 with -Remove.
