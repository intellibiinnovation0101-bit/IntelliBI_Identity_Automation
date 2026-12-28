# Identity one-click deployment

Same steps and banners as SalesIntel / HRIntel.

| PC | Do |
|---|---|
| Dell | Double-click `deploy\Identity_Deploy_Dell.bat`. Check the summary, press **Y** to publish. |
| Office PC | Double-click `deploy\Identity_Deploy_OfficePC.bat`, click **Yes** for administrator. |

Dell banner: PUBLISHED / NOT PUBLISHED. Office banner: DEPLOYED / ROLLED BACK / ALREADY UP TO DATE / NOT DEPLOYED.
Logs: Dell `deploy\logs\`, Office PC `C:\IntelliBI_Backups\Identity\logs\`. Backups of the private files: `C:\IntelliBI_Backups\Identity\<date_time>` (newest 10).
`Identity_Deploy_OfficePC.bat --check` shows what would change and changes nothing.
Details: `identity_app\docs\DEPLOYMENT.md`.
