# Sapp0 Studio

Double-click Sapp0 on the Desktop to open the private production library. Select any of the 333 essays to read the transcript, play its verified video or listen to an available French voice. The dashboard refreshes every eight seconds. The Publishing tab links to the public listening site and exports the episode-by-account queue.

[Open the local dashboard](http://127.0.0.1:48133/) · [Public French podcast library](https://de0la0cruz.github.io/apple-feeds/sapp0/) · [Owner play card](PLAY_CARD_OWNER.md)

## Working records

| Record | Location |
|---|---|
| Owner instructions, task register, operating practice, SOP, memory, mission and linked-app decisions | [Governance](Contents/Resources/governance/) |
| Original transcripts, indexed MP4s, audio masters, credits and publication records | Contents/Resources/library/GEN_333.v1 |
| French scripts, MP3s, reference hashes and speaker receipts | Contents/Resources/podcasts/episodes |
| Production dashboard and feed receipts, account inventory and rate-limit CSV | Contents/Resources/var |
| Private event register and redacted session archive | ~/Library/Application Support/Sapp0/private |
| Reproducible blockchain runtime and source | [Runtime](Contents/Resources/runtime/README.md) |

The local app stores the private production records. The public listening site contains the two approved French editions, their episode credits and the verified original MP4s released for public download. Distribution into a service's catalog requires a separate confirmation from that service. Completed uploads and submissions are recorded separately from confirmed live links.

## Portability

The Git repository contains the app, source, operator instructions and runtime binaries. The private iCloud package carries the content alongside the app. On Windows x64, keep run.exe beside Contents and launch it with Python 3 installed. Playback and the dashboard use the bundled media. The production voice stack and login service have been tested on the Studio Mac.
