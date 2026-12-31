# GAZE for Home Assistant

Brings the cameras of a [GAZE](https://github.com/impulsenz/Gaze) recorder into Home Assistant:

* **Live video** of every camera, at its full frame rate and with sound. Each camera has an entity in full quality, and one in low resolution if the camera has a second stream (better for dashboards with many cameras).
* **Alerts** in the media browser: by camera and day, with their picture and video.

Cameras you add in GAZE appear by themselves. A camera that is off, or private, in GAZE is *unavailable* here.

Motion, people (also who they are), vehicles, parcels, sounds, the siren, making a camera private, speaking through a camera, pan and tilt, Home / Away and the computer's readings are not part of this integration. GAZE sends those to Home Assistant over MQTT (in GAZE: Settings → Smart home), and both work side by side.

## What you need

* GAZE 1.0.73 or newer. With an older one you get still pictures instead of live video.
* Home Assistant 2025.6 or newer.
* Home Assistant must be able to reach the computer GAZE runs on (ports 8443 and 8554).

## Install

With [HACS](https://hacs.xyz):

1. Open HACS, then ⋮ (top right) → **Custom repositories**.
2. Paste `https://github.com/impulsenz/gaze-home-assistant`, choose the type **Integration**, and press **Add**.
3. Find **GAZE** in the list, press **Download**, then restart Home Assistant.

Without HACS: copy the folder `custom_components/gaze` into the folder `custom_components` of your Home Assistant configuration, then restart it.

## Set up

In GAZE:

1. Settings → Smart home → **Live video streams**: tick *Offer live video streams*, and save.
2. 👤 menu (top right) → **API tokens**: make one with an administrator account, and copy it.

In Home Assistant:

1. Settings → Devices & services → **Add integration** → **GAZE**.
2. Enter the address of the computer GAZE runs on, and the token. The port is normally 8443. Leave *Check the certificate* off, unless you gave GAZE a certificate of your own.

## Good to know

* The token gives access to GAZE as an administrator. It stays in Home Assistant: the browser and the app never get it. Remove it in GAZE to cut the connection.
* Live video crosses your network unencrypted, as with nearly every camera. Don't open port 8554 to the internet: from outside, use Home Assistant's own remote access.
* H.265 video: whether live video in H.265 plays depends on the browser or phone. The low resolution entity is usually H.264. Alerts are converted by GAZE where needed.

## If something doesn't work

Home Assistant's Settings → System → **Repairs** says when live video is switched off in GAZE, when the token isn't an administrator's, and when GAZE is too old.

Otherwise [open an issue](https://github.com/impulsenz/gaze-home-assistant/issues) with the log: on the integration's page, ⋮ → *Enable debug logging*, try again, then disable it, and the log downloads. Look through it for anything private before you post it.

## Development

```bash
pip install -r requirements_test.txt ruff
pytest
ruff check . && ruff format --check .
```
