# Insta360 ONE X Gyroscope Calibration Tool

A Python GUI application to recalibrate the gyroscope/horizon on your Insta360 ONE X camera via WiFi.

Since Insta360 discontinued the official ONE X app, this tool allows you to perform gyroscope calibration by connecting your computer to the camera's WiFi hotspot.

## ⚠️ Experimental Status

**This tool is experimental.** It uses a reverse-engineered protocol that is not officially documented or supported by Insta360. While the calibration command (`PHONE_COMMAND_CALIBRATE_GYRO`, message code 25) matches what the official mobile app sends, there are no guarantees it will work on all firmware versions or camera units. Use at your own risk. Always back up your footage before experimenting.

## Technical Details

| Parameter | Value |
|-----------|-------|
| **Connection** | WiFi (camera hotspot) |
| **Camera IP** | `192.168.42.1` (default) |
| **TCP Port** | `6666` |
| **Protocol** | Protocol Buffers over TCP |
| **Calibration Command** | `PHONE_COMMAND_CALIBRATE_GYRO` (code 25) |
| **Default WiFi Password** | `88888888` |

### Windows Wi-Fi / Routing Notes

- **You must connect your PC to the camera's WiFi hotspot directly.** The camera does not provide internet access while in this mode.
- Your regular internet connection will be unavailable while connected to the camera WiFi.
- If you have multiple network adapters, Windows may prefer the wrong interface. You may need to:
  - Temporarily disable other network adapters
  - Set the camera WiFi adapter metric lower (higher priority) in adapter settings
  - Run `route print` to verify traffic to `192.168.42.1` goes through the camera WiFi adapter
- Windows Firewall may block port 6666. Allow the Python executable through the firewall or temporarily disable the firewall for private networks.
- The camera's DHCP server assigns IPs in the `192.168.42.x` range. Your PC should receive `192.168.42.2` or similar.

## Features

- Simple GUI interface (no command line required)
- Connects via WiFi (no special firmware or USB drivers needed)
- Sends the official `CalibrateGyro` command (message code 25) used by the Insta360 mobile app
- Real-time log output showing connection status and calibration progress
- Clear instructions for proper calibration procedure

## Requirements

- Python 3.8+
- `protobuf` package (`pip install protobuf==3.20.3`)

## Installation

```bash
# From repository root
cd devices/insta360-one-x

# Install dependencies
pip install -r requirements.txt
```

## Usage

### 1. Prepare the Camera

1. **Power on** your Insta360 ONE X
2. The camera creates a WiFi hotspot (SSID usually starts with `Insta360_`)
3. **Connect your computer** to this WiFi network
   - Default password: `88888888`
4. Verify connection by visiting `http://192.168.42.1` in a browser (should show camera interface)

### 2. Run the Calibration Tool

```bash
python insta360_calibrate.py
```

### 3. Calibrate

1. In the app, click **Connect** (uses default IP 192.168.42.1, port 6666)
2. Wait for "Connected" status (green)
3. **IMPORTANT**: Place the camera **UPRIGHT** on a **LEVEL, STABLE** surface
4. Keep the camera **COMPLETELY STILL** during calibration
5. Click **Calibrate Gyroscope**
6. Wait for confirmation message

## How It Works

The tool implements the Insta360 WiFi protocol (TCP port 6666) using Protocol Buffers, based on reverse-engineering by the [insta360-wifi-api](https://github.com/RigacciOrg/insta360-wifi-api) project (GPLv3).

The calibration command (`PHONE_COMMAND_CALIBRATE_GYRO`, code 25) is the same command used by the official Insta360 mobile app when you perform gyroscope calibration through the app's settings.

Protocol Buffer definitions in `pb2/` were extracted from the Insta360 Android APK (v1.42.1) and compiled for Python.

## Troubleshooting

| Issue | Solution |
|-------|----------|
| "Connection Failed" | • Ensure PC is connected to camera WiFi (not your regular WiFi)<br>• Check password is `88888888`<br>• Verify IP is `192.168.42.1`<br>• Disable firewall temporarily for port 6666 |
| "Calibration Failed" | • Ensure camera is perfectly upright and level<br>• Keep camera completely still during calibration<br>• Restart camera and try again<br>• Try calibrating multiple times |
| Camera not found | • Make sure camera is powered on<br>• Check WiFi is enabled on camera<br>• Reset camera WiFi if needed |
| Windows routing issues | • Disable other network adapters temporarily<br>• Check `route print` for 192.168.42.1 route |

## Calibration Tips

- Use a bubble level to ensure the surface is perfectly horizontal
- Place camera on a stable table, not on your lap or a wobbly surface
- Don't touch the camera during calibration (takes ~5-10 seconds)
- If horizon is still off, repeat calibration 2-3 times
- Calibrate at room temperature for best results

## Files

```
devices/insta360-one-x/
├── insta360_calibrate.py    # Main GUI application
├── requirements.txt          # Python dependencies (protobuf==3.20.3)
├── README.md                 # This file
└── pb2/                      # Protocol Buffer definitions
    ├── __init__.py
    ├── calibrate_gyro_pb2.py # CalibrateGyro message (code 25)
    ├── error_pb2.py          # Error response message
    └── message_code_pb2.py   # All message code definitions
```

## License

Based on [insta360-wifi-api](https://github.com/RigacciOrg/insta360-wifi-api) by Niccolo Rigacci (GPLv3).

This tool is provided as-is for educational and personal use. Use at your own risk.

## Disclaimer

This is an unofficial tool. The protocol is reverse-engineered and not officially supported by Insta360. While the calibration command is the same one used by the official app, there's no guarantee it will work on all firmware versions. Always back up your footage before experimenting.