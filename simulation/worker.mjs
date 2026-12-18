import { initialize, SorterPhysics } from "./physics.mjs";
import { runScenario } from "./scenarios.mjs";

let model;
const ready = initialize();
self.onmessage = async ({ data }) => {
  try {
    await ready;
    if (data.model) {
      model = data.model;
      self.postMessage({ ready: true });
      return;
    }
    const { mechanics, options, scenario } = data;
    // A new probe must not inherit previous contacts or hinge impulses.
    // Runs that intentionally accumulate marbles use a single continuous world.
    const physics = new SorterPhysics(model, mechanics);
    try {
      const result = runScenario(physics, scenario, options);
      self.postMessage({ result });
    } finally {
      physics.world.free();
    }
  } catch (error) {
    self.postMessage({ error: error.message });
  }
};
