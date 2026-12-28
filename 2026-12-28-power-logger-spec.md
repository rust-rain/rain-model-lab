# Power logger for the AI home server

Prepared 2026-12-28 (Europe/Berlin).

## Goal

Find out what `ai-home-server` draws at the wall in continuous operation, and which workload causes it. The result decides whether the machine can be Adam's always-on host, should sleep at night, or stays on demand.

```mermaid
flowchart LR
    K["/proc, RAPL, hwmon"] --> L[power/power_logger.py]
    G[NVML: GPU] --> L
    O[Ollama: loaded model] --> L
    L -->|every 10 s| D[(SQLite on the server)]
    P[Smart plug: watts at the wall] -->|manual or automatic| D
    D --> R["report: watts and EUR per month by state"]
```

## Scope

- In: CPU, CPU package power, GPU, RAM, disk, network, temperatures, loaded model, top processes, wall watts, a report.
- Out: switching the machine off or on, moving Adam, changing GPU or CPU power settings.

## Design

- Python standard library only, one process, one SQLite file in `/var/lib/power-logger`. Collected data never goes into Git.
- NVML is called directly instead of starting `nvidia-smi` every 10 seconds, so that measuring costs little power.
- Process rows hold name, user, systemd unit, CPU and memory. **Command lines are not stored**, because they can contain secrets.
- Component power (CPU package plus GPU) is not wall power: mainboard, RAM, SSD, fans, pump and power supply losses are missing. Only plug readings answer the cost question.
- Timestamps are UTC epoch seconds. Reports show Europe/Berlin.

## Checklist and acceptance

- [x] Unit tests cover counter differences, counter wrap, process ranking, cost and the wall/system join.
- [x] Both services are enabled at boot (an actual reboot is not tested yet).
- [x] Two rows are about 10 seconds apart, and CPU, GPU and network values react to a load.
- [x] The logger itself uses less than 1 % of one CPU core.
- [x] Wall readings arrive from the plug every 30 seconds or can be added by hand, and the report joins them to the system state.

## Smart plug

`power/anker_plug.py` asks the Anker cloud for the plug's status and never switches it. It uses the community library [anker-solix-api](https://github.com/thomluther/anker-solix-api) (MIT, pinned commit), which is unofficial and can break at any time. It runs as its own unprivileged service and hands over one JSON file, so the third-party code and the cloud login stay away from the root logger. The login is passed with systemd `LoadCredential` and is not in Git.

## Install and use

```bash
sudo install -D -m755 -t /opt/power-logger power/power_logger.py power/anker_plug.py
sudo uv venv --python /usr/bin/python3 /opt/power-logger/venv
sudo uv pip install --python /opt/power-logger/venv/bin/python aiohttp aiofiles cryptography paho-mqtt \
  "anker-solix-api @ git+https://github.com/thomluther/anker-solix-api@5085b05870633dee8e842443894647d367a2b8a6"
# put the login into /etc/power-logger/anker-email and anker-password (root only, mode 600)
sudo install -m644 -t /etc/systemd/system power/*.service
sudo systemctl daemon-reload && sudo systemctl enable --now power-logger anker-plug

sudo python3 /opt/power-logger/power_logger.py report --hours 168 --price 0.35
```
