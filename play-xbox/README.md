# Better xCloud — desktop port for `play.xbox.com`

This is an experimental, separate userscript for the new Xbox Cloud Gaming website at `https://play.xbox.com`. The original userscript and its TypeScript source on the `typescript` branch are left unchanged.

## Install

1. Use a desktop browser with Tampermonkey or Violentmonkey.
2. Install [Better xCloud — play.xbox.com](https://raw.githubusercontent.com/Wblie13/better-xcloud/play-xbox-desktop-port/dist/better-xcloud-play.user.js).
3. Open or reload [play.xbox.com](https://play.xbox.com).

This build only matches `play.xbox.com`; it does not replace the existing userscript for `xbox.com/play`. Avoid installing duplicate copies of the play.xbox.com port.

## Version and compatibility

- Port baseline: Better xCloud 6.7.13.
- Target: desktop browsers.
- The new site is a different web application and has a stricter Content Security Policy. Features that depend on rewriting the old site's bundled application are marked unavailable rather than being silently enabled.
- Settings are stored under the new site's origin and do not automatically migrate from `xbox.com`.
- The main `typescript` branch remains the existing 6.7.14-beta source/build and is not overwritten by this port.

This is an independent, experimental integration. It is not an official Microsoft/Xbox build or an official release from the original Better xCloud maintainer. Test with default settings first and report issues in this fork.

## Build

The port is generated from the pinned upstream 6.7.13 userscript in `dist/better-xcloud-6.7.13-base.user.js`:

```sh
python3 play-xbox/build_fork.py
```

The script writes `dist/better-xcloud-play.user.js` and its metadata file. The original `dist/better-xcloud.user.js` is deliberately not used or overwritten.

## Tests

A Playwright test harness and a local mock of the new site's relevant browser behaviours are included in `play-xbox/test`. The harness is based on the community port's tests. It is a simulated environment, not a guarantee that every feature works in every live Xbox session.
