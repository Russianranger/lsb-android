# LSB Android 0.9.1 on the Thor

Version 0.9.1, Android version code 94. Install it over 0.9.0. The server, the client and all saves stay as they are. Use only an APK signed with the original certificate (SHA-256 `f1e6b27114c823eaf938d0b43316572303ae9e88743776112a705356c46a035e`). An APK taken straight from GitHub Actions has a throwaway signature, and Android refuses it over your app. Never uninstall, because that deletes the app's data.

About ten minutes.

| # | Do this | Expect |
|---|---|---|
| 1 | **Settings → Diagnostics & capture → Find frame stalls**: on. Leave the other two switches off. | The switch stays on until a session has been recorded. |
| 2 | Start the server, wait for Ready, and play as usual. | The picture fills the whole height. No empty strip at the bottom. |
| 3 | Stand in a town for two minutes. Then walk around there for two more. | The game may feel exactly as before. The profile only measures. |
| 4 | Close the game and wait until the launcher says that the session is completed or stopped. | **Find frame stalls** is off again. |
| 5 | **Export support ZIP**, before starting the game again. | The ZIP holds `runtime/frame-profile.json`. |
| 6 | Play ten minutes without the profile and export a second support ZIP. | The effect of the server's lower priority, without the profile's own cost. |

**Please send back both ZIPs.** The first one names the step to fix. The second one shows whether the long frames became shorter.

If the game does not start with the profile on, export a support ZIP and switch it off. Nothing else needs to be undone. If the server feels slower than before, switch off **Settings → Server → Give the game priority** and start the server again.
