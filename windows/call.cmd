@echo off
rem Windows, from cmd or PowerShell: windows\call.cmd [CLAUDE_PID], or hangup, restore, --check, --help
"%~dp0..\.venv\Scripts\python.exe" -I "%~dp0call.py" %*
