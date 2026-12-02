# Fieldnotes screenshot guide

Use the fictional **Reliable software** collection to tell one research story. Start with a source about retrying work, find the evidence again, and show how that evidence becomes a note with your own reasoning.

Open [the local app](http://localhost:5183/library) and sign in. The showcase is already loaded on this Mac. For another checkout, follow the [showcase setup](README.md) to load the same data.

## Capture these first

| Order | Screen and exact setup | What it shows | Suggested filename |
| --- | --- | --- | --- |
| 1 | **Library** → choose **Reliable software** and frame the collection filter and its notes. | A private research workspace with authored notes, collections, and tags. | `01-library.png` |
| 2 | **Search** → choose **Words & phrases**, filter to **Reliable software**, and search for `lease`. Frame a result with its excerpt and **Open exact passage** link. | Finding evidence across notes and imported sources without an AI model. | `02-search.png` |
| 3 | **Sources** → open **An old quotation should stay old**. Expand **Published reader history** and capture the available versions and original download controls. Use a second crop of the reader only if the text and history cannot fit together. | Source versions and original files remain inspectable. | `03-source-history.png` |
| 4 | **Library** → open **Idempotency identifies the action; a lease identifies who may finish it now**. Frame **Source evidence** and its exact quotation alongside the separate commentary. | A reader can tell the source’s words from the author’s interpretation. | `04-note-evidence.png` |
| 5 | In the same note, show **Connections** or **Source connections** with a named relation and its explanation. | Research links carry an authored reason and can be followed to related material. | `05-connections.png` |
| 6 | **Answers** → open a completed fictional showcase run and frame a generated claim, its citation, and the pinned evidence. Look for “What protects publication when a worker lease expires?” | Optional AI drafts can be inspected against the selected evidence. | `06-answer-citations.png` |

For a compact README, use the Library as the lead image and include Search, Source History, Note Evidence, and Answers in the walkthrough. Add Connections if you want to emphasize how the workspace supports reasoning across sources.

## Optional supporting shots

- **Sources** filtered to **Cooler streets** → show the upload form and a ready source. Use `07-import.png`. This answers what a new user can bring into Fieldnotes.
- **Settings & privacy** → show storage and export controls. Use `08-settings.png`. The export controls alone are enough for this shot.
- **Signed-out home** → show sign-in and **Try a private preview**. Use `09-sign-in.png`. Use the preview to demonstrate the limited visitor experience.
- **Answers** → show a saved **Insufficient evidence** result if you want one example of how Fieldnotes handles a question it cannot support.

## Before committing images

Use a consistent browser width, around 1440 px. Crop long pages to the section that proves the feature so labels stay legible on GitHub. Restrict library, search, and source views to the showcase collections. Check each image for private notes, account details, API keys, invitation links, and browser tabs. Commit the selected PNGs under `docs/images/` and keep downloaded archives and the local `.data` directory out of the commit.
