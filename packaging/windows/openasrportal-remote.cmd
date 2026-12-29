@echo off
"%~dp0python\python.exe" -B -m openasrportal --settings-remote --no-open --url-file "%~dp0PortalAdmin.url" %*
