# Blueism Firmware Repository

Static firmware repository for Blueism Configurator.

## Layout

```text
public/
  manifest.json
  firmware/
    *.zip
tools/
  generate_manifest.py
```

Put DFU zip packages in `public/firmware/`, then run:

```bash
python3 tools/generate_manifest.py
```

Netlify publishes `public/`. The build command regenerates `public/manifest.json` before deploy.

## Package Requirements

The generator expects each zip to contain Nordic DFU `manifest.json` and at least one firmware image entry.

It extracts:

- board name
- bootloader variant
- target slot
- selected image name
- firmware version
- image size
- package size
- SHA-256

