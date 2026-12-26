# LSB Android 0.10.0 on the Thor

Version 0.10.0, Android version code 95. Install it over 0.9.0 or 0.9.1. The server, the client and all saves stay as they are. Use only an APK signed with the original certificate (SHA-256 `f1e6b27114c823eaf938d0b43316572303ae9e88743776112a705356c46a035e`). An APK taken straight from GitHub Actions has a throwaway signature, and Android refuses it over your app. Never uninstall, because that deletes the app's data.

**Part 1 needs no more cooling than usual play. Leave part 2 until the fan works again.** While the fan is broken, the processor slows down to stay cool, and part 1 can stay below 30 FPS as well. The short stop once a second must be gone all the same.

## Part 1: 30 FPS, about fifteen minutes

| # | Do this | Expect |
|---|---|---|
| 1 | Play a few minutes without changing anything. | Everything as before. |
| 2 | **Settings → Display & performance → Game frame rate → 30 FPS steady**. Start the game. | The title screen looks as always. |
| 3 | Enter the world. Open **☰ → Frame rate**. | It shows about 30 FPS and the work per frame. If it says that this client version is not supported yet, stop here and send the support ZIP. |
| 4 | Stand in the town where you made the recording and turn the camera for a minute. | No short stop once a second any more. |
| 5 | Walk through the town for five minutes. Zone once. Fight something. | Smoother than before. Walking, casting and recast timers at normal speed. |
| 6 | Close the game. **Settings → Diagnostics & capture → Find frame stalls**: on. Start again with 30 FPS steady, stand in the same town for two minutes, then walk around there for two more. Close the game. | The switch is off again afterwards. |
| 7 | Export a support ZIP. | It holds `runtime/frame-profile.json`, `runtime/frame-rate.json` and `runtime/heat.json`. |

## Part 2: 60 FPS, with a working fan

| # | Do this | Expect |
|---|---|---|
| 8 | Start the game with **Automatic**. In a quiet place, open **☰ → Frame rate**. | About 60 FPS. |
| 9 | Walk through a crowded town for ten minutes. | 60 or 30 without a change in walking speed. The menu says why when it is at 30. |
| 10 | Switch between 30, 60 and Automatic in the menu. | Each change shows within a second. |
| 11 | Play half an hour, then export a support ZIP. | The work per frame, the changes and the heat of the whole session. |

**If the game does not start or behaves strangely**, choose **30 FPS · the game's own timing** and start it again. Nothing else needs to be undone. Please send the support ZIP.
