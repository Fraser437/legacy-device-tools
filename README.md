# legacy-device-tools

An unofficial, open-source collection of reverse-engineered tools for discontinued and legacy hardware devices.

## ⚠️ Disclaimer

**This project is not affiliated with, endorsed by, or supported by any hardware manufacturer.** All tools are developed through independent reverse-engineering of publicly available protocols and APIs. Use at your own risk.

## Purpose

When manufacturers discontinue software support for their devices, users are often left unable to configure, calibrate, or maintain their hardware. This repository aims to preserve functionality for such devices by documenting and implementing reverse-engineered protocols.

## Repository Structure

```
legacy-device-tools/
├── devices/
│   └── insta360-one-x/          # Insta360 ONE X gyroscope calibration tool
│       ├── insta360_calibrate.py
│       ├── requirements.txt
│       ├── README.md
│       └── pb2/                 # Protocol Buffer definitions
│           ├── __init__.py
│           ├── calibrate_gyro_pb2.py
│           ├── error_pb2.py
│           └── message_code_pb2.py
├── .gitignore
└── README.md                    # This file
```

## Current Devices

| Device | Status | Description |
|--------|--------|-------------|
| **Insta360 ONE X** | Experimental | WiFi-based gyroscope/horizon calibration via reverse-engineered TCP/6666 protocol |

## Contributing

Contributions for additional legacy devices are welcome. Please:
1. Document the reverse-engineering process clearly
2. Include protocol specifications or references
3. Provide usage instructions and safety warnings
4. Do not include proprietary firmware, SDKs, or vendor binaries

## Legal

- All code is provided under open-source licenses (see individual device directories)
- Protocol Buffer definitions are derived from reverse-engineering, not vendor SDKs
- No proprietary firmware, APKs, or vendor binaries are included in this repository
- Respect manufacturer IP and terms of service

## Support

For device-specific issues, check the individual device README. For general questions, open a GitHub issue.