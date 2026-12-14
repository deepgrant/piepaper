# piepaper

Raspberry Pi Zero 2 W · Waveshare 2.13″ e-Paper HAT (B) V4

**Sun & Moon** · `sun-moon`

![A 24-hour daylight ring, moon phase, clock and local sunrise and sunset times](docs/images/sun-moon.png)

| Day Dial · `day-dial` | Seven-segment clock · `clock` |
| :---: | :---: |
| ![24-hour dial with a digital time, date and IP address](docs/images/day-dial.png) | ![Red seven-segment time and date on black](docs/images/clock.png) |
| **Desk calendar** · `calendar` | **Pi health** · `health` |
| ![Day, weekday, month and year](docs/images/calendar.png) | ![CPU temperature, free disk space and Wi-Fi signal](docs/images/health.png) |

## Gradle tasks

For Pi tasks, set `pi=user@hostname` in your local `gradle.properties` or pass `-Ppi=user@hostname`.

| Command | What it does |
| --- | --- |
| `./gradlew piSsh` | Open an SSH shell on the Pi. |
| `./gradlew piStatus` | Show the active face, orientation and timer status. |
| `./gradlew piLogs` | Read recent display logs. |
| `./gradlew piDeploy` | Update the Python files and systemd units on the configured Pi. |
| `./gradlew piFace -Pface=sun-moon -Plocation=42.36,-71.06` | Select Sun & Moon and save the latitude and longitude on the Pi. This example uses Boston. |
| `./gradlew piFace -Pface=sun-moon` | Reuse the saved location and the Pi's local time zone. |
| `./gradlew piLocation -Plocation=42.36,-71.06` | Change the saved coordinates without switching faces. Use negative values for south or west. |
| `./gradlew piFace -Pface=day-dial` | Select any face above for the next five-minute refresh. |
| `./gradlew piFace -Pface=rotate` | Cycle through clock, calendar and Pi health every five minutes. |
| `./gradlew piOrientation -Pdegrees=180` | Turn the display upside down. Use `0` to restore it. |
| `./gradlew previews` | Regenerate the five images above. |
| `./gradlew test` | Run the display and timing tests locally. |
