# VEXcode V5 simulator

Runs real VEXcode V5 Python programs (`.v5python`) against virtual V5 motors, optical sensors, a light sensor and a microSD card, inside a Rapier 3D physics model of a CAD assembly. The same device shims drive both the desktop test harness and an offline browser workbench.

The bundled model is the Assembly 69 marble sorter. See [SORTER_NOTES.md](SORTER_NOTES.md) for that build.

## Quick look

Open [Marble_Sorter_Simulator.html](Marble_Sorter_Simulator.html) in a WebGL 2 browser. It is self-contained and works offline.

## How it fits together

| Piece | Role |
| --- | --- |
| `simulation/physics.mjs` | Rapier world built from the CAD meshes in `model.json`, with motor-driven parts |
| `simulation/optics.mjs` | Simulated Optical and Light Sensor readings |
| `simulation/v5_bridge.mjs` | Line-delimited JSON bridge: firmware device calls in, V5 readings out |
| `simulation/test_v5.py` | Runs the VEXcode Python source under CPython with a fake `vex` module wired to the bridge |
| `simulation/micropython_vex.py`, `run_micropython.py` | Same, under desktop MicroPython |
| `simulation/package_v5.py` | Builds the `.v5python` project files from `Marble_Sorter.py` |
| `simulation/workbench.*`, `worker.mjs`, `build.mjs` | Browser workbench, bundled into the single offline HTML |
| `simulation/mesh_from_step.py` | Regenerates `model.json` from the STEP file |

## Setup

Needs Node, npm and Python 3 (plus `uv` for the browser and CAD checks).

```sh
npm ci --prefix simulation
python3 simulation/package_v5.py      # regenerate the .v5python files
python3 simulation/test_v5.py         # run the firmware against the virtual devices
npm run build --prefix simulation     # rebuild Marble_Sorter_Simulator.html
python3 simulation/verify.py
```

The full test list is in [SORTER_NOTES.md](SORTER_NOTES.md#reproduce-the-tests). Sensor readings, drive behavior and the flap response are estimates. They don't predict the physical build.

Third-party licenses (three.js, Rapier) are in `simulation/licenses/`.
