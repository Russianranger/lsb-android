# LSB Android 0.10.1 on the Thor

Version 0.10.1, Android version code 96. Install it over 0.10.0. The server, the client, all settings and all saves stay as they are. Use only an APK signed with the original certificate (SHA-256 `f1e6b27114c823eaf938d0b43316572303ae9e88743776112a705356c46a035e`). Never uninstall, because that deletes the app's data.

| # | Do this | Expect |
|---|---|---|
| 1 | Start the game with your settings, **60 FPS** and **Runtime syscall filtering** on. Enter the world and close the game. | It starts. |
| 2 | Do that nine more times. Entering the world is enough. | Every start works. If the graphics test gets stuck, the app says so and repeats it by itself. |
| 3 | Play for half an hour. | No freeze, and no short stop once a second. |
| 4 | Only if you want to help with the busy places that stay below 60: turn on **Settings → Diagnostics & capture → Find frame stalls**, start the game, and walk for five minutes where it was slow. | No crash. The switch is off again afterwards. |
| 5 | Export a support ZIP. | It holds `runtime/frame-rate.json` and, after step 4, `runtime/frame-profile.json`. |

**If the game stops by itself**, the message names a place such as `FFXiMain.dll+0x1234`. Export a support ZIP before the next start, because it keeps the details of the last sessions only.

**If a start fails**, start again. Nothing needs to be switched off.
