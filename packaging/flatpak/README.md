# Etikettor as a Flatpak

> **Not on Flathub.** Flathub's [Generative AI policy](https://docs.flathub.org/docs/for-app-authors/requirements#generative-ai-policy)
> (checked 2026-12-19) does not allow AI-generated or AI-assisted manifests and does not allow AI tools to open or
> automate submission pull requests; AI-generated application code must be disclosed and is up to the reviewers.
> This manifest and much of Etikettor were written with AI assistance, so Etikettor is **not** submitted to Flathub.
> Instead every GitHub release carries a single-file bundle, built from this manifest:
> `flatpak build-bundle --runtime-repo=https://dl.flathub.org/repo/flathub.flatpakrepo repo etikettor-<version>.flatpak io.github.dajuly20.Etikettor`.
> The sections on Flathub submission below are kept for reference only.

Files in this folder:

| File | Purpose |
| --- | --- |
| `io.github.dajuly20.Etikettor.yml` | Flatpak manifest (the file that goes to the Flathub repository) |
| `io.github.dajuly20.Etikettor.metainfo.xml` | AppStream metadata (description, screenshots, releases); also usable by other packages |
| `io.github.dajuly20.Etikettor.desktop` | Menu entry for the Flatpak (`Exec=etikettor %f`, icon = app ID) |
| `io.github.dajuly20.Etikettor.mime.xml` | `.lbx` file type (`application/x-ptouch-lbx`), icon named after the app ID |
| `local-build.sh` | Test build from the working tree instead of the release tag |

App ID: `io.github.dajuly20.Etikettor` (GitHub user `dajuly20`, repository `etikettor`; Flathub verifies
`io.github.*` IDs through the GitHub account).

## Runtime choice

- **`org.kde.Platform` / `org.kde.Sdk` 5.15-25.08**: the newest KDE runtime branch that still contains Qt 5
  (Qt 5.15 with the KDE patch collection, based on freedesktop-sdk 25.08, Python 3.13). 5.15-24.08 is announced
  as end of life; the Qt 6 branches (6.x) have no Qt 5.
- **Base app `com.riverbankcomputing.PyQt.BaseApp` 5.15-25.08**: Flathub's shared build of PyQt5 + sip for this
  runtime. This is the recommended way for PyQt apps on Flathub (no own PyQt5/sip build, which takes long and is
  hard to review). `BASEAPP_REMOVE_WEBENGINE=1` and `/app/cleanup-BaseApp.sh` drop the parts Etikettor does not use
  (QtWebEngine, build tools).
- Long term: once Etikettor moves to PyQt6, switch to `org.kde.Platform` 6.x and the PyQt BaseApp 6.x branch.
  Flathub will mark 5.15-25.08 end of life together with freedesktop-sdk 25.08 (about two years after 08/2025).

## Permissions (finish-args)

| Permission | Why |
| --- | --- |
| `--share=ipc`, `--socket=wayland`, `--socket=fallback-x11`, `--device=dri` | Standard set for a Qt GUI: Wayland, X11 only as fallback, GPU access |
| `--socket=cups` | Printing. Etikettor sends a PDF with options of the free `printer-driver-ptouch` (`PageSize=Custom.…`, `AutoCut`, `AutoEject`, `MirrorPrint`, `RequireMatchingLabelSize`) to a CUPS queue via `lp`, and lists queues / checks for running jobs via `lpstat`. The bundled CUPS client talks to the host's cupsd through this socket. |
| *(none)* filesystem | Open/save `.lbx`, insert image, choose CSV all use the file chooser portal. Qt 5.15 in the KDE runtime loads the `xdgdesktopportal` platform theme automatically inside Flatpak, so `QFileDialog.getOpenFileName`/`getSaveFileName` show the portal dialog; no `QT_QPA_PLATFORMTHEME` setting and no code change needed. Settings land in `~/.var/app/io.github.dajuly20.Etikettor/config`, own templates in `…/data/etikettor/templates`. |
| *(not included)* `--device=all` | See below. |

**Why not the XDG print portal:** the portal (`org.freedesktop.portal.Print`, what `QPrintDialog` uses in Flatpak)
prints through the desktop's generic print dialog; it does not pass arbitrary PPD options to a specific queue and
rescales the page. Etikettor needs exact tape width/length (180 dpi raster) and the cut/chain options of the ptouch
driver. Trade-off: `--socket=cups` gives the app access to the CUPS scheduler (it can see queues and submit jobs to
any of them), which is what Flathub accepts for applications that print through CUPS directly.

