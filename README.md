# YourTube

YourTube is a local Django app for organizing, searching, and watching your own YouTube video library. Each person runs a copy on their own computer. The database and media files stay local, so cloning the project does not include anyone's library.

![YourTube library in dark mode](docs/screenshots/library-dark.png)

## Technologies

- **Python 3.12+** and **Django 6.1** for the application and server-rendered pages
- **SQLite** for the local database
- **Pillow** for image processing, including profile pictures
- **Django templates, HTML, Tailwind CSS, and JavaScript** for the frontend

## Run YourTube locally

Requirements: Python 3.12 or newer. Internet access is needed for remote YouTube embeds and thumbnails.

From the repository directory:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
./bin/yourtube
```

Open <http://127.0.0.1:8081/> on the computer running YourTube. This is a private personal library with no user login or registration and listens only on the local computer. Set `YOURTUBE_PORT` to another available port when running multiple web sites, for example `YOURTUBE_PORT=8082 ./bin/yourtube`.

YourTube uses the repository's `media/` folder by default. Add video files there; an adjacent same-name image can be used as a thumbnail. To switch folders while the app is running, use the folder button beside the theme toggle. The selected folder is saved in the local database and scanned immediately. Django serves the app, static files, and video media directly. YourTube uses the browser’s native video controls.

Set `YOURTUBE_PORT` before starting the launcher to change the port Django listens on.

## Deploy on Render

The included `render.yaml` targets Render's free web service plan and allows `yourtube.amirshygun.ir`. Add that domain to the service in the Render Dashboard and point its DNS CNAME to the `onrender.com` hostname Render assigns. Render creates the HTTPS certificate after DNS verification. The deployed app builds a fresh SQLite database and scans the repository's `media/` folder. Database changes and profile uploads use temporary storage and can disappear when Render restarts, spins down, or redeploys the service. Free services also spin down after 15 minutes without traffic and can take about a minute to start again. Large local databases and media folders are not uploaded unless committed to the repository. For persistent data, use a paid service with a persistent disk. Django serves the app and library files directly.

## Sync a media library

YourTube does not download media. Put video files under `media/` or the folder set by `DATA_ROOT`; `sync_library` scans nested folders and adds files with supported video extensions. The filename becomes the video title, categories come from the `categories` list in the adjacent `.info.json` file, and a same-name image beside the video is used as its thumbnail when present. The command adds new videos and refreshes their categories when synced again.

```text
Yourtube project/
├── manage.py
├── db.sqlite3
├── .env                          # Optional DATA_ROOT override
├── media/                        # Demo videos and optional thumbnails
└── docs/                         # screenshots and account images

Media folder/
├── Category/
│   ├── Video title.mp4
│   └── Video title.jpg            # optional thumbnail
└── Another video.webm
```

The default media directory is `media/`. Use the folder button in the app to select another existing folder. Run `python manage.py sync_library` to rescan after adding files; the local launcher runs this command automatically.

![YourTube video detail page](docs/screenshots/video-detail.png)

## Local data and backups

`db.sqlite3` contains the video catalog, categories, preferences, and watch status. The media folder contains videos and optional thumbnails; it can be anywhere the computer running YourTube can read. Back up the database and selected media folder separately to preserve your library.

## Screenshots

![YourTube library in light mode](docs/screenshots/library-light.png)

## License

No license has been selected yet. Ask the project owner before redistributing this code or adding a license.

## Run with Docker

Install Docker Desktop, then run `docker compose up --build`. Open <http://localhost:8081/>. Compose uses the repository's `media/` folder by default and mounts your home folder read-only so you can choose another folder from the app; the selected path is saved in the named database volume. In Docker, choose folders under `/Users/ryan`. Set a unique `DJANGO_SECRET_KEY` before exposing the app beyond your own machine.

To run another independent instance, copy `docker-compose.example.yml` to a separate directory (or compose file), change its port and secret, and run `docker compose -p yourtube-two -f docker-compose.example.yml up --build`. Each project name gets a separate persistent data volume; use a different port for each instance.
