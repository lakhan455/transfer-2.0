# Transfer 2.0 — Offline Local Dropzone

Windows + mobile browser. Run setup-online.bat once, then start.bat. Turn off mobile data, enable phone hotspot, connect laptop, scan QR, enter PIN. No internet needed during transfer. Use trusted private networks only: HTTP is unencrypted. Instant download links expire in 10 minutes and anyone holding the link can download that file. No port forwarding. Shared/received files stay local. Physical device and large-file benchmarks are not yet verified.

For the standalone Windows build, download the artifact from GitHub Actions after a successful build. Extract and run Transfer.exe. Stop with Ctrl+C. Files are stored under the application folder. Use a writable folder. Firewall script is optional and requires administrator privileges. No automatic hotspot creation or interrupted upload resume.
