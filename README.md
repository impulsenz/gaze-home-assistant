# GAZE for Home Assistant

Brings the cameras of a [GAZE](https://github.com/impulsenz/Gaze) recorder into Home Assistant:

* **A GAZE page in the sidebar**, made for you: the cameras live and laid out as on GAZE's own Live page, what is going on at each of them, alerts with their videos, statistics, and the computer GAZE runs on. You can change it like any dashboard.
* **Live video** of every camera, at its full frame rate and with sound. Each camera has an entity in full quality (HD), and one in standard quality if the camera has a second stream.
* **Your camera groups** from GAZE, each as one feed. Click a camera in it, and its own page opens: the picture as large as it goes, its newest alerts below, and moving it, its controls and states beside it.
* **Alerts on your phone**, through the Home Assistant app: with a picture, the alert's video a little later, and that camera live when you tap it.
* **States for your automations**: motion, people (also who they are), vehicles, parcels, sounds, learned states, number plates, counts and statistics, and how busy GAZE's computer is.
* **AI boxes** on live video: a box around each person, vehicle or animal the AI sees. The *AI boxes* button above the pictures turns them on and off, remembered on each device. Needs GAZE 1.0.77.
* **Controls**, by one click: Home / Away / Night, making a camera private, its siren, speaking through it, and turning, zooming and its presets.
* **Alerts in the media browser**: by camera and day.

What you add in GAZE appears by itself, and what you remove goes. A camera that is off, or private, in GAZE is *unavailable* here.

## What you need

* GAZE 1.0.74 or newer; 1.0.76 for videos in notifications, and for cameras shown turned and with their privacy areas as in GAZE. With an older one you get the cameras and their alerts, and a note under Settings → System → Repairs that says so.
* Home Assistant 2025.6 or newer.
* Home Assistant must be able to reach the computer GAZE runs on (ports 8443 and 8554).

## Install

With [HACS](https://hacs.xyz):

1. Open HACS, then ⋮ (top right) → **Custom repositories**.
2. Paste `https://github.com/impulsenz/gaze-home-assistant`, choose the type **Integration**, and press **Add**.
3. Find **GAZE** in the list, press **Download**, then restart Home Assistant.

Without HACS: copy the folder `custom_components/gaze` into the folder `custom_components` of your Home Assistant configuration, then restart it.

## Set up

In GAZE, signed in as an administrator: 👤 menu (top right) → **API tokens** → make one **For Home Assistant**, and copy it.

In Home Assistant:

1. Settings → Devices & services → **Add integration** → **GAZE**.
2. Enter the address of the computer GAZE runs on, and the token. The port is normally 8443. Leave *Check the certificate* off, unless you gave GAZE a certificate of your own.
3. Tick the phones that are to get GAZE's alerts. (Only phones with the Home Assistant app are listed.)

**GAZE** is now in the sidebar.

## Choose what you like

Settings → Devices & services → GAZE → **Configure** (⚙):

* **Phones** that get the alerts. *Which* alerts, for which camera and in which mode, is chosen in GAZE: Settings → Notifications, the *Phone* columns.
* The **page in the sidebar**, and what is on it.
* **Standard or HD** video: for several cameras at once, and for one that is opened.

### Change the page

On the GAZE page: ✏️ (top right) → ⋮ → **Take control**. From then on it is yours: move, add and remove whatever you like. It then no longer changes by itself when you add a camera in GAZE. To go back to the page that fills itself: ✏️ → ⋮ → *Raw configuration editor*, replace all of it by

```yaml
strategy:
  type: custom:gaze
```

### Cards for your own dashboards

Under *Add card*:

* **GAZE group**: a group of cameras live. A click opens the page of that camera (without the page in the sidebar: that camera in the card, and another click goes back). You choose the group, standard or HD, and how many cameras are side by side.
* **GAZE alerts**: the newest alerts, of one camera or all. A click plays the video.
* **GAZE table**: every camera's states or statistics, a line each.

## If you used MQTT before

Everything GAZE sends over MQTT is now here too, without MQTT. Once the integration works, switch MQTT off in GAZE (Settings → Smart home → *MQTT*), or everything is in Home Assistant twice. The names of the entities can differ from the ones MQTT made, so look over your automations.

## Security

* **The token** made *For Home Assistant* opens only what this integration needs: what you see here, and the controls above. It can't read or change GAZE's settings or accounts, or delete anything. It stays in Home Assistant: browsers and phones never get it. Remove it in GAZE to cut the connection.
* **GAZE's certificate is remembered** when you connect. If something else ever answers at that address, it doesn't get the token, and Home Assistant asks you.
* **Everyone who can sign in to your Home Assistant** can see the cameras in it, as with any camera there. Give accounts only to people who may.
* **Pictures and videos in notifications** are fetched from your own Home Assistant, by an address that can't be guessed and works for a day. The text of a notification travels through Apple's or Google's service, as with every app.
* **Only Home Assistant can open GAZE's live video** (from GAZE 1.0.75 on): GAZE lets in only the computer where Home Assistant is signed in to it with its token. **Live video crosses your network unencrypted** between GAZE and Home Assistant, as with nearly every camera. Each address has a key of its own. Don't open port 8554 or 8443 to the internet: from outside, use Home Assistant's own remote access.

## Good to know

* **The video in a notification** comes once the alert is over and recorded, without a sound, in place of the picture. On an iPhone, hold the notification down to play it. Android shows it as moving pictures when you pull the notification open; **Play video** under it plays it properly. A notification you wiped away stays away.
* **The pictures are laid out** as the account whose token you use has them on GAZE's Live page, on a computer. They fill their places, as in GAZE. On a phone they are one below the other.
* **Away from home**, notifications and live video work if Home Assistant itself can be reached (Home Assistant Cloud, or your own remote access).
* **H.265**: whether live video in H.265 plays depends on the browser or phone. If a camera stays black, choose *Standard*, which is usually H.264. An alert's video plays as the camera sent it where the browser can; elsewhere GAZE converts it first, which takes a moment on a slower computer.
* A group's camera entity is one picture that changes a few times a second. On the GAZE page and in the *GAZE group* card each camera is real live video.

## If something doesn't work

Home Assistant's Settings → System → **Repairs** says when something is wrong: live video is switched off, the token doesn't allow it, GAZE is too old, a camera is disabled in Home Assistant (that one it can put right for you), or the token was made with an account that doesn't see every camera.

No **GAZE** in the sidebar, or an old page after an update: load the page again (Ctrl + F5), or close the app and open it again.

Otherwise [open an issue](https://github.com/impulsenz/gaze-home-assistant/issues) with the log and the diagnostics (⋮ → *Download diagnostics*; there is nothing private in those). For the log: on the integration's page, ⋮ → *Enable debug logging*, try again, then disable it, and the log downloads. Look through the log for anything private before you post it.

## Development

```bash
pip install -r requirements_test.txt ruff
pytest
ruff check . && ruff format --check .
```
