# Streaming trends (streamingmedia.com, November 2026) and project ideas

A scan of the streamingmedia.com home page and recent articles (week of 18 Nov 2026).
Recurring themes, with a mini-project idea for each. Idea **T1** is the one built in this folder.

## What the industry is talking about

| # | Trend | Evidence (headlines / articles) |
|---|-------|---------------------------------|
| 1 | **FAST channels at scale need automation.** Operators run hundreds of linear channels assembled from VOD libraries; scheduling, metadata tagging and ad-break detection are being automated. | Short cut *"How Automation Accelerates FAST Channel Growth"* (13 Nov 2026); blog *"The FAST Boom Is Creating a New Kind of Streaming Software Buyer"* (functional AI for metadata tagging, scheduling, ad-break detection is becoming commoditised) |
| 2 | **CTV advertising: new formats and server-guided ad insertion (SGAI).** SGAI (HLS Interstitials / DASH events) lets the server place the break and the player fetch the ads; it reached the DASH standard in 2026 and is in production at major services. | *"CTV, FAST, and ROAS in 2027"*; *"IAB Tech Lab Announces OM SDK Support for Emerging CTV Ad Formats"*; *"Server-Guided Ad Insertion (SGAI) and the Future of Streaming"*; *"What CTV growth means for adtech infrastructure"* |
| 3 | **Live latency: streaming still trails broadcast.** Especially painful for sports and betting; sub-2 s HTTP delivery has been shown but is not yet common. | Blog *"Live, But Not Quite: Why Streaming Live Events Still Trail Broadcast"*; *"When Live Sport Isn't Live"* |
| 4 | **Vertical + horizontal at the same time.** AI reframing of 16:9 sports into 9:16; platforms launch dual-format live streams. | *"Fox Sports to Deliver Vertical Coverage of FIFA World Cup with AWS Elemental Inference"*; Twitch Dual Format (June 2026); YouTube dual streaming |
| 5 | **Metadata before personalisation; agentic AI in the UX.** Better title metadata drives recommendations; AI agents change navigation. | Top story *"Fix the Catalog Before You Personalize It"* (18 Nov 2026); *"How Agentic AI Will Impact Streaming Navigation and UX Design"*; *"AI's Streaming Stack: Image Interpretation"* |
| 6 | **Cost of streaming.** Total cost of ownership and the cost of keeping archives. | *"Zero-Sum Game: Calculating and Managing Streaming TCO"*; *"The commercial cost of an invisible archive"* |

## Mini-project ideas mapped to the trends

| Id | Project | Trend | Video-engineering core | Builds on |
|----|---------|-------|------------------------|-----------|
| **T1** | **FAST channel in a box** (this folder): conform a VOD library to one profile, loop a schedule as live HLS, signal breaks with real SCTE-35, replace them per viewer (SSAI) or signal them as HLS Interstitials (SGAI), publish XMLTV, monitor the result | 1, 2 | HLS live playlists, discontinuities, SCTE-35 bit syntax, CRC, conform/segment, ad decisioning | Streaming section, mini projects 3 & 4 |
| T2 | **Latency lab**: one source, five delivery paths (HLS 6 s, HLS 2 s, LL-HLS, WebRTC, SRT→player); measure glass-to-glass with a clock overlay + OCR, plot the latency/stability trade-off | 3 | Segment duration vs latency, buffers, ABR, ARQ | Mini projects 2, 3, 9 |
| T3 | **Dual-format live**: auto-reframe a 16:9 match to 9:16 with a detector + smoothed crop path, output both as time-aligned HLS renditions; compare with centre crop | 4 | Crop/scale filters, motion smoothing, multi-rendition packaging, PTS alignment | Your sports-reframing work, FFmpeg filters |
| T4 | **Catalog enrichment**: vision-language model tags scenes, mood, genre and writes EPG descriptions for the college video archive; evaluate against human tags; semantic search | 5 | Shot detection, keyframe sampling, metadata standards (XMLTV, schema.org VideoObject) | Mini project 5, project proposal 2 |
| T5 | **"What's on?" agent**: natural-language assistant over the EPG + catalog that tunes the player (deep links into the live playlist at a PDT) | 5 | EPG, PROGRAM-DATE-TIME seeking, time-shift windows | T1 |
| T6 | **Streaming TCO calculator**: model encode, storage, packaging and CDN cost per channel-hour; compare pre-packaged vs just-in-time packaging and SSAI vs SGAI egress | 6 | Bitrate ladders, segment counts, CDN cache behaviour | Mini project 7, 11 |

Why T1 was built: it touches the two strongest themes (FAST automation and CTV
advertising/SGAI), it is a core business of media-tech companies, and every part
of it can be built and tested on a laptop with FFmpeg and a browser.

## Sources

- [streamingmedia.com home page](https://www.streamingmedia.com/) (read 20 Nov 2026)
- [The FAST Boom Is Creating a New Kind of Streaming Software Buyer](https://www.streamingmedia.com/Articles/Post/Blog/The-FAST-Boom-Is-Creating-a-New-Kind-of-Streaming-Software-Buyer-176240.aspx)
- [Server-Guided Ad Insertion (SGAI) and the Future of Streaming](https://www.streamingmedia.com/Articles/Editorial/Short-Cuts/Server-Guided-Ad-Insertion-(SGAI)-and-the-Future-of-Streaming-174416.aspx)
- [When Live Sport Isn't Live](https://www.streamingmedia.com/Articles/News/Online-Video-News/When-Live-Sport-Isnt-Live-171079.aspx)
- [Fox Sports to Deliver Vertical Coverage of FIFA World Cup with AWS Elemental Inference](https://www.streamingmedia.com/Articles/News/Online-Video-News/Fox-Sports-to-Deliver-Vertical-Coverage-of-FIFA-World-Cup-with-AWS-Elemental-Inference--173606.aspx)
- [Bitmovin: Server-Guided Ad Insertion with HLS Interstitials](https://developer.bitmovin.com/playback/docs/server-guided-ad-insertion-with-hls-interstitials) (manifest shape)
- [Twitch: Introducing Dual Format and 2K streaming](https://blog.twitch.com/en/2026/06/17/introducing-dual-format-and-2k-streaming-on-twitch/)
