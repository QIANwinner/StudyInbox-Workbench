Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
dir = fso.GetParentFolderName(WScript.ScriptFullName)
shell.CurrentDirectory = dir
cmd = """" & dir & "\.venv\Scripts\pythonw.exe"" -X utf8 """ & dir & "\app.py"""
shell.Run cmd, 0, False
