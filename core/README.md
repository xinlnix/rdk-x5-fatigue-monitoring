# Core Runtime

This directory contains the closed detector runtime used by the public
verification package.

Current artifact:

- `fatigue_detector_py39.pyz`: CPython 3.9 bytecode zipapp generated from the
  private detector source.

Run it with:

```bash
python3 core/fatigue_detector_py39.pyz --help
```

If you need stronger source protection or another runtime environment, replace
the `.pyz` file with a platform-specific artifact such as:

- `fatigue_detector.exe` for Windows
- `fatigue_detector` for Linux/RDK
- `fatigue_detector.so` or `fatigue_detector.pyd` for extension-module based
  integration

Keep the private detector source out of Git.
