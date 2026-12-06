# NOVA fast Android mirroring (scrcpy)
Install the official Windows distribution once using `winget install --exact Genymobile.scrcpy`.
Restart NOVA after installing so it sees the new PATH. Alternatively extract the official Windows ZIP into `tools/scrcpy/` or set NOVA_SCRCPY to the full executable path.
Start NOVA using nova_remote_phone_main.py, then click FAST MIRROR · scrcpy. Select an authorized device and Start fast mirror.
The scrcpy video window is separate from the NOVA dashboard. Balanced mode caps resolution at 1280 and frame rate at 60, with 4 Mbps video.
Android must authorize ADB. A Firebase pairing does not grant debugging access. Use USB or Android Wireless debugging on a trusted network; never expose ADB ports on the public internet.
Wireless debugging may need reconnecting after changes in network or phone restart. This integration does not bypass Android security or provide permanent unattended access. Firebase remote phone functions remain available separately.
Official documentation: https://github.com/Genymobile/scrcpy

## Guided wireless pairing
On Android 11 or later, open Developer options > Wireless debugging on the same trusted Wi-Fi. Use Pair device with pairing code. Enter its displayed IP:port and six-digit code in NOVA, and enter the separate IP:port from the main Wireless debugging screen. Click Pair & connect once. NOVA saves the authorized endpoint, not the pairing code. Later click CONNECT & CONTROL PHONE. If the phone changes port or network, update the connection address. For a new device, explicitly select it before starting.
Tailscale is optional and must be installed and authorized separately on both devices. Android's ADB listener may not be reachable over a VPN, so this does not guarantee cross-network ADB. Do not forward public ADB ports. Firebase remains the remote option when ADB is unreachable.
