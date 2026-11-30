# Petey's Mayhem Studio: YouTube upload script

`youtube_door.py` is the complete, working script the app uses to talk to YouTube (Python standard library only).

- `login()`: OAuth 2.0 installed-app flow for the channel owner (scopes `youtube.upload`, `youtube.force-ssl`).
- `upload()`: resumable upload with `videos.insert`, private by default, marked as synthetic (AI-made) media.
- `comments()`: reads top-level comments on the channel's own videos with `commentThreads.list`.
- `reply()`: posts a reply with `comments.insert`, called only after the channel owner approves it.

Run `python youtube_door.py login` once to connect, then the studio calls `upload()` after its safety check.
The client secret and token stay in local files on the owner's laptop and are never part of this repository.
