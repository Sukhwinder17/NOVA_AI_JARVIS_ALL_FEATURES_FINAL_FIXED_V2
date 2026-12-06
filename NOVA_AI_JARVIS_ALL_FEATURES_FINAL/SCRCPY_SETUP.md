# NOVA fast Android mirroring (scrcpy)
Install the official Windows distribution once using `winget install --exact Genymobile.scrcpy`.
Restart NOVA after installing so it sees the new PATH. Alternatively extract the official Windows ZIP into `tools/scrcpy/` or set NOVA_SCRCPY to the full executable path.
Start NOVA using nova_remote_phone_main.py, then click FAST MIRROR · scrcpy. Select an authorized device and Start fast mirror.
The scrcpy video window is separate from the NOVA dashboard. Balanced mode caps resolution at 1280 and frame rate at 60, with 4 Mbps video.
Android must authorize ADB. A Firebase pairing does not grant debugging access. Use USB or Android Wireless debugging on a trusted network; never expose ADB ports on the public internet.
Wireless debugging may need reconnecting after changes in network or phone restart. This integration does not bypass Android security or provide permanent unattended access. Firebase remote phone functions remain available separately.
Official documentation: https://github.com/Genymobile/scrcpy
