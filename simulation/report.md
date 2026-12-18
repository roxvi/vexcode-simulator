# Assembly 69 with a proposed four-bin selector

The hand-loaded run sorted 12 half-inch marbles. Three steel marbles landed in the fixed rear compartment. Three clear, three wood and three opaque marbles landed in separate moving compartments. The tray moves under one guided opening. Look for the different final positions relative to the tray, even though the falling marbles pass the same point.

The original STEP has three lower bores. At the two right bore centers, the upper floor spans Z −107.024 to −105.521 mm. The right disk release at X 35, Y 40.014 mm has a solid lower plate from Z −127.271 to −124.271 mm. Rotating the inspection disk alone cannot select those bores. The original feed also jams at a 12.40 mm upper transfer gap. The full hopper probe delivers zero of twelve to the flap. Both feed directions jam. With the hopper frame suppressed, the next contact is between the ramp mount and ramp. With both upper obstructions suppressed, the ball wedges at the inlet guide. The original inspection disk, upper release and lower plate are unchanged between the two STEP files.

## What changed

The proposed hardware adds a 15.2 mm bore and guide directly below the right disk release. It opens space inside the collection base for a 20 mm pitch, three-compartment sliding tray. A removable insert closes the opening into the new rear extension and retains steel in the rear compartment. The simulated travel is 0.2 mm per degree of Smart Motor rotation on port 5. An external drive, linkage and rails still need mechanical design. The 393 in the original model is inactive. A passive flap with an assumed 4.5 g opening load is modeled separately.

## How the test works

Python runs the packaged project with a local V5 device interface. The simulation uses Rapier contact dynamics at 1,200 steps per second, source STEP meshes and the replacement lower solids. The optical model simulates lamp transmission and two heads with independent light levels. The classifier receives sensor samples. The test operator confirms rear catches and held marbles, and the test measures each marble against physical compartment walls in the moving frame. It checks the earlier catches after every delivery. Setup and training marbles are cleared separately. The recorded batch skips empty disk returns.

For an independent probe, choose Hand-load cycle. Keep the same marble and change Drop mechanism. This live control chooses a physical target directly. The recorded program run uses the KNN model. Disk station and Drilled exit probe the original plate.

## Limits

This is a concept test. Travel is kinematic. No linkage compliance, available drive torque, belt slip, printed tolerances or measured sensor calibration are established. The software cannot independently confirm the passive flap or a final catch. Test with one known marble of each type before sorting. Train on the actual marbles. The simulation does not establish that an arbitrary mix of twelve will fit.
