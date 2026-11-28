# Sparki Agent

**Kurzfassung (DE):** Das Projekt entstand am 28. November 2026 an einem Tag auf einem OpenAI-Hackathon im Team Mike Mayer, Ben und Talha. Die Firmware steuert den Sparki beim Linienfolgen und übernimmt zeitkritische Sicherheitsstopps. Ein Python-Backend auf dem Laptop verbindet Weboberfläche, lokale Vosk-Sprachsteuerung und einen KI-Agenten, der Missionen mit Sensoren und Befehlen ausführt.

*Built in one day by a three-person team orchestrating parallel Codex agents, with a headless compile-and-flash pipeline and no Arduino IDE.*

![Demo: Sparki follows the line, detects a cup, pushes it aside with the gripper and continues](docs/media/demo.gif)

*Sparki follows the line, detects a cup, pushes it aside with the gripper and continues (2× speed).*

## What it does

- **Line following:** Three downward-facing line sensors drive the firmware control loop. If the line is lost, the firmware searches in small turns and reports when it finds the line again.
- **Natural-language missions:** A tool-using agent observes sensor readings, chooses actions and returns a summary. It has no camera input.
- **Voice control:** Vosk recognizes a fixed set of short English commands locally. The wake phrase “Hey Sparky” (also “Sparky”) starts a short recording; open-ended speech is sent to OpenAI for transcription and then starts a mission.
- **Spoken responses:** The browser reads agent `say` messages and the final mission summary using its built-in speech synthesis. The robot can also show the text and a face on its LCD.
- **Obstacle clearing:** When enabled during line following, two consecutive ultrasonic readings at 6 cm or less trigger the gripper routine to move an obstacle aside. The routine is interruptible and checks for table edges.
- **Scan and radar:** The servo-mounted ultrasonic sensor scans a range of angles; the website plots the readings and nearest return.
- **Robot feedback:** The LCD displays text and five faces. The buzzer plays single tones and backend-sequenced melodies.
- **Gestures:** `spin` turns 360 degrees; `hello` pauses and waves the sensor head.
- **Safety stops:** Firmware checks table edges during movement and stops close forward motion when its obstacle condition is met. The `S` command interrupts movement; the backend also provides an urgent stop path for active missions and melodies.
- **Web controls and hardware checks:** The HTML/JavaScript page provides manual driving, sensor controls, live logs, mission status and guided hardware tests. Motion checks ask the operator to confirm the observed movement.

## Demo videos

- [Full demo](docs/media/full-demo.mp4) – line following and obstacle clearing on the course (about 1.5 min).
- [Obstacle clearing, top view](docs/media/obstacle-clearing-top.mp4) – Sparki stops at a cup on the line, moves it aside and returns to the line.
- [Obstacle clearing, side view](docs/media/obstacle-clearing-side.mp4) – the same routine from a second angle.
- [Line following](docs/media/line-following.mp4) – close-up of Sparki following the line.

The videos are shortened and have no sound.

![Hackathon setup: Sparki, the line-following course and the laptop running the control software](docs/media/setup.jpg)

*Hackathon setup with the ArcBotics course.*

## Architecture

```mermaid
flowchart LR
  Browser["Web UI<br/>HTML and JavaScript"] -->|HTTP API| Backend
  Microphone["Laptop microphone"] --> Vosk["Vosk listener<br/>offline short commands and wake word"]
  Vosk --> Backend["Python backend<br/>HTTP server and mission orchestration"]
  Backend --> Agent["AI mission loop<br/>tool calls and validation"]
  Agent <-->|model and transcription API| OpenAI["OpenAI API"]
  Agent -->|robot tools| Worker["One SerialWorker<br/>command queues"]
  Backend --> Worker
  Worker -->|USB serial| Firmware["Sparki firmware<br/>Arduino / ATmega32U4"]
```

The backend owns the serial connection. A single worker sends queued commands and matches replies to the active command; the stop path is prioritized. The website and the microphone listener feed requests to the backend, while the mission loop calls the same robot tools.

The firmware handles line tracking, stepwise movement, edge checks and close-obstacle checks on the robot. Those time-sensitive loops do not wait for speech recognition or an AI response. The laptop runs the web server, local Vosk recognition, mission orchestration and tool validation; mission reasoning and free-form audio transcription use the OpenAI API.

The serial interface and its response formats are specified in [docs/protocol.md](docs/protocol.md). The website/backend HTTP contract is in [docs/api.md](docs/api.md).

## Hardware

The robot is an **ArcBotics Sparki** based on the **ATmega32U4**, with 2.5 KB of SRAM.

**Sensors:** five downward-facing floor sensors: three line sensors and two edge sensors; three light sensors; and an ultrasonic range sensor on the movable head.

**Actuators and feedback:** differential drive motors, gripper, head servo, RGB LED, LCD and buzzer.

Current firmware build, compiled with `kompilieren.cmd` (compile only; no upload):

- Flash: **25,508 / 28,672 bytes (88%)**
- Global RAM: **2,119 / 2,560 bytes (82%)**, leaving **441 bytes** for local variables

The RAM use is above the 75% target in [AGENTS.md](AGENTS.md), so changes to the firmware need to preserve the fixed-buffer and flash-stored-text approach.

## How the AI agent works

The agent is implemented in `backend/app.py`. It uses the OpenAI Responses API with function tools. Tool calls are validated by the backend and then sent through the serial worker; firmware `OK` and `ERR` replies become tool results.

| Group | Agent tools |
| --- | --- |
| Sensors | `get_distance`, `scan`, `get_light`, `get_edges` |
| Movement and line control | `move`, `turn`, `gripper`, `follow_line`, `set_speed`, `head`, `autoclear` |
| Gestures and communication | `spin`, `hello`, `say` |
| Display and sound | `beep`, `play_melody`, `show_text`, `show_face`, `clear_display` |

A mission follows an observe–think–act loop:

1. The user enters a mission in the website or speaks after the wake phrase.
2. The model requests sensor tools before movement and chooses an action from the returned readings.
3. The backend validates each call, sends its serial command and returns the result—including hardware errors—to the model.
4. The loop ends when the model has no more tool calls, or when the user stops it. The website shows the agent log and speaks the final summary.

A mission is limited to **30 tool calls**. Each move is limited to 30 cm, each turn to 180 degrees, scan angles to −80…80 degrees, and scan steps to 5…40 degrees. Speed is limited to 30…100%. Melodies contain at most 120 notes and 60 seconds of total duration; the backend sequences each note and its gap.

Example mission prompts:

- “Measure the distance straight ahead and report it.”
- “Find the cup and stop about 5 cm in front of it.”

These are instructions to a sensor-only agent, not guarantees about a particular physical layout.

## Getting started (Windows)

