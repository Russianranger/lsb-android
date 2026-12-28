# LSB Android 0.11.0 on the Thor

Version 0.11.0, Android version code 97. Install it over 0.10.1. The server, the client, all settings and all saves stay as they are. Use only an APK signed with the original certificate (SHA-256 `f1e6b27114c823eaf938d0b43316572303ae9e88743776112a705356c46a035e`). Never uninstall, because that deletes the app's data.

| # | Do this | Expect |
|---|---|---|
| 1 | Start the game with your settings and **60 FPS**. Go to the busy place where it stayed below 60, and play there for five minutes. | It is clearly smoother. |
| 2 | Watch the characters there. Turn the camera, and walk around corners. | Nobody flickers or is missing. Somebody who comes into view can appear a moment late. |
| 3 | Open the game menu, **Frame rate**, and switch **Quick visibility checks** off and on again. | The frame rate drops and comes back. The dialog shows it each time you open it. |
| 4 | Close the game and export a support ZIP. | It holds `runtime/frame-rate.json` and `runtime/game-cores.json`. |
| 5 | Turn on **Settings → Diagnostics & capture → Find frame stalls**. Play at the busy place for five minutes, close the game, and export a second support ZIP. | It is less smooth for six seconds now and then. That is the comparison: every 15 seconds, the game goes without one of the two changes. The switch is off again afterwards. |

**Heat:** end the test if the device gets uncomfortably hot, or if its fan does not work properly. The app gives the fastest core back when Android reports heat.

**If characters flicker or are missing**, switch **Quick visibility checks** off in the game menu and say where it happened.

**If the game does not start or stops by itself**, start it again. If that repeats, switch **Fastest core for the game** off, and export a support ZIP.
