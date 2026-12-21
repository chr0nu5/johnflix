<p align="center">
  <picture>
    <source media="(max-width: 600px)" srcset="docs/showcase/lume-compact.jpg">
    <img src="docs/showcase/lume.jpg" width="100%" alt="JohnFLIX · Lume Edition — A cinema of your own.">
  </picture>
</p>

<p align="center">
  <a href="https://github.com/chr0nu5/johnflix/actions/workflows/release.yml"><img src="https://github.com/chr0nu5/johnflix/actions/workflows/release.yml/badge.svg?branch=main" alt="Web and API build status"></a>
  <a href="https://github.com/chr0nu5/johnflix/actions/workflows/tv.yml"><img src="https://github.com/chr0nu5/johnflix/actions/workflows/tv.yml/badge.svg?branch=main" alt="Apple TV, Android TV, Samsung Tizen and LG webOS build status"></a>
</p>

<p align="center">
  <a href="#docker-images"><img src="docs/showcase/docker.svg" alt="Build the Docker images"></a>
  <a href="android-tv/README.md"><img src="docs/showcase/android.svg" alt="Native Android TV app"></a>
  <a href="apple-tv/README.md"><img src="docs/showcase/tv.svg" alt="Native Apple TV app"></a>
  <a href="smart-tv/README.md"><img src="docs/showcase/smart-tv.svg" alt="Samsung Tizen and LG webOS apps"></a>
  <a href="LICENSE"><img src="docs/showcase/license.svg" alt="MIT license"></a>
</p>

<p align="center">
  <strong>JohnFLIX is a self-hosted cinema for the web, Apple TV, Android TV, Samsung Tizen and LG webOS.</strong><br>
  Find a film by a line of dialogue, pair it with a short and send both to your TV.
</p>

<p align="center">
  <a href="#try-a-screening"><strong>Demo</strong></a> ·
  <a href="#inside-lume">Tour</a> ·
  <a href="docs/handbook.md#quick-start">Setup</a> ·
  <a href="#documentation">Docs</a> ·
  <a href="CONTRIBUTING.md">Contribute</a>
</p>

[![The JohnFLIX home screen featuring Órbita, a row of film previews and shortcuts to Explore and Astra](docs/showcase/home.jpg)](docs/showcase/home.jpg)

## Try a screening

From the repository root, run this with Python 3.13, Node.js 22, npm, Make and FFmpeg with libx264 installed.

```sh
make demo PYTHON=python3.13
```

The demo installs missing dependencies and prints the path to a temporary login file. It runs on SQLite with generated media, without Docker, Redis, cloud storage or paid APIs.

