# Four-bin sorter for ½-inch marbles

Open [the offline simulator](Marble_Sorter_Simulator.html) in a WebGL 2 browser. Select **Bin close-up** and drag the timeline to the right to see all twelve marbles. The teal part moves. The steel catch stays fixed. Select **Hand-load cycle** to try different tray positions with the same marble or compare against the original lower plate. These single-cycle tests set the tray manually in software. The recorded batch uses the packaged classifier.

## Why the old sorter mixed the lighter marbles

The inspection disk has one pocket. Its fixed floor lets the inspected marble out at a single right-side station. Although there are two drilled right-side openings farther down, solid material above them prevents a direct drop from the disk at those angles. The original controller released every lighter marble at the same station and expected a person to position a cup. The old test credited the requested label after a catch at either opening.

This version positions a compartment before release, then checks the motor encoder. The simulator records the hole crossing and checks the sphere against the moving inside walls and floor. It rechecks all earlier marbles after every new catch. A stall or an ambiguous classification stops release. A human still confirms actual catches on the Brain.

[The landing audit](Landing_Audit.csv) compares the same input sequence and loading offsets. The comparison column uses the earlier Assembly 1 run. All nine lighter marbles fell through the middle-right hole. On the unchanged Assembly 69 lower plate, direct tests of clear, wood and opaque also used the middle-right hole. Its coordinates were recorded one marble at a time. In the revised simulation the last three coordinate columns show the entire batch after the final catch. For the tray, subtract its final Y displacement from each marble’s Y coordinate to recover its position in the tray frame.

## Assembly 69 path checks

The [change inventory](simulation/assembly-changes.json) identifies the nine changed meshes. The single-pocket disk, the fixed floor and the three original lower bores are unchanged. The [unmodified geometry tests](simulation/current-paths.json) used the new meshes. The passive flap is an assumption in both versions.

In the forced 12-marble hopper test, zero reached LOAD and two left the assembly. The updated hopper gives 12.40 mm vertically at the lip and 12.21 mm perpendicular to the ramp. The marble is 12.70 mm. In the [isolated transfer tests](simulation/downstream.json), removing the hopper frame exposes a second obstruction between the ramp mount and ramp. Suppressing both the frame and ramp exposes a third obstruction between the ramp mount and inlet guide. These diagnostic removals isolate the obstructions. The hopper still requires a mechanical revision.

## Verified hand-fed runs on Assembly 69

The [recorded run](simulation/brain-replay.json) kept all twelve marbles in the simulation. It finished with three per material. A second desktop test after a simulated power cycle sorted seven steel, two clear, two wood and one opaque. A [desktop MicroPython run](simulation/cross-runtime-results.json) loaded the simulated training card and completed a second batch with five steel, three clear, two wood and two opaque. Each catch was checked in the moving tray frame. The [browser checks](simulation/browser-results.json) cover the offline replay, live controls, original plate, tray positions and upper transfer. Sensor responses and the operator are simulated.

## Classification limits

In a separate synthetic stress test with up to ±35% gain change, brightness noise and ±25° hue shifts, the classifier refused 3,139 of 6,000 nonempty lighter samples. It assigned no wrong material among the remaining samples in that test. These were variations of simulated readings. They do not predict accuracy on the physical build. An uncertain result stops the disk before release. Recheck the lamp and train on the actual marbles.

## Proposed hardware

[Lower_Tray_Concept.step](Lower_Tray_Concept.step) contains five lower parts in the original assembly coordinates, in millimeters. Suppress source solids 64 and 83 in the zero-based import order. The replacement plate retains the old openings and adds one directly below DROP. The modified base clears its right-side dividers. The remaining three parts are a drop sleeve, sliding tray and rear window cover.

| Feature | Dimension or location |
| --- | --- |
| Through-bore and sleeve | Ø15.2 mm, X 35, Y 40.014 |
| Tray body | 36 × 62 × 52.2 mm, X 17 to 53 |
| Each compartment | 32 × 18 mm inside, 50.2 mm deep |
| Centered tray position | Wood under the bore, with Clear toward −Y and Opaque toward +Y |
| Clear / Wood / Opaque targets | +20 / 0 / −20 mm from center |
| Assumed drive | 72 mm per motor revolution, +100° / 0° / −100° |
| Steel | Fixed rear catch, passive flap with assumed 4.5 g opening load |

