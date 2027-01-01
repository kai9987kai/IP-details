# World map

The bundled world.json contains rounded outer rings and labels derived from
[Natural Earth 1:110m Admin 0 countries](https://www.naturalearthdata.com/downloads/110m-cultural-vectors/110m-admin-0-countries/).
The source is [public domain](https://www.naturalearthdata.com/about/terms-of-use/).
Run `python scripts/build_atlas.py` to reproduce it from the pinned v5.1.2
release. The script checks the source hash before writing. This generalized
overview omits small features and is unsuitable for boundary decisions.
