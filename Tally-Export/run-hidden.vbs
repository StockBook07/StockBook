' Starts the Stockbook upload without showing a window (used by the scheduled task).
Dim here
here = Left(WScript.ScriptFullName, Len(WScript.ScriptFullName) - Len(WScript.ScriptName))
CreateObject("WScript.Shell").Run "powershell -NoProfile -ExecutionPolicy Bypass -File """ & here & "upload-to-stockbook.ps1""", 0, False