**Bundled CUPS client:** the freedesktop runtime only ships `libcups` and `lpr`, not `lp`/`lpstat` (checked in
freedesktop-sdk 25.08). The manifest builds `lp` and `lpstat` from CUPS 2.4.12 (same version as the runtime's
libcups, static libcups, no scheduler/filters/backends).

**Not available in the Flatpak:** the *dry run* in the print dialog runs the host's ptouch driver
(`/usr/lib/cups/driver/ptouch`, `foomatic-rip`) offline; those programs are not in the sandbox, so the dry run shows
a readable error there (`etikettor/sandbox.py`). Real printing is unaffected (the driver runs inside the host's cupsd).

### USB printer status (`--device=all`)

*Check tape* / *Ask printer* reads the loaded tape from `/dev/usb/lp*` (USB printer class device of the `usblp`
kernel driver). `--device=usb` only exposes `/dev/bus/usb` (libusb) and does not cover `/dev/usb/lp*`, so this
feature needs `--device=all`.

**Recommendation: leave it out of the Flathub manifest.** The feature is optional; without it Etikettor shows
"In the Flatpak version, asking the printer needs access to USB devices: flatpak override --user --device=all
io.github.dajuly20.Etikettor" and the print dialog still requires the manual tape confirmation. Users who want the
query enable it once with:

```bash
flatpak override --user --device=all io.github.dajuly20.Etikettor
# undo: flatpak override --user --reset io.github.dajuly20.Etikettor
```

The user must also be in group `lp` on the host (the sandbox keeps the host's group membership for device access).

If the maintainer prefers to include it, add `- --device=all` to `finish-args` and use this justification in the
Flathub PR:

> `--device=all` is needed for one optional feature: reading the loaded tape width from a USB P-touch printer via
> the kernel's usblp device `/dev/usb/lp*` (a 32-byte status request, never sends print data; refused while CUPS
> has a job on the queue). `--device=usb` only exposes `/dev/bus/usb` and does not include usblp character devices.
> Without the permission the app works and shows a hint instead.

## Local build (maintainer, once the tooling is installed)

Nothing of this is installed on the development machine yet; downloading the builder and SDKs (~2–3 GB) needs the
maintainer's go-ahead.

```bash
flatpak remote-add --user --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo
flatpak install --user flathub org.flatpak.Builder \
    org.kde.Platform//5.15-25.08 org.kde.Sdk//5.15-25.08 com.riverbankcomputing.PyQt.BaseApp//5.15-25.08

cd packaging/flatpak
# Build exactly what Flathub would build (from the git tag in the manifest):
flatpak run org.flatpak.Builder --user --install --force-clean build io.github.dajuly20.Etikettor.yml
# Or build the current working tree (writes io.github.dajuly20.Etikettor.local.yml, git-ignored):
bash local-build.sh

flatpak run io.github.dajuly20.Etikettor
flatpak run io.github.dajuly20.Etikettor samples/qr-example-24mm.lbx   # with a host path: see "CLI" below
```

Lint like Flathub's CI does:

```bash
flatpak run --command=flatpak-builder-lint org.flatpak.Builder manifest io.github.dajuly20.Etikettor.yml
flatpak run org.flatpak.Builder --user --force-clean --repo=repo build io.github.dajuly20.Etikettor.yml
flatpak run --command=flatpak-builder-lint org.flatpak.Builder repo repo
```

Offline checks that work without the builder (already passing):

```bash
appstreamcli validate --pedantic --no-net io.github.dajuly20.Etikettor.metainfo.xml
desktop-file-validate io.github.dajuly20.Etikettor.desktop
```

### Test checklist inside the sandbox

1. **Start / fonts:** open `samples/qr-example-24mm.lbx` via *File → Open* (portal dialog). The preview must look
   like the non-Flatpak version (Liberation Sans from the runtime: `/usr/share/fonts/liberation-fonts/`).
2. **Queues:** the print dialog lists the host's CUPS queues (`flatpak run --command=lpstat io.github.dajuly20.Etikettor -e`).
3. **Printing:** load the tape, confirm the width, print one short label. Check on the host: `lpstat -W completed -o`.
   (`printer-driver-ptouch` must be installed on the host, the queue set up there.)
4. **Dry run:** must show the "not available in the Flatpak version" message, not a traceback.
5. **USB status without permission:** *Check tape* shows the `flatpak override` hint.
6. **USB status with permission:** `flatpak override --user --device=all io.github.dajuly20.Etikettor`, restart,
   *Check tape* shows the tape width (user in group `lp`); afterwards `flatpak override --user --reset …`.
7. **File association:** double-click a `.lbx` file in the file manager, it opens in the Flatpak.
8. **Save / templates / CSV:** save as `.lbx`, *Save as template*, *Batch print from CSV* (choose
   `samples/batch-qr-links.csv` through the portal).

### CLI (batch mode) in the sandbox

`flatpak run io.github.dajuly20.Etikettor --batch TEMPLATE.lbx DATA.csv --preview OUTDIR` needs access to those
paths; without filesystem permissions pass them explicitly, e.g.
`flatpak run --filesystem="$PWD" io.github.dajuly20.Etikettor --batch …`.

### Updating the Python dependencies

Pillow (sdist, built against the SDK's libjpeg/zlib/freetype) and qrcode (pure-Python wheel) are pinned with
PyPI's sha256 values. To refresh them:

```bash
git clone https://github.com/flatpak/flatpak-builder-tools
python3 flatpak-builder-tools/pip/flatpak-pip-generator --runtime=org.kde.Sdk//5.15-25.08 \
    --yaml --output python3-deps pillow qrcode
```

and replace the two `python3-*` modules with the generated `python3-deps.yaml` (or include it as a file). The
`x-checker-data` entries let Flathub's external data checker open update PRs automatically.

## Before the first Flathub submission (to do)

- [ ] Merge this branch and tag a release (e.g. `v0.5.1`) that contains `packaging/flatpak/` and
      `etikettor/sandbox.py`. Then set `tag:` and `commit:` of the `etikettor` module in the manifest to that release
      (`git rev-list -n1 v0.5.1`). **The manifest currently points to v0.5.0, which does not contain these files
      and does not build** — that is the only placeholder.
- [ ] Add a `<release>` entry for that version to the metainfo (date = tag date).
- [ ] Build and test locally (checklists above), run both linters without errors.
- [ ] The screenshot URLs point to `main`; check they load after the merge
      (`docs/screenshot.png`, `docs/screenshots-app/*.png`; regenerate with `tools/make_screenshot.py` and
      `tools/make_app_screenshots.py`).
- [ ] Optional: verify the `cups-client` module's configure flags in the first build (only `lp` and `lpstat` must
      end up in `/app/bin`).

## Flathub submission (maintainer only — this publishes in his name)

Submitting creates a public app listing under the maintainer's GitHub account and makes him the responsible
maintainer on Flathub. These steps must be done by Julian himself, not by an agent.

1. Read the requirements: <https://docs.flathub.org/docs/for-app-authors/requirements> and the submission guide
   <https://docs.flathub.org/docs/for-app-authors/submission>.
2. Fork <https://github.com/flathub/flathub> **with all branches** (uncheck "Copy the master branch only").
3. Clone the fork, branch off `new-pr`:
   `git clone --branch=new-pr git@github.com:<you>/flathub.git && cd flathub && git checkout -b etikettor`
4. Copy only `io.github.dajuly20.Etikettor.yml` into the repository root (plus a generated python deps file if used).
   Desktop file, metainfo, mime XML and icons come from the Etikettor source tag.
5. Commit, push, open a pull request **against the `new-pr` branch** (not `master`), title
   "Add io.github.dajuly20.Etikettor".
6. Comment `bot, build` in the PR to start a test build; fix what the build or linter reports.
7. What reviewers check: app ID matches the GitHub account (`io.github.dajuly20`), the maintainer is the upstream
   developer, license and `project_license` are correct, metainfo passes the linter (screenshots, release notes,
   `developer` tag, OARS rating, `launchable`), icon ≥ 256 px or SVG, permissions are minimal and justified
   (`--socket=cups` explanation from this README), no `--filesystem=home/host` without reason, no network access
   during the build, sources pinned by tag + commit or sha256, no trademark misuse (name and icon must not suggest an
   official Brother product — Etikettor only names P-touch descriptively and says it is not affiliated).
8. After merge, Flathub creates `github.com/flathub/io.github.dajuly20.Etikettor`; the maintainer gets write access,
   future updates are PRs there. Verify the app on flathub.org (developer verification via GitHub login) so the
   "verified" badge appears.