The STEP is a fit concept. It omits the drive, attachment details, rails and physical flap. A motor and transmission must still be designed to translate the tray. The simulated sweep clears the modeled enclosure. Verify drive access, support, removal of caught marbles, load and travel limits before fabricating. The existing 393 remains inactive. Its open-loop jog cannot supply the feedback this firmware expects. A motor encoder cannot detect a loose linkage.

## Brain setup

Use [the no-funnel version](Marble_Sorter_No_Funnel.v5python) for the tested hand-feed arrangement. In that model the funnel, wheel, feed motor, upper frame, ramp and ramp mount are removed. Removing the funnel alone leaves the inlet blocked. [The hopper version](Marble_Sorter.v5python) includes feeder control for testing after a mechanical revision. On the original upper assembly, the first setup marble jams above the flap.

| Port | Device |
| --- | --- |
| Smart 1 and 2 | Top and side Optical Sensors |
| Smart 3 | Feed Smart Motor in hopper mode |
| Smart 4 | Inspection disk Smart Motor |
| Smart 5 | Additional tray Smart Motor with position feedback |
| Three-wire A | Light Sensor |
| Three-wire B | VEX flashlight power, physical on/off switch |

The controller uses the [VEX V5 Python motor API](https://api.vex.com/v5/home/python/Motion/motor_and_motor_group.html). The assumed drive ratio is configurable in [Marble_Sorter.py](Marble_Sorter.py). Set TRAY_PITCH to the measured motor degrees per 20 mm of positive Y travel. Inspect direction and end clearance before the first automatic move. The tray has no automatic homing switch.

1. Start empty. In **SETUP**, center Wood under the guide, then teach LOAD, LIGHT, OPTICAL and DROP. Toggle the physical lamp when prompted. Leave it on.
2. Test Steel, Opaque, Wood and Clear in the prompted order. Only steel should open the passive flap. Check the actual marked compartment before confirming. Remove test marbles between trials.
3. **TRAIN** records five placements per optical label plus an independent check for each. Include Empty. Vary the orientations and use actual samples. Clear the bins during training. The program saves to alternating FLMAN0.CSV and FLMAN1.CSV slots on microSD, or FLHOP0.CSV and FLHOP1.CSV in hopper mode. **DATA** can save or reload. Start with fresh training after optical changes.
4. **SORT** counts 12 confirmed catches. Press STEEL only when one steel marble reached the rear bin and the flap closed. Press HELD for one supported ball. Press EMPTY for a missed feed. Confirm CAUGHT only after checking the requested compartment. Select MISSING or STOP for a mismatch, jam or double feed. Stop and isolate power before clearing the mechanism. Empty compartments before they fill. The test covers mixed batches and does not establish capacity for twelve of one material.

## Reproduce the tests

The included simulator is self-contained. To rebuild it, run the commands below from this folder with Node, npm and Python 3. The simulator uses local V5 device shims. Its light readings, drive behavior and flap response are estimates.

```sh
npm ci --prefix simulation
python3 simulation/package_v5.py
node simulation/current_paths.mjs
node simulation/downstream.mjs
python3 simulation/test_selector.py
node simulation/steelprobe.mjs
python3 simulation/test_v5.py
npm run build --prefix simulation
python3 simulation/verify.py
uv run --no-project --python 3.13 --with playwright python -m playwright install chromium
uv run --no-project --python 3.13 --with playwright python simulation/test_workbench.py
```

The simulated card in `simulation/retest-card.json` is a test fixture only. Use `--reload simulation/retest-card.json` with the optional runtime to test loading those samples. Avoid copying synthetic data onto a real Brain. The optional second runtime uses `python3 simulation/run_micropython.py /path/to/micropython` with desktop MicroPython 1.13 and ujson. To regenerate the replacement parts and verify the tray clearance against the original source, run the following with the supplied STEP file.

```sh
uv run --no-project --python 3.13 --with cadquery-ocp==8.0.1.1 --with shapely==2.1.2 python simulation/make_tray.py "Assembly 69.step"
```

See [test notes](simulation/report.md), [physical selector checks](simulation/selector-results.json) and [controller results](simulation/v5-results.json).


The [steel retention test](simulation/retention-results.json) checks eight consecutive drops. The revised base has an external rear extension. A removable insert closes the steel channel in the proposed configuration. The tray check allows 0.10 mm. For rear steel contacts the limit is 0.20 mm, rising to 0.30 mm only when the physics engine confirms contact with the base or insert. Separate negative controls reject marbles outside the cover, wall or floor.
