# WebKitGTK diagnostics for Lutris issue #7068

The Minigalaxy maintainer reported a similar Cloudflare challenge problem and suggested its public diagnostics page. This standalone tool checks WebKitGTK separately from GOG login. It uses an ephemeral context, default browser settings, and does not import Lutris, access its credentials or modify authentication. It is not a workaround for the challenge and is not an exact reproduction of the login dialog's settings.

On Linux with Python 3, PyGObject, GTK 3 and WebKit2GTK 4.1 (or 4.0), run from this checkout:

```sh
python3 utils/webkit-diagnostics.py --self-test
python3 utils/webkit-diagnostics.py --live
```

The self-test loads only local HTML. The live mode explicitly opens Cloudflare's public diagnostic page, which can see your network address like other websites. Do not enter account information. Review the displayed results and redact IP addresses, identifiers and any sensitive information before voluntarily sharing selected diagnostics on issue #7068. No automatic report upload or account login is implemented.

Report distribution, package/runtime version (native, Flatpak, or AppImage), WebKitGTK version printed by the tool, whether the page loads and any relevant non-sensitive diagnostic result. Native tests do not characterize the bundled AppImage or Flatpak runtime. A successful offline test only verifies rendering and signal handling; it does not prove that the GOG challenge works.
