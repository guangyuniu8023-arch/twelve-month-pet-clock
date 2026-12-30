# twelve-month-pet-clock (十二个月的宠物日记)

In-app Agent skill: 12-month photo clock video with creamy hand-sketched dotted oval dial, hand-drawn 1–12 numerals, month-stepping clock hand with rosy pivot, trotting vector doodle puppy, and bottom handwritten signature (`year`, 720×960 @ 30fps, 12.0s H.264 MP4).

- **Effect ID**: `b5-year`
- **Output**: MP4 720×960 @ 30fps, 360 frames (12.0s)
- **In-App Compliant**: 100% offline deterministic rendering (Python stdlib + Pillow + NumPy + ffmpeg), bundled OFL fonts, clean silent MP4 when no BGM is supplied, zero external APIs or runtime downloads.

## Quick Usage

See [SKILL.md](SKILL.md) for the full in-app execution contract and [references/params.md](references/params.md) for all JSON parameters.

```bash
python3 scripts/render.py --out work_pet_clock --config-json '{"photos":["inputs/m1.jpg","inputs/m2.jpg"],"signature":"Little Days With You"}'
```

## License

MIT (see [LICENSE](LICENSE); bundled fonts licensed under SIL OFL 1.1 in `assets/fonts/OFL.txt`).
