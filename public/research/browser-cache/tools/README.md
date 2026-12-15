# Browser-cache article tools

`simple_cache.py` is the Simple Cache reader used in [A 200 That Never Reached the Server](/posts/inside-chrome-http-cache/). Run it on a copy of the cache folder with the browser closed, never on a live profile.

```bash
python3 simple_cache.py Cache_Data --brief
python3 simple_cache.py Cache_Data --key Base.CG6
python3 simple_cache.py Cache_Data --key Base.CG6 --dump 64
```

`--brief` prints the status, body size and URL of each entry on one line. `--key` keeps entries whose key contains the text, and `--dump N` prints the first N bytes of both streams.

`simple_cache.py` reads any Chromium Simple Cache `_0` file backwards from the final EOF, so the first EOF's size field is never taken as the body length, and checks the CRCs, the key's SHA-256, and the file name.

[ccl_chromium_reader](https://github.com/cclgroupltd/ccl_chromium_reader) also reads Simple Cache, so you can cross-check the results. From its project root, after installing its upstream requirements:

```bash
python -m ccl_chromium_reader.ccl_chromium_cache Cache_Data recovered
```
