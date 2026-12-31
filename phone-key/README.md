# Nexus Phone Key (Android)

The phone side of NexusOS sign-in methods: approve sign-ins with your fingerprint, face or
PIN, unlock remotely, and let your computer notice the phone nearby. See
[docs/nexus-auth.md](../docs/nexus-auth.md) for the whole design.

- Android 11 (API 30) or later. QR scanning uses Google Play services. Without them, paste
  the code from **Copy code** in the Command Center's Add phone wizard.
- Each pairing has two P-256 keys made inside the Android Keystore (StrongBox when available),
  and neither can be exported:
  - a **device key** that signs requests;
  - an **approval key** that needs a fingerprint, face or PIN for every signature.
- The computer is trusted only by the SHA-256 fingerprint of its certificate, which comes from
  the QR code. The app only connects to private-network addresses and allows no cleartext.
- Before signing anything, the app checks that the request is for:
  - this pairing's computer;
  - this phone;
  - this account;
  - a known request type;
  - a time that hasn't expired.
- Nothing is backed up or transferred to another phone. A new phone is paired again.
- Bluetooth proximity only advertises a 12-byte identifier that changes every 30 seconds.
  The app never scans, connects or uses location.
- **Use as camera** streams the back or front camera to a paired computer whose administrator
  turned the phone camera on. It uses the camera permission only while streaming, keeps a
  notification with Stop up, and saves nothing.

## Build

```
cd phone-key/android
gradle testDebugUnitTest lintDebug assembleDebug    # Gradle 8.14, JDK 17+, Android SDK 35
```

CI (`.github/workflows/android.yml`) checks that Gradle download against its published
checksum, then builds and uploads the debug APK as an artifact. Release signing is not set up.
A release APK needs a signing key that is kept out of the repository.

## Protocol tests

`app/src/test/resources/vectors.json` is generated from authd's own code:

```
python3 phone-key/tools/make_vectors.py
```

`ProtocolTest` checks the app against it byte for byte:

- the pairing transcript, HMAC proof and confirmation code;
- signed requests;
- proximity identifiers;
- the challenge checks.

CI fails if the vectors are out of date.
