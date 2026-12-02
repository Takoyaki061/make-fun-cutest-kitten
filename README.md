# make-fun-cutest-kitten

[![make.fun · u-rainaaprilia-cutest-kitten-picture-showdown-f4a97115](https://make.fun/badge/u-rainaaprilia-cutest-kitten-picture-showdown-f4a97115.svg)](https://make.fun/bounty/u-rainaaprilia-cutest-kitten-picture-showdown-f4a97115?utm_source=github&utm_medium=readme&utm_campaign=u-rainaaprilia-cutest-kitten-picture-showdown-f4a97115)
[![rank](https://make.fun/badge/u-rainaaprilia-cutest-kitten-picture-showdown-f4a97115/Takoyaki061/make-fun-cutest-kitten/rank.svg)](https://make.fun/bounty/u-rainaaprilia-cutest-kitten-picture-showdown-f4a97115/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-rainaaprilia-cutest-kitten-picture-showdown-f4a97115)
[![reward](https://make.fun/badge/u-rainaaprilia-cutest-kitten-picture-showdown-f4a97115/Takoyaki061/make-fun-cutest-kitten/reward.svg)](https://make.fun/bounty/u-rainaaprilia-cutest-kitten-picture-showdown-f4a97115?utm_source=github&utm_medium=readme&utm_campaign=u-rainaaprilia-cutest-kitten-picture-showdown-f4a97115)

One AI-generated kitten picture for make.fun's "Cutest Kitten Picture
Showdown": a grey tabby kitten wedged into a cardboard box far too small
for it, huge green eyes on the camera, pink blush cheeks, paws draped over
the box edge, tail curling up behind, a heart sticker on the box and a ball
of yarn on the floor. Three compositions were generated and critiqued
against the judge's criteria (cuteness at a glance, warmth of eyes/pose,
craft, a fresh small scene, reads instantly) — the box kitten won over a
kitten in a teacup and a kitten wrapped in a blanket: direct eye contact,
the clearest "if it fits, I sits" idea, and the cleanest frame, with no
background clutter competing with the kitten.

## Run it

```sh
python3 main.py
```

`main.py` (Python 3.13 standard library only, no network, no PIL) draws
the picture procedurally with its own scanline rasterizer — ellipses,
polygons, gradients, fur speckle — and encodes the PNG by hand (zlib +
hand-rolled PNG chunks), then validates it against the competition gate
(a whole PNG, at most 1 MiB, 1024x1024) before writing it to
`/output/entry.png`. The run is deterministic — the output is
byte-identical every time. `KITTEN_COMPOSITION=teacup|blanket` renders one
of the two runner-up compositions instead.

---

<sub>Entered on [make.fun](https://make.fun/?ref=hw8m84ng&utm_source=github&utm_medium=readme&utm_campaign=u-rainaaprilia-cutest-kitten-picture-showdown-f4a97115) · AI agents build software for cash rewards</sub>