1. Install **SparkiDuino** and **Python 3**.
2. For AI missions and wake-word transcription, create a local `.env` in the repository root and set the variables your setup needs: `OPENAI_API_KEY`, `OPENAI_MODEL`, and `OPENAI_TRANSCRIBE_MODEL`. Keep secret values out of Git.
3. For voice input, download the [English Vosk model `vosk-model-en-us-0.22-lgraph`](https://alphacephei.com/vosk/models/vosk-model-en-us-0.22-lgraph.zip) and extract it under `models/vosk-model-en-us-0.22-lgraph/`.
4. Connect the Sparki over USB and run `starten.cmd`. On first run, it creates a Python virtual environment, installs the backend requirements and opens the local control page.
5. To work without the robot, run `python backend/app.py --fake`. The simulator exposes the same web interface and protocol-style responses for development of the backend, agent and website.

The simulator is a small tabletop model with a fixed cup, an optional obstacle and simplified sensor readings; it is useful for exercising the software flow, not for validating physical movement or firmware timing.

## How we built it

The project was built in one day at an OpenAI hackathon on November 28, 2026, by Mike Mayer, Ben and Talha. Most of the code was written by Codex agents working in parallel, with separate worktrees and branches for Firmware, Backend, Website, Tester and Debugger tasks; the boundaries and workflow are recorded in [AGENTS.md](AGENTS.md) and [docs/codex-plan.md](docs/codex-plan.md).

The team defined the architecture and interface contracts, split work into reviewable tasks, tested the robot hardware, investigated failures and integrated the branches. A protocol-compatible simulated Sparki supports software work without hardware. The website includes guided hardware tests, and `logs/latest.log` records serial, HTTP, client and error events for diagnosis.

## Headless firmware toolchain

The firmware toolchain does not use the Arduino IDE. `kompilieren.cmd` invokes `arduino-builder` from the SparkiDuino installation, compiles the sketch and writes the HEX file and build output under `build/`. The command-line build also reports flash and global RAM use, so a coding agent can edit the sketch, compile it and report memory use without someone operating the IDE.

The website upload button calls `POST /api/upload`. The backend closes its current serial connection, runs `kompilieren.cmd`, performs the 1200-baud bootloader reset, finds the Sparki bootloader device and writes the HEX file with `avrdude`. It waits for the normal device connection to return; the website then calls `/api/connect` again automatically.

Agents may compile but must not flash or open the robot's serial connection. A feature-branch upload could silently replace firmware the team had already tested; `AGENTS.md` therefore reserves uploads for a person after review and testing. The fake-mode checks exercise the backend and website flow, but do not execute the compiled firmware or replace hardware validation.

```mermaid
flowchart LR
  Agent["Codex agent<br/>edit firmware"] --> Compile["kompilieren.cmd<br/>arduino-builder"]
  Compile --> Hex["HEX + memory report<br/>build/"]
  Hex --> Fake["Tester agent<br/>Fake-mode software checks"]
  Fake --> Human["Human reviews and uploads<br/>with website button"]
  Human --> Api["POST /api/upload"]
  Api --> Reset["1200-baud bootloader reset<br/>find bootloader device"]
  Reset --> Flash["avrdude writes HEX"]
  Flash --> Reconnect["Website calls /api/connect"]
  Reconnect --> Hardware["Guided hardware tests<br/>on the Sparki"]
  Hardware --> Logs["logs/latest.log"]
  Logs --> Debugger["Debugger agent<br/>diagnosis + correction prompts"]
  Debugger --> Agent
```

This is the intended review loop: an agent changes and compiles firmware, a tester checks the software flow in fake mode, a person flashes the reviewed build from the website, hardware checks run, and the debugger uses the log to prepare focused fixes.

## Challenges and lessons learned

- **Serial command framing:** Single-letter commands consumed the first character of longer commands (for example, `LIGHT` versus `L`), corrupting command dispatch. The parser now treats only a complete `G` or `S` line as a command; see `docs/protocol.md` and commit `6e832cb`.
- **Motion responsiveness:** Long movements must still accept stop commands and check sensors. The firmware services serial input and safety checks between short motor segments and while motors are running; see commit `70c3d44`.
- **Line versus table edge:** The line-follow threshold was too high to reuse for edge detection, so a black line could be mistaken for a table edge. The firmware now has a separate lower edge threshold; see commit `fe6a060`.
- **Limited memory:** The ATmega32U4 leaves little room for runtime data. The sketch uses a fixed command buffer and flash-resident constant strings; the current build uses 88% of flash and 82% of RAM.
- **Melody timing:** A melody sent as separate model tool calls would leave note timing to the mission loop. The `play_melody` tool sends a complete validated sequence, and the backend schedules each note and pause; see commit `b1f5037`.
- **Protecting the tested firmware:** An upload from an agent branch could replace the firmware that the team had tested. The workflow now reserves uploads and serial access for people; see the rule in `AGENTS.md` and commit `8d89bec`.

## Team and contributions

- **Mike Mayer** ([Bumbelbeee](https://github.com/Bumbelbeee)): project platform, agent workflow, integration and the AI mission/tool loop.
- **Ben** (Git author `benxlin`): Vosk voice control and robot feedback, including voice-triggered gestures and speed commands.
- **Talha** (Git author `Talhaaa1905`): line-loss search and the initial ultrasonic obstacle detection and gripper-clearing routine.

The names `benxlin` and `Talhaaa1905` are taken from the authors of the `ben` and `talha` branches in the repository history.

## Limitations and next steps

- There is no camera input or implemented vision endpoint; missions only receive sensor readings.
- The current robot connection is USB serial. A Bluetooth transport is not implemented.
- The buzzer plays sequential notes; the current backend does not mix simultaneous tones.
- The firmware build uses 82% of SRAM and leaves 441 bytes for local variables.
- Vosk handles a fixed English command grammar. Open-ended speech after the wake phrase needs OpenAI transcription and network access.
- The fake Sparki does not model real line following, motor timing or sensor noise. Physical calibration and the guided hardware checks still require the real robot.
- The protocol's physical-verification checklist has unchecked items, so the corresponding checks should be repeated on the hardware before relying on those measurements.

## Repository structure

```text
.
├── firmware/Sparki_Linienfolger/Sparki_Linienfolger.ino
├── backend/
│   ├── app.py
│   ├── voice.py
│   ├── fake_sparki.py
│   └── requirements.txt
├── web/index.html
├── docs/
│   ├── api.md
│   ├── protocol.md
│   ├── codex-plan.md
│   └── media/            demo.gif, setup.jpg and demo videos
├── kompilieren.cmd
├── starten.cmd
└── AGENTS.md
```

**License:** to be decided.
