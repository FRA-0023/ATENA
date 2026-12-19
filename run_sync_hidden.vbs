Set FSO = CreateObject("Scripting.FileSystemObject")
ScriptDir = FSO.GetParentFolderName(WScript.ScriptFullName)
PythonExe = FSO.BuildPath(ScriptDir, ".venv\Scripts\pythonw.exe")
SyncScript = FSO.BuildPath(ScriptDir, "sync_vault.py")

Set WshShell = CreateObject("WScript.Shell")
WshShell.Run """" & PythonExe & """ """ & SyncScript & """", 0, False
