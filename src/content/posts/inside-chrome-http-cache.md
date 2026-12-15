---
title: "A 200 That Never Reached the Server: Inside Chrome's HTTP Cache"
published: 2026-12-02
description: "How Chrome decides to reuse, check, or replace a response, and what that looks like in DevTools, Wireshark, and the Simple Cache files it writes on Linux, on a real site."
tags: [Browser Forensics, DFIR, Chromium, HTTP, Caching]
category: Browser Forensics
image: /covers/post-chrome-http-cache.png
draft: false
tocDepth: 3
---

Hey again,

Lately I've been digging into browser caching. I knew the browser saved responses, but I wanted to know when and also understand how it decides to use them again and what traces those decisions leave in its files.

Chrome can show `200 OK` for a resource even when the server received no request. Where did the bytes come from? If we examine Chrome's saved cache files later, can we tell whether it reused the response, checked it with the server, or downloaded a replacement? What do the timestamps in those files tell us about a visit?

This is the first post a series I am starting about this. Here I answer the first question on a real site, with DevTools, Wireshark, and the files Chromium writes on Linux.

If HTTP is new to you, start with the recap. If not, jump to [which cache answered](#which-cache-answered).

## A quick recap: one page, many requests

Opening a page starts with one request, for the HTML. While reading it, the browser finds the CSS, scripts, fonts, and images and requests each one. Every response carries its own headers saying whether it may be saved and for how long. [MDN's HTTP overview](https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/Overview) covers this from zero.

[![A page load broken into separate HTML, CSS, JavaScript, and image requests](/research/browser-cache/diagrams/one-page-many-requests.svg)](/research/browser-cache/diagrams/one-page-many-requests.svg)
*This is for example a simple diagram of my website here.*

On HTTPS all of this runs inside TLS, so the network sees encrypted records, not URLs or headers. HTTP/2 also puts every request on one connection, each on its own numbered stream. The Wireshark part needs both facts.

Here is the first visit to my site in Chrome DevTools (Network tab):

[![DevTools Network panel on the first visit, with the Size column and the request summary highlighted](/research/browser-cache/screenshots/devtools-first-visit.png)](/research/browser-cache/screenshots/devtools-first-visit.png)

*First visit: 11 requests and 1.4 MB downloaded. Every row in the Size column is a byte count, so every response came over the network.*

Keep an eye on the Size column. When a response comes from a cache, DevTools shows where instead of a byte count: `(memory cache)`, `(disk cache)`, or `(ServiceWorker)`.

## Which cache answered?

"Cache" means several different things in a browser, and each keeps its data in a different place:

[![The layers a request passes: memory cache, service worker, HTTP cache, then the network, a CDN cache and the origin](/research/browser-cache/diagrams/chrome-cache-layers.svg)](/research/browser-cache/diagrams/chrome-cache-layers.svg)

| Mechanism | Who manages it | What it holds | Where I look |
| --- | --- | --- | --- |
| Renderer memory cache | Blink/resource loader | Resources reused inside a renderer | RAM and live browser instrumentation |
| Service Worker Cache Storage | Site JavaScript through the Cache API | Responses chosen or even created by the site | `Default\Service Worker\CacheStorage` |
| Private HTTP cache | Browser network stack | Stored HTTP responses governed by cache semantics | `Default/Cache/Cache_Data` |
| V8 code cache | JavaScript and WebAssembly engines | Compiled code and metadata | `Default\Code Cache\js` and `Default\Code Cache\wasm` |
| Shared web cache | CDN, reverse proxy, gateway, or application | Responses reused across clients | Server-side infrastructure, response headers, and network evidence |

Chromium's [HTTP-cache design note](https://www.chromium.org/developers/design-documents/network-stack/http-cache/) warns not to confuse the browser-process HTTP cache with Blink's in-memory cache in the renderer. The [disk-cache API](https://chromium.googlesource.com/chromium/src/+/main/net/disk_cache/) is also used by more than one feature, so two directories can share a file format without being the same cache.

This post is about the private HTTP cache, the one that survives a restart and lands in the profile. The CDN cache shows up too: my site's first response already said `x-cache: HIT`, and that hit was Fastly's, not Chrome's.

## What makes a response cacheable, and who decides?

Three parties have a say: the server's headers, the request's own cache instructions, and the browser, which applies [RFC 9111](https://www.rfc-editor.org/rfc/rfc9111.html) plus its own stricter policy.

Here is the first response from my site, as Wireshark decrypted it:

[![All 24 response headers of frame 822, with the freshness, validator, CDN and Vary headers boxed](/research/browser-cache/screenshots/wireshark-cache-headers.png)](/research/browser-cache/screenshots/wireshark-cache-headers.png)

*Frame 822, the page's `200 OK`. Red decides freshness, blue are the validators, green is the CDN, purple joins the cache key.*

- `cache-control: max-age=600`: any cache may reuse it for 600 seconds.
- `etag` and `last-modified`: validators, used later to ask "has this changed?"
- `age: 62`: a shared cache had already held this copy for 62 seconds.
- `x-cache: HIT`: Fastly answered from its own cache.
- `vary`: adds a request header to the cache key.

Did you notice `expires` is three minutes **before** `date`? By `Expires` alone the response is stale on arrival, but [RFC 9111 section 5.3](https://www.rfc-editor.org/rfc/rfc9111.html#section-5.3) makes a cache ignore `Expires` when `max-age` is present.

Chrome's `HttpCache::Transaction` sits between the page's request and the network. Its [state machine](https://www.chromium.org/developers/design-documents/network-stack/http-cache/) can open an entry, use it, validate it, replace it, or create one. It picks by answering four questions, one per section below:

1. [May this response be stored?](#storage-is-not-limited-to-200-ok)
2. [Does the stored key match?](#the-cache-key-is-larger-than-the-url)
3. [Is it still fresh?](#freshness-is-an-age-calculation)
4. [If it's stale, can it be validated instead of downloaded again?](#validators-turn-a-stale-hit-into-a-conditional-request)

The [request itself](#the-request-can-change-cache-behavior-too) can change every answer.

### Storage is not limited to `200 OK`

Keeping a copy and reusing it without asking the server are separate decisions. A copy that can be reused without asking is **fresh**, and how long it stays fresh is its **freshness lifetime**. That lifetime comes from one of two places:

- Explicit: the server states it. `max-age=600` means 10 minutes, and `Expires` gives an end date.
- Heuristic: the server says nothing, so the cache guesses. The usual guess is 10% of the time since `Last-Modified`, so a file unchanged for 10 days is treated as good for one day.

[RFC 9111 section 3](https://www.rfc-editor.org/rfc/rfc9111.html#section-3) lets a cache store a final response to a method it understands, unless `no-store` forbids it (or `private`, for a shared cache). With no explicit lifetime, the status must be one [RFC 9110](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.1) calls *heuristically cacheable* (a cache may guess for it): 200, 203, 204, 206, 300, 301, 308, 404, 405, 410, 414, and 501. Those mean the same thing every time ("here's the page", "moved for good", "doesn't exist"). A `302` (temporary redirect) or a `500` is temporary, and a guessed lifetime could keep serving an old redirect or a fixed error, so those need explicit headers.

A `304 Not Modified` is never stored on its own. It means "your copy is still good" and has no body, so [section 4.3.4](https://www.rfc-editor.org/rfc/rfc9111.html#section-4.3.4) merges its headers into the entry that's already there.

Chrome stores more and reuses less. What I mean is, in the 154 source, [`HttpCache::Transaction`](https://chromium.googlesource.com/chromium/src/+/refs/tags/154.0.8037.58/net/http/http_cache_transaction.cc) sends most methods other than `GET` and `HEAD` straight to the network. When it writes a response, only three things stop the write: a certificate error, `no-store`, or a "shared resource" (a cache-sharing experiment) without `public`. The status code only matters later, when [`GetFreshnessLifetimes`](https://chromium.googlesource.com/chromium/src/+/refs/tags/154.0.8037.58/net/http/http_response_headers.cc) decides how long the stored copy can be reused:

| The response has | Status | Chrome's freshness lifetime | When the page needs it again |
| --- | --- | --- | --- |
| `max-age` or `Expires` | any | what the header says | reused without asking until that runs out |
| neither | `200`, `203`, `206` | 10% of the time since `Last-Modified` (0 without it, or with `must-revalidate`) | reused for that long, then checked |
| neither | `300`, `301`, `308`, `410` | forever | reused without asking until the entry is evicted or the cache is cleared |
| neither | anything else (`302`, `404`, `204`, ...) | 0, stale on arrival | checked with the server before every reuse |

So Chrome guesses less than the RFC allows: the RFC lets a cache guess a lifetime for a `404`, and Chrome gives it zero.

To check this, I ran Chromium 150 again with a fresh profile and visited my site, `/posts` (GitHub Pages answers with a `301` to `/posts/`), a page that doesn't exist, and seven other sites. Then I closed it and listed every entry with my [`simple_cache.py`](/research/browser-cache/tools/simple_cache.py):

[![The parser counting stored entries by status code, then listing the 404, the two 301s and the two 302s with their body sizes](/research/browser-cache/screenshots/chrome-stored-status-codes.png)](/research/browser-cache/screenshots/chrome-stored-status-codes.png)

*380 entries, 16 of them not `200`. The `400`s are Chrome's own autofill lookups, the `204`s are pings, and the `206`s are videos stored as ranges.*

- The `404` had an `etag` and nothing else for caching (no `Cache-Control`, `Expires`, or `Last-Modified`), so it's the table's last row: all 4,070 bytes on disk with a lifetime of zero. On a revisit, Chrome would send `If-None-Match: W/"6af7bb07-2ad5"` and reuse the body only if GitHub answered `304`.
- Both `301`s carry `max-age` (600 s for mine, 30 days for MDN's), so the first row applies and "forever" never kicks in. Their bodies are 0 bytes: Chrome kept only the headers, `Location` among them.
- The `302` from `redirector.gvt1.com` came with `no-cache, must-revalidate`, so it's never fresh, and it's on disk anyway. It's Chrome fetching its spell-check dictionary.

So redirects and error pages in `Cache_Data` record requests the same way `200`s do, including ones the user never made.

Range responses are a special case: Chrome keeps a `206` only under extra conditions, which we'll get to [later](#the-video-a-sparse-entry). All five videos in this run (my site's `hero.mp4` among them) were stored as sparse entries.

### What the common directives do

Ten real responses from that run, picked so each shows a different directive:

[![Wireshark listing ten responses with their Cache-Control values, one directive boxed in each row, green for directives Chrome reads and orange for ones it ignores](/research/browser-cache/screenshots/wireshark-cache-control-directives.png)](/research/browser-cache/screenshots/wireshark-cache-control-directives.png)

*Green: Chrome's cache acts on it. Orange: meant for shared caches, or not implemented in Chrome. The URI column drops `https://`.*

| Directive | What RFC 9111 says | What Chrome 154's network stack does |
| --- | --- | --- |
| `max-age=N` | Fresh for `N` seconds of current age | Sets the freshness lifetime, beats `Expires` |
| `no-cache` | May store, validate before every reuse | Never fresh (`Pragma: no-cache` too) |
| `no-store` | Don't store the request or response | The entry isn't written |
| `must-revalidate` | Once stale, no reuse without validation | Turns off `stale-while-revalidate` and the `Last-Modified` heuristic |
| `stale-while-revalidate=N` | A stale copy may be used for `N` s while a check runs in the background | Used as written |
| `immutable` | No revalidation on reload while fresh | Only overrides `Pragma: no-cache`, reloads already skip subresource checks |
| `private` | Shared caches must not store it | Ignored: a browser cache is private anyway |
| `public` | Storage allowed where shared caches would refuse | Only read by the shared-resource experiment |
| `s-maxage=N` | Lifetime for shared caches | Ignored |
| `stale-if-error=N` | A stale copy may be used when validation fails | Ignored |

The two `stale-` directives come from [RFC 5861](https://www.rfc-editor.org/rfc/rfc5861.html) and `immutable` from [RFC 8246](https://www.rfc-editor.org/rfc/rfc8246.html).

Wikipedia's row is a good exercise. For Chrome, only `max-age=0` and `must-revalidate` count, so the article is stored, never fresh, and checked on every visit. `s-maxage=0` and `private` are for shared caches.

`no-cache` and `no-store` cause the most mistakes in examinations:

- A `no-cache` body can be fully on disk, and Chrome can show it again without asking the server. Back/forward and session-restore navigations set [`LOAD_SKIP_CACHE_VALIDATION`](https://chromium.googlesource.com/chromium/src/+/refs/tags/154.0.8037.58/content/browser/renderer_host/navigation_request.cc), and the cache transaction then skips every freshness check, `no-cache` and `must-revalidate` included.
- `no-store` forbids intentional HTTP-cache storage, but RFC 9111 says it's [not a complete privacy mechanism](https://www.rfc-editor.org/rfc/rfc9111.html#name-no-store-2). Packets, the pagefile, renderer memory, and Cache Storage written by the site are all outside its reach.

### The cache key is larger than the URL

Matching starts with the URL and method. `Vary: Accept-Encoding` adds a condition: the new request's `Accept-Encoding` must match the original's, which Chromium's [`HttpVaryData`](https://chromium.googlesource.com/chromium/src/+/refs/tags/154.0.8037.58/net/http/http_vary_data.cc) checks against a stored digest. `Vary: *` never matches a later request, even if Chrome keeps the response on disk.

Since Chrome 86 the key also carries a network partition: the top-level site and the frame site. Before that, site A could tell whether a resource from site C was in your cache because site B had loaded it. Chrome's [partitioning post](https://developer.chrome.com/blog/http-cache-partitioning) and the [Fetch standard](https://fetch.spec.whatwg.org/#http-cache-partitions) describe the boundary. For us, the same URL can appear on disk several times, once per site that loaded it.

[![HxD showing the partitioned key inside the saved Chrome entry](/research/browser-cache/screenshots/chrome-inline-key-hxd.png)](/research/browser-cache/screenshots/chrome-inline-key-hxd.png)

*A saved key from my Windows lab. It starts with `1/0/_dk_`, then the top-frame site, the frame site, and the resource URL.*

Chrome 141 added [`No-Vary-Search` support](https://developer.chrome.com/release-notes/141#no-vary-search_support_for_the_http_disk_cache) to the disk cache. Normally the whole query string is part of the key, so `/article?id=7&utm_source=mail` and `/article?id=7&utm_source=twitter` are two separate entries. With this header the server says which parts of the query don't change the response:

- `params` ignores every parameter.
- `params, except=("id")` ignores every parameter except `id`.
- `key-order` ignores only the order, so `?a=1&b=2` and `?b=2&a=1` match.

A request can then be answered from an entry saved under a different URL. I didn't test that lookup here. Chrome keeps these rules in a `Cache/No_Vary_Search` folder next to `Cache_Data`, and in my run it was nearly empty: a 20-byte `snapshot.baf` and a 4-byte `journal.baj`.

### Freshness is an age calculation

A response is fresh while its current age is below its freshness lifetime. RFC 9111 takes the lifetime from `s-maxage` (shared caches only), then `max-age`, then `Expires - Date`, then the [heuristic guess](#storage-is-not-limited-to-200-ok) when the server gave nothing explicit.

The current age accounts for the server's `Date`, an `Age` added by a shared cache, the request/response delay, and time spent in the cache:

```text
apparent_age          = max(0, response_time - date_value)
response_delay        = response_time - request_time
corrected_age_value   = age_value + response_delay
corrected_initial_age = max(apparent_age, corrected_age_value)
current_age           = corrected_initial_age + (now - response_time)
```

With my site's numbers, `age_value` is 62 and the delay about 0.06 s, so the copy started at about 62 seconds old and had roughly 538 of its 600 seconds left. The second visit came 12 seconds later, still fresh.

`Age` doesn't reset when Chrome stores the response. On [MDN's caching guide](https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/Caching), the document arrived with `max-age=3600` and `Age: 3213`, leaving about 387 of its 3,600 seconds. In my Windows lab, an entry with `max-age=31536000` (one year) was 59.553 days old when requested again, and Chrome returned it without contacting the server.

### Validators turn a stale hit into a conditional request

An `ETag` becomes `If-None-Match`, `Last-Modified` becomes `If-Modified-Since`. If nothing changed, the server answers `304 Not Modified` with no body, and the cache merges the new headers with the body it has and hands the page a `200`. A full response instead replaces the old entry. Without a validator, the browser can only send an unconditional request.

Here is one from the same run: a `fetch()` with `cache: 'no-cache'` for my stylesheet, which Chrome already had on disk.

[![Wireshark showing the conditional request with cache-control max-age=0, if-none-match and if-modified-since boxed, and the 304 answer in the next row](/research/browser-cache/screenshots/wireshark-validators.png)](/research/browser-cache/screenshots/wireshark-validators.png)

*Chrome copies both validators from the stored entry and adds `max-age=0`, so caches on the way check too. Frame 2777 is the `304`, the page still got a `200`.*

### The request can change cache behavior too

The Fetch API lets a request pick a cache mode, and the [Fetch standard's cache-mode table](https://fetch.spec.whatwg.org/#concept-request-cache-mode) is more precise than the option names suggest. In the same run, I called `fetch()` on my stylesheet, which Chrome already had, once per mode in this order and 1.5 seconds apart:

| Mode | What the Fetch standard says | What happened |
| --- | --- | --- |
| `default` | Use a fresh match, revalidate a stale one, fetch normally on a miss | Answered from disk |
| `no-cache` | Send a conditional request when a stored response exists | `304` (frame 2777) |
| `reload` | Bypass the stored response on the way out, then may update the cache with the new one | `200` (frame 2783), written back |
| `no-store` | Behave as if there were no HTTP cache for this fetch | `200` (frame 2801), not written |
| `force-cache` | Accept a match without considering staleness | Answered from disk |
| `only-if-cached` | Return a match or a network error, same-origin mode only | Answered from disk |

[![Wireshark showing only three requests for six fetches, with the reload request selected and its pragma and cache-control headers boxed](/research/browser-cache/screenshots/wireshark-fetch-cache-modes.png)](/research/browser-cache/screenshots/wireshark-fetch-cache-modes.png)

*Six fetches, three requests. The three modes answered from disk (the copy was still fresh) left no frames.*

`reload` and `no-store` put the same two headers on the wire, so the difference only shows on disk: afterwards the stored stylesheet had `date: 23:38:30` and `age: 2`, which is frame 2783's response. `reload` wrote its `200` back, `no-store` didn't.

A normal reload is a request-side change too. Since 2017, Chrome [validates only the main resource](https://blog.chromium.org/2017/01/reload-reloaded-faster-and-leaner-page_26.html) on reload and loads the rest normally. DevTools' "Disable cache", service workers, and `fetch()` options can all change the path, so response time alone can't label a hit.

## Trying it on a real site: DevTools

Enough theory. I visited [my website](https://immortal-ibr.github.io/) three times in Chromium `150.0.7871.181` on Linux, with a fresh profile and DevTools open:

1. first visit,
2. navigate to `about:blank`, then visit again (no Reload button),
3. press Reload.

While it ran, we can capture the traffic and `SSLKEYLOGFILE` saved the TLS session keys so Wireshark could decrypt it later. I added `--disable-quic` to keep everything on TCP.

[![The Immortal-ibr homepage used for the live test](/research/browser-cache/screenshots/immortal-ibr-visit1-page.png)](/research/browser-cache/screenshots/immortal-ibr-visit1-page.png)

*The page under test. Its HTML loads one stylesheet, one script, a poster image, a hero video, five fonts, and a favicon.*

The first visit is the screenshot in the recap: 11 requests, all over the network. Here's the second:

[![DevTools on the second visit, every Size cell reads disk cache and nothing was transferred](/research/browser-cache/screenshots/devtools-second-visit.png)](/research/browser-cache/screenshots/devtools-second-visit.png)

*Second visit: 10 requests, all `(disk cache)`, 0 B transferred. Every response was still inside its 600 seconds.*

Why 10 and not 11? Favicons have a cache of their own. Chrome stores the icon in the profile's `Favicons` database, mapped to the page URL, and [checks it first](https://chromium.googlesource.com/chromium/src/+/refs/tags/154.0.8037.58/components/favicon/core/favicon_handler.cc). The first visit had already saved `favicon.png` there for my homepage, so Chrome didn't request it at all, not even from the HTTP cache. Everything else, including the document, came from the HTTP cache without a single packet: the `200` that never reached the server.

Then I pressed Reload:

[![DevTools after Reload: the document is 304, most assets come from memory cache, the video and favicon from disk cache](/research/browser-cache/screenshots/devtools-reload.png)](/research/browser-cache/screenshots/devtools-reload.png)

*Reload: the document went to the server and got `304`, 142 B crossed the wire in total.*

Three different answers on one page:

- The document shows `304`. Reload forces a check of the main resource even though it was still fresh.
- Script, CSS, image, and fonts came from `(memory cache)`, Blink's cache inside the renderer. No request even reached the network stack.
- The video (`206`) and the favicon came from `(disk cache)`. Reload [marks the page's favicon out of date](https://chromium.googlesource.com/chromium/src/+/refs/tags/154.0.8037.58/components/favicon/content/content_favicon_driver.cc), so Chrome fetched it again. The media player and the favicon downloader load those without Blink's memory cache.

## Watching the same visits in Wireshark

DevTools shows what the browser thinks happened. A packet capture shows what actually crossed the wire, and in a real case it's often all you have. So let's look at it: first without the TLS keys, then with them.

### Step 1: DNS

Filter `dns.qry.name == "immortal-ibr.github.io"`:

[![Wireshark DNS filter showing the A and HTTPS queries and four A answers](/research/browser-cache/screenshots/wireshark-dns-answer.png)](/research/browser-cache/screenshots/wireshark-dns-answer.png)

*Frames 776 to 779. Chrome asked for the [A record](https://www.cloudflare.com/learning/dns/dns-records/dns-a-record/) and the [HTTPS record](https://www.rfc-editor.org/rfc/rfc9460.html) (type 65) at the same time. The A answer has four GitHub Pages addresses.*

The HTTPS record can advertise HTTP/3 and Encrypted Client Hello keys, GitHub had none (frame 779 answers with an SOA). DNS gives you a likely endpoint, not a page view or a cache hit, and DNS over HTTPS would hide all of it.

### Step 2: the connection, without keys

Filter `tcp.stream == 11`, the connection to `185.199.109.153`:

[![Wireshark TCP stream 11 without TLS keys: SNI is readable, the GET and 200 are only Application Data](/research/browser-cache/screenshots/wireshark-no-keys.png)](/research/browser-cache/screenshots/wireshark-no-keys.png)

*Without keys, the Client Hello (frame 784) still names the host in SNI. The GET in frame 804 and the 200 OK in frame 822 are just "Application Data".*

Without keys we get the IPs, the SNI host name, the timing, and the record sizes, but no URL, status, or cache header. [Encrypted Client Hello](https://datatracker.ietf.org/doc/draft-ietf-tls-esni/) would hide the SNI too. So on encrypted traffic, a browser cache hit only shows up as packets that never happened.

### Step 3: load the TLS keys

Chromium wrote its session secrets to the file named in `SSLKEYLOGFILE`. In Wireshark, right-click any TLS row, open **Protocol Preferences**, and set **(Pre)-Master-Secret log filename**. [Wireshark's TLS page](https://wiki.wireshark.org/TLS) covers other key sources.

[![Wireshark context menu path to the TLS key log setting](/research/browser-cache/screenshots/wireshark-keylog-menu.png)](/research/browser-cache/screenshots/wireshark-keylog-menu.png)

### Step 4: all three visits on one screen

Filter `tcp.stream == 11 && http2.type == 1` shows only [HTTP/2 HEADERS frames](https://www.rfc-editor.org/rfc/rfc9113.html#name-frame-definitions), so one line is a request or a response:

[![Decrypted HTTP/2 HEADERS frames for the three visits: 11 GETs, then nothing, then GET and 304](/research/browser-cache/screenshots/wireshark-three-visits.png)](/research/browser-cache/screenshots/wireshark-three-visits.png)

*Visit 1 is 11 GETs between 4.37 and 4.92 s (frames 883 and 884 each carry two). Visit 2 at 16.5 s has nothing. The reload at 24.7 s is one GET and one 304.*

How do I know the second visit didn't use another connection? I checked every stream: `ip.addr == 185.199.108.0/22 && frame.time_relative > 5 && frame.time_relative < 24.7` shows zero packets to any GitHub Pages address in that window. DevTools' `(disk cache)` and the silent capture agree.

### Step 5: one cache header, byte by byte

Filter `tcp.stream == 11 && http2.streamid == 1` for the document's stream, open frame 822 (the response in the [headers figure](#what-makes-a-response-cacheable-and-who-decides)), and expand `cache-control`:

[![Frame 822 with the cache-control header expanded: literal with incremental indexing, static index 24, 10 bytes](/research/browser-cache/screenshots/wireshark-first-response.png)](/research/browser-cache/screenshots/wireshark-first-response.png)

*`cache-control: max-age=600` is 26 characters of text and 10 bytes on the wire.*

HTTP/2 doesn't send header text. It uses [HPACK](https://www.rfc-editor.org/rfc/rfc7541.html), and this header costs 10 bytes:

- 1 byte points at entry 24 (`cache-control`) of a fixed table of 61 common headers,
- 1 byte gives the value's length,
- 8 bytes carry `max-age=600` in Huffman code.

"Incremental Indexing" means both ends also save the pair in a per-connection dynamic table, numbered from 62. All 24 headers of this response fit in a 396-byte HEADERS frame. Step 7 shows what that table buys.

The rest of that figure names the layers in front of GitHub: `via: 1.1 varnish` and `x-served-by` identify Fastly's edge, and `x-proxy-cache: MISS` comes from GitHub's own layer behind it.

### Step 6: the reload's conditional request

Frame 2404 is the reload's GET:

[![The reload GET with cache-control max-age=0, If-None-Match and If-Modified-Since boxed](/research/browser-cache/screenshots/wireshark-conditional-request.png)](/research/browser-cache/screenshots/wireshark-conditional-request.png)

*`cache-control: max-age=0` means "check before using." `if-none-match` and `if-modified-since` carry the validators saved from frame 822.*

### Step 7: the 304

Frame 2410 is the answer:

[![The 304 response headers: same ETag, max-age 600, Expires already passed, age 82, x-cache HIT](/research/browser-cache/screenshots/wireshark-304.png)](/research/browser-cache/screenshots/wireshark-304.png)

*No body. Same ETag, `max-age=600` again, `age: 82`, and `x-cache: HIT`.*

`age` went from 62 to 82, the same 20 seconds that separate the two responses' `date` headers (17:32:16 and 17:32:36). `x-cache-hits: 2` says Fastly answered both requests from its own copy, so GitHub's origin saw neither. Chrome merged these headers into its stored entry and gave the page a `200`.

Now expand the 304's own `cache-control`:

[![The 304's cache-control header expanded: Indexed Header Field, index 92, the byte dc in the header block, 1 byte](/research/browser-cache/screenshots/wireshark-304-hpack.png)](/research/browser-cache/screenshots/wireshark-304-hpack.png)

*The whole `cache-control: max-age=600` line is the byte `dc`.*

`dc` is a 1 bit ("indexed") followed by 92 in seven bits: entry 92, a pair the server's earlier responses on this connection had already saved. That's how 13 headers fit in 133 bytes. Two things follow for an analyst:

- Without keys, the same response is much smaller on a connection that already carried similar responses, so don't match record sizes across connections.
- With keys, Wireshark has to decode every HEADERS frame on the connection in order. If the capture lost the packet carrying one of them, the dynamic table falls out of sync, and every later header on that connection may decode wrong or not at all.

### A second site: MDN

I ran the same two-visit test on [MDN's HTTP caching guide](https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/Caching) on 2 December. Both visits made 86 requests: the first had zero disk hits, the second 78, so eight took another path. That's a **partial** page hit.

[![MDN HTTP caching guide on the first live visit](/research/browser-cache/screenshots/mdn-caching-visit1-page.png)](/research/browser-cache/screenshots/mdn-caching-visit1-page.png)

The document came with `Cache-Control: public, max-age=3600` and `Age: 3213`, the numbers from the freshness section. Chromium reported it as a disk hit on the repeat visit.

[![MDN HTTP caching guide on the second live visit](/research/browser-cache/screenshots/mdn-caching-visit2-page.png)](/research/browser-cache/screenshots/mdn-caching-visit2-page.png)

Live headers change, so these numbers describe those runs only.

## On disk: Simple Cache on Linux

After the visits I closed Chromium and opened its profile. The folder name doesn't tell you the format. Chromium's [disk-cache backend map](https://chromium.googlesource.com/chromium/src/+/main/net/disk_cache/) says:

| Backend | Current documented use |
| --- | --- |
| blockfile | Windows HTTP cache |
| Simple Cache | Android, ChromeOS, Linux, and macOS HTTP cache, also used by some features on every platform |
| memory | Incognito HTTP cache |
| SQL | experimental disk-cache implementation |

Linux uses Simple Cache: one file per entry.

[![Simple Cache directory listing with the hero.mp4 entry files and the index boxed](/research/browser-cache/screenshots/simple-cache-listing.png)](/research/browser-cache/screenshots/simple-cache-listing.png)

*Each `_0` file is one entry. The video has a second file ending in `_s`. `index` and `index-dir` are Simple Cache's index.*

The 16 hex digits in a file name are the first 8 bytes of the SHA-1 of the cache key, read as a little-endian number ([`simple_util.cc`](https://chromium.googlesource.com/chromium/src/+/main/net/disk_cache/simple/simple_util.cc)). I recomputed it for the CSS key and got `13fe0f88737c7989`, the file's name. So if you know the URL and the partition, you can find its file without a parser.

### The SimpleFileHeader

Every entry file starts with a 24-byte [`SimpleFileHeader`](https://chromium.googlesource.com/chromium/src/+/main/net/disk_cache/simple/simple_entry_format.h):

| Offset | Field | Size |
| --- | --- | --- |
| `0x00` | magic `0xfcfb6d1ba7725c30` | 8 |
| `0x08` | version (5 for `_0` files) | 4 |
| `0x0c` | key length | 4 |
| `0x10` | key hash | 4 |
| `0x14` | padding | 4 |
| `0x18` | the key, then the data | |

The key hash is the same [`PersistentHash`](https://chromium.googlesource.com/chromium/src/+/main/base/hash/hash.h) that the Windows blockfile cache uses, I recomputed it for both keys below. Here is the CSS entry:

[![xxd of the CSS Simple Cache entry with the magic, version, key length, key hash, key and gzip body boxed](/research/browser-cache/screenshots/simple-cache-css-xxd.png)](/research/browser-cache/screenshots/simple-cache-css-xxd.png)

*Key length `0x7d` (125), key hash `0xc19bcfb9`. The body begins right after the key at `0x18 + 0x7d = 0x95`, starting with the gzip magic `1f 8b 08`.*

The body is stored as it came over the wire, gzip and all. The comment in `simple_entry_format.h` gives the rest of a `_0` file's layout:

```text
SimpleFileHeader | key | stream 1 (body) | EOF | stream 0 (headers) | SHA-256 of key | EOF
```

In the CSS entry:

| Part | What's there |
| --- | --- |
| stream 1 (body) | `0x95` to `0x2365`: 8,912 gzip bytes that decompress to 46,351 bytes of CSS |
| EOF | magic `0xf4fa6f45970d41d8`, flag 1: a CRC32 is present |
| stream 0 (headers) | 6,340 bytes of serialized response info |
| SHA-256 of key | 32 bytes |
| final EOF | flags 3: CRC32 and the key's SHA-256. Chrome reads this record first, so it reaches the headers without parsing the start of the file |

I put both body hashes in the extract.

### The video: a sparse entry

The video request on the first visit was `Range: bytes=0-` and the answer was `206 Partial Content` (frames 831 and 888). Chrome stored it in two files. The `_0` file has the headers:

[![strings output of the video's _0 file showing HTTP/1.1 206 and the partitioned key](/research/browser-cache/screenshots/simple-cache-206-headers.png)](/research/browser-cache/screenshots/simple-cache-206-headers.png)

*The stored status is `206`, with `content-range: bytes 0-1161357/1161358`. The key matches the `_s` file's key.*

The `_s` file has the bytes, split into ranges. Each range starts with a 32-byte [`SimpleFileSparseRangeHeader`](https://chromium.googlesource.com/chromium/src/+/main/net/disk_cache/simple/simple_entry_format.h): magic, offset, length, CRC32, padding.

[![xxd of the sparse file with the header fields, key, range header and first video bytes in different colors](/research/browser-cache/screenshots/simple-cache-sparse-xxd.png)](/research/browser-cache/screenshots/simple-cache-sparse-xxd.png)

*The first range covers offset 0 and is `0x2aff` (11,007) bytes long. The video's own bytes start at `0xaa` with the MP4 `ftyp` box.*

The version at `0x08` is 9 here but 5 in the `_0` file. Chrome numbers the two formats separately in [`simple_backend_version.h`](https://chromium.googlesource.com/chromium/src/+/refs/tags/154.0.8037.58/net/disk_cache/simple/simple_backend_version.h): `kSimpleEntryVersionOnDisk = 5` for normal entries, `kSimpleSparseEntryVersion = 9` for sparse files. There's also no EOF record, the file just ends after the last range. Walking all the range headers gave 73 ranges totalling 1,161,358 bytes, exactly the length in `content-range`, so the whole video can be rebuilt from the chunks.

Why was this range stored? Because of the validators. GitHub sent a strong `ETag` (`"6af7bb07-11b88e"`) and a `Last-Modified`, and Chromium 154 [keeps a `206` only with strong validators](https://chromium.googlesource.com/chromium/src/+/refs/tags/154.0.8037.58/net/http/http_cache_transaction.cc#2313), because [RFC 9111](https://www.rfc-editor.org/rfc/rfc9111.html#name-combining-partial-content) only lets a cache combine ranges that share one. A range response without one isn't stored and has to be fetched again. The 2018 DFRWS [streamed-video reconstruction](https://dfrws.org/presentation/reconstructing-streamed-video-content-a-case-study-on-youtube-and-facebook-live-stream-content-in-the-chrome-web-browser-cache/) is good prior work on rebuilding video from these chunks.

## The attacker's side

The cache key and the cache headers we read above are exactly what attackers play with.

On the client side, cache probing asks whether a *known* resource is cached, through timing or another side effect, to learn where a user has been. It can't read arbitrary cached bytes. The idea goes back to Felten and Schneider's [Timing Attacks on Web Privacy](https://doi.org/10.1145/352600.352606) (ACM CCS 2000), which timed image loads, and the [XS-Leaks wiki](https://xsleaks.dev/docs/attacks/cache-probing/) explains today's probes. Partitioning was Chrome's answer: the top-frame and frame sites in our key are that defense, on disk.

The cache can also track you. A server puts a unique ID in the `ETag`, and the browser sends it back in `If-None-Match`, the same exchange as Step 6, even with cookies blocked. [Ayenson et al.](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=1898390) (2011) caught Hulu using it, next to Flash cookies, to respawn deleted cookies. With partitioning, that ID only works inside one top-level site.

Partitioning doesn't close every way to learn where you've been. Rendering side channels skip the cache and read what the browser draws, like the color of a visited link or the pixels of a cross-origin frame:

- Paul Stone's [Pixel Perfect Timing Attacks with HTML5](https://media.blackhat.com/us-13/US-13-Stone-Pixel-Perfect-Timing-Attacks-with-HTML5-WP.pdf) (Black Hat USA 2013) timed link repaints with `requestAnimationFrame` to sniff history, and timed SVG filters to read cross-origin pixels.
- [Hot Pixels](https://www.usenix.org/conference/usenixsecurity23/presentation/taneja) (USENIX Security 2023) did both through the frequency, power, and temperature of GPUs and Arm SoCs, in Chrome and Safari with their side-channel defenses on.
- [GPU.zip](https://www.hertzbleed.com/gpu.zip/) (IEEE S&P 2024) used the GPU's undocumented graphics compression to steal pixels from cross-origin iframes in Chrome, like a logged-in Wikipedia username.

Chrome 136 [partitioned `:visited` history](https://developer.chrome.com/blog/visited-links) too, so a link only shows as visited if you clicked it from the same site.

On the server side, the target is a *shared* cache like the Fastly edge in front of my site:

- Web cache poisoning gets a harmful response stored under a normal key, so every later visitor gets it. James Kettle's [Practical Web Cache Poisoning](https://portswigger.net/research/practical-web-cache-poisoning) (Black Hat USA 2018) and [Web Cache Entanglement](https://portswigger.net/research/web-cache-entanglement) (Black Hat USA 2020) are the standard reading.
- Web cache deception tricks the cache into storing a victim's private page under a URL that looks static, like `/account/profile.css`, then fetches it. Omer Gil introduced it at [Black Hat USA 2017](https://www.blackhat.com/docs/us-17/wednesday/us-17-Gil-Web-Cache-Deception-Attack.pdf), [Cached and Confused](https://arxiv.org/abs/1912.10190) (USENIX Security 2020) measured it on real sites, [HackTricks](https://hacktricks.wiki/en/pentesting-web/cache-deception/index.html) and [PortSwigger's lab](https://portswigger.net/web-security/web-cache-deception) collect the techniques.
- Cache-poisoned denial of service stores an error instead. The attacker sends a header the CDN forwards but the origin rejects, the origin answers with an error page, and the CDN serves that error to everyone until it expires. It's the [non-200 storage](#storage-is-not-limited-to-200-ok) from earlier, on a shared cache. [Your Cache Has Fallen](https://doi.org/10.1145/3319535.3354215) (ACM CCS 2019) found it in five CDNs and one proxy cache, and [cpdos.org](https://cpdos.org/) explains the three variants.
- Parser differences between the cache and the origin are the newest variant. Martin Doyhenard's [Gotta cache 'em all](https://portswigger.net/research/gotta-cache-em-all) (DEF CON 32 and Black Hat USA 2024) uses path delimiters and normalization to confuse the cache key.

For an investigator, a successful deception leaves traces in two places: the CDN logs, and possibly the victim's own HTTP cache, as a private page saved under a static-looking URL. The `x-cache`, `age`, and `vary` headers we read in Wireshark are what testers use to see whether a shared cache answered.

Other client-side stores have their own research: [service workers](https://www.ndss-symposium.org/ndss-paper/awakening-the-webs-sleeper-agents-misusing-service-workers-for-privacy-leakage/) (NDSS), [favicon caches](https://www.ndss-symposium.org/ndss-paper/tales-of-favicons-and-caches-persistent-tracking-in-modern-browsers/) (NDSS 2021), and the [WebAssembly code cache / EnumCache](https://i.blackhat.com/BH-US-24/Presentations/REVISED-US24-Bochin-Let-The-Cache-Cache-and-Wednesday.pdf) (Black Hat USA 2024).

I hope you liked this one and learned something new about what your browser keeps. Seeya 👋

## References

#### HTTP caching

- [RFC 9111: HTTP Caching](https://www.rfc-editor.org/rfc/rfc9111.html). Storage, cache keys, freshness, `Age`, and validation.
- [RFC 9110: HTTP Semantics](https://www.rfc-editor.org/rfc/rfc9110.html). Status codes, conditional requests, and ranges.
- [RFC 9113: HTTP/2](https://www.rfc-editor.org/rfc/rfc9113.html) and [RFC 7541: HPACK](https://www.rfc-editor.org/rfc/rfc7541.html). Frames and header compression.
- [RFC 5861](https://www.rfc-editor.org/rfc/rfc5861.html) and [RFC 8246](https://www.rfc-editor.org/rfc/rfc8246.html). The `stale-` directives and `immutable`.
- [Fetch standard](https://fetch.spec.whatwg.org/). Request cache modes and cache partitions.
- [MDN: HTTP caching](https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/Caching). The beginner-friendly overview.
- [web.dev: Prevent unnecessary network requests with the HTTP Cache](https://web.dev/articles/http-cache). Which headers to send and why.
- Jake Archibald, [Caching best practices & max-age gotchas](https://jakearchibald.com/2016/caching-best-practices/) (2016).
- David Gourley, Brian Totty, et al., [HTTP: The Definitive Guide](https://www.oreilly.com/library/view/http-the-definitive/1565925092/) (O'Reilly, 2002). Chapter 7 is about caching.
- Ilya Grigorik, [High Performance Browser Networking](https://www.oreilly.com/library/view/high-performance-browser/9781449344757/) (O'Reilly, 2013). TLS, HTTP/2, and how browsers load a page.

#### Chrome internals

- [Chromium HTTP cache design](https://www.chromium.org/developers/design-documents/network-stack/http-cache/). Cache transactions and their states.
- [Chromium disk cache](https://www.chromium.org/developers/design-documents/network-stack/disk-cache/) and [Very Simple Backend](https://www.chromium.org/developers/design-documents/network-stack/disk-cache/very-simple-backend/) design docs. The blockfile and Simple Cache backends.
- [`net/disk_cache`](https://chromium.googlesource.com/chromium/src/+/main/net/disk_cache/) and [`simple_entry_format.h`](https://chromium.googlesource.com/chromium/src/+/main/net/disk_cache/simple/simple_entry_format.h). The on-disk structs.
- [Gaining security and privacy by partitioning the cache](https://developer.chrome.com/blog/http-cache-partitioning) (Chrome 86).
- [Reload, reloaded](https://blog.chromium.org/2017/01/reload-reloaded-faster-and-leaner-page_26.html) (2017). Why Reload only validates the main resource.
- [No-Vary-Search support for the HTTP disk cache](https://developer.chrome.com/release-notes/141#no-vary-search_support_for_the_http_disk_cache) (Chrome 141).
- [Making :visited more private](https://developer.chrome.com/blog/visited-links) (Chrome 136).

#### Forensics and tools

- Rick Schroeder, [Is it Ever Really Gone? The Impact of Private Browsing and Anti-Forensic Tools](https://www.sans.org/white-papers/40005) (SANS, 2020). Which browsing traces survive private browsing and cleanup tools.
- [ForensicSpot: web browser forensics](https://forensicspot.com/topics/digital-forensics/web-browser-forensics-cookies-cache-history-sessions). Cookies, cache, history, and sessions.
- [Reconstructing streamed video content](https://dfrws.org/presentation/reconstructing-streamed-video-content-a-case-study-on-youtube-and-facebook-live-stream-content-in-the-chrome-web-browser-cache/) (DFRWS 2018). YouTube and Facebook Live video rebuilt from the Chrome cache.
- [Hindsight](https://github.com/RyanDFIR/hindsight). Profile-wide parser for Chromium browsers.
- [ccl_chromium_reader](https://github.com/cclgroupltd/ccl_chromium_reader). Python readers for Chromium's stores, the cache included.
- [ChromeCacheView](https://www.nirsoft.net/utils/chrome_cache_view.html). Cache viewer for Windows.
- [Wireshark: TLS decryption](https://wiki.wireshark.org/TLS) and the [display filter guide](https://www.wireshark.org/docs/wsug_html_chunked/ChapterWork.html).

#### Attacks and privacy

- Edward Felten and Michael Schneider, [Timing Attacks on Web Privacy](https://doi.org/10.1145/352600.352606) (ACM CCS 2000).
- [XS-Leaks: cache probing](https://xsleaks.dev/docs/attacks/cache-probing/).
- Ayenson et al., [Flash Cookies and Privacy II: Now with HTML5 and ETag Respawning](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=1898390) (2011).
- [Tales of Favicons and Caches: Persistent Tracking in Modern Browsers](https://www.ndss-symposium.org/ndss-paper/tales-of-favicons-and-caches-persistent-tracking-in-modern-browsers/) (NDSS 2021).
- [Awakening the Web's Sleeper Agents: Misusing Service Workers for Privacy Leakage](https://www.ndss-symposium.org/ndss-paper/awakening-the-webs-sleeper-agents-misusing-service-workers-for-privacy-leakage/) (NDSS 2021).
- Omer Gil, [Web Cache Deception Attack](https://www.blackhat.com/docs/us-17/wednesday/us-17-Gil-Web-Cache-Deception-Attack.pdf) (Black Hat USA 2017).
- James Kettle, [Practical Web Cache Poisoning](https://portswigger.net/research/practical-web-cache-poisoning) (Black Hat USA 2018) and [Web Cache Entanglement](https://portswigger.net/research/web-cache-entanglement) (Black Hat USA 2020).
- Nguyen, Lo Iacono, and Federrath, [Your Cache Has Fallen: Cache-Poisoned Denial-of-Service Attack](https://doi.org/10.1145/3319535.3354215) (ACM CCS 2019).
- Mirheidari et al., [Cached and Confused: Web Cache Deception in the Wild](https://arxiv.org/abs/1912.10190) (USENIX Security 2020).
- Martin Doyhenard, [Gotta cache 'em all](https://portswigger.net/research/gotta-cache-em-all) (Black Hat USA and DEF CON 32, 2024).
- [HackTricks: cache poisoning and deception](https://hacktricks.wiki/en/pentesting-web/cache-deception/index.html) and [PortSwigger Web Security Academy: web cache deception](https://portswigger.net/web-security/web-cache-deception).
- Paul Stone, [Pixel Perfect Timing Attacks with HTML5](https://media.blackhat.com/us-13/US-13-Stone-Pixel-Perfect-Timing-Attacks-with-HTML5-WP.pdf) (Black Hat USA 2013).
- Taneja et al., [Hot Pixels: Frequency, Power, and Temperature Attacks on GPUs and Arm SoCs](https://www.usenix.org/conference/usenixsecurity23/presentation/taneja) (USENIX Security 2023).
- Wang et al., [GPU.zip: On the Side-Channel Implications of Hardware-Based Graphical Data Compression](https://www.hertzbleed.com/gpu.zip/) (IEEE S&P 2024).
- Bochin, Yan, and Qu, [Let the Cache Cache and Let the WebAssembly Assemble: Knockin' on Chrome's Shell](https://i.blackhat.com/BH-US-24/Presentations/REVISED-US24-Bochin-Let-The-Cache-Cache-and-Wednesday.pdf) (Black Hat USA 2024).
