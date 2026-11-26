# KlipperCam

A password-protected camera viewer for a Raspberry Pi Zero 2 W and CSI ribbon camera. It runs as a native systemd service (no Docker), streams MJPEG, and stores snapshots locally for viewing and download.

## Pi setup

Check the OS and camera tools over SSH:

```sh
cat /etc/os-release
getconf LONG_BIT
command -v rpicam-vid || command -v libcamera-vid
```

Your Pi is running 32-bit Raspberry Pi OS Bookworm, and `rpicam-vid` is already installed. Install Node.js/npm to build the Vite front end:

```sh
sudo apt update
sudo apt install -y nodejs npm
```

Build the front end on the Pi (or build it elsewhere and copy `frontend/dist`):

```sh
cd frontend
npm install
npm run build
cd ..
```

Install the project and service (the service is configured to run as `r1f2l`):

```sh
sudo mkdir -p /opt/klippercam
sudo mkdir -p /opt/klippercam/frontend
sudo cp -r backend /opt/klippercam/
sudo cp -r frontend/dist /opt/klippercam/frontend/
sudo cp deploy/klippercam.service /etc/systemd/system/
sudo install -m 600 /dev/null /etc/klippercam.env
sudo nano /etc/klippercam.env
```

Put `KLIPPERCAM_PASSWORD=` followed by a strong, private password in the environment file, then start:

```sh
sudo systemctl daemon-reload
sudo systemctl enable --now klippercam
sudo systemctl status klippercam
```

Open `http://<pi-ip-address>:8080` from a device on your network. To find the Pi's address, run `hostname -I`. Do not expose this plain-HTTP service directly to the public internet; use a VPN for remote access.

## Development

Run the API from the project root (camera tools and a password are required):

```sh
KLIPPERCAM_PASSWORD=local-test python3 backend/cam_server.py
```

In another terminal:

```sh
cd frontend
npm install
npm run dev
```

Open the Vite URL it prints. The default stream is 640×480 at 10 fps; optionally set `KLIPPERCAM_WIDTH`, `KLIPPERCAM_HEIGHT`, `KLIPPERCAM_FPS`, or `KLIPPERCAM_PORT`. Photos are saved in `/var/lib/klippercam/photos` on the Pi.