1. Open [Matinê](http://127.0.0.1:5178/cinema) as `curator`. Pick a programme, swap the feature and save your ticket.
2. Search the dialogue for **chuva** to jump to a scene. Open [Studio](http://127.0.0.1:5178/studio) to edit a title.
3. Create a room for two. Sign in as `guest` in a private window and join with the code. Vote from both windows to see which films you agree on.

Press <kbd>Ctrl</kbd> + <kbd>C</kbd> to discard the temporary library and accounts. Each demo title plays the same 12-second test clip. The screenshots show the web app in Brazilian Portuguese with a fictional catalogue and the project’s own artwork.

## Inside Lume

**Matinê** plans a screening around the time you have. Set a finish time, choose a short or a pilot and leave room for the main feature. Share the recipe with another JohnFLIX server and it picks a programme from its own collection.

[![Matinê showing Depois da chuva, a two-hour programme illustrated with a train at sunset](docs/showcase/matinee.jpg)](docs/showcase/matinee.jpg)

| **Constellation** | **Astra** |
| :---: | :---: |
| [![Explore six connections around Maré Alta](docs/showcase/explore.jpg)](docs/showcase/explore.jpg) | [![Astra showing three picks that fit into 90 minutes](docs/showcase/astra.jpg)](docs/showcase/astra.jpg) |
| Follow a shared credit, genre or era. Pick a neighbour to redraw the map. | Filter by runtime and exclusions locally. Turn on remote chat if you want it. |
| **Before you press play** | **Studio** |
| [![Vertigem preview with watchlist, playlist, diary and rating controls](docs/showcase/screening.jpg)](docs/showcase/screening.jpg) | [![Studio editor with the poster and metadata for Maré Alta](docs/showcase/studio.jpg)](docs/showcase/studio.jpg) |
| Watch a preview, save a film to a playlist or leave a note in your diary. | Edit titles, restore a revision, check imports and review playback quality. |

**On Apple TV**, open your profile and choose **Receber da Matinê**. Enter the code on your web ticket using the same account, then confirm on the TV. The SwiftUI app shares progress with the web player and can start the next episode automatically. [Set up tvOS →](apple-tv/README.md)

**On Android TV and Google TV**, open **Matinê** to receive the same ticket. Use the remote to explore the catalogue, manage playlists and continue a series. The native Media3 player follows the next episode across seasons. [Build or install the APK →](android-tv/README.md)

**On Samsung Tizen and LG webOS**, navigate Lume with a remote, follow connections between titles and send a Matinê programme from the web. The LG build produces an IPK. Samsung requires a local signing profile for device installation. [Build the TV packages →](smart-tv/README.md)

All four TV platforms use [one version](apple-tv/Version.xcconfig). The [TV workflow](.github/workflows/tv.yml) runs the platform tests, checks the recorded feature review, builds an Android test APK, compiles the tvOS simulator app and verifies the LG IPK and unsigned Samsung WGT. [How we release →](docs/tv-release.md)

## Docker images

For a local stack with PostgreSQL, Redis and Celery, follow the [Docker Compose setup](docs/handbook.md#with-docker). To build the two production images yourself, run these commands from the repository root. Replace the example URL with the API origin your viewers can reach.

```sh
docker build -t johnflix-backend ./backend
docker build -f frontend/Dockerfile.prod -t johnflix-frontend \
  --build-arg VITE_API_URL=https://api.example.com ./frontend
```

| Release tag | Image contents |
| --- | --- |
| [`johnflix-backend`](backend/Dockerfile) | Python, FFmpeg and the Django API. Celery workers and the scheduler use this image too. |
| [`johnflix-frontend`](frontend/Dockerfile.prod) | Nginx serves the React app built with Node.js and the selected API origin. |

[Release builds](https://github.com/chr0nu5/johnflix/actions/workflows/release.yml) run [source, backend and web checks](.github/workflows/checks.yml) before publishing. With Docker Hub credentials configured, the [workflow](.github/workflows/release.yml) pushes the affected tags to `DOCKER_IMAGE_REPOSITORY`, which defaults to `<owner>/base`. A manual run with publishing enabled builds both. Keep credentials on the server or in Actions secrets. Values prefixed with `VITE_` are public.

## Documentation

| I want to… | Read |
| --- | --- |
| Run my own server | [Installation](docs/handbook.md#quick-start) · [Configuration](docs/handbook.md#configuration) · [Branding](docs/handbook.md#white-labelling) |
| Import a library | [Source resolution, duplicates and cleanup](docs/handbook.md#the-media-pipeline) · [Hidden mode](docs/handbook.md#hidden-mode) · [Existing HLS libraries](docs/handbook.md#hls-transcoding) |
| Configure Astra | [Local commands and remote chat](docs/handbook.md#the-ai-agent) · [Cost controls](docs/operations.md#limites-e-custos) |
| Build a client | [Architecture](docs/handbook.md#architecture) · [API overview](docs/handbook.md#api-overview) · [Lume](docs/api-lume.md) · [Cinema and Studio](docs/cinema-api.md) |
| Upgrade or release | [Operations and migration](docs/operations.md) · [Acceptance checklist](docs/validation.md) · [Security](SECURITY.md) |
| Work on JohnFLIX | [Developer handbook](docs/handbook.md) · [Tests](docs/handbook.md#testing) · [Contributing](CONTRIBUTING.md) |

Before publishing a fork, rotate any credentials previously shared or committed. Review the history, screenshots and asset rights. Run `python3.13 scripts/release.py` with Docker available to build and scan a source archive. Keep private media and database dumps out of the repository.

---

[MIT license](LICENSE) · Bring your own media. This product uses the [TMDB API](https://www.themoviedb.org/) but is not endorsed or certified by TMDB.
