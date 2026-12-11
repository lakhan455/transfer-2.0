@echo off
netsh advfirewall firewall add rule name="Local Dropzone TCP 8000" dir=in action=allow protocol=TCP localport=8000 profile=private remoteip=localsubnet
pause
