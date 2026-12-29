@echo off
"%~dp0python\pythonw.exe" -B -m openasrportal --settings-local --url-file "%~dp0PortalAdmin.url" %*
