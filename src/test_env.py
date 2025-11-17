"""
Single-Intersection Traffic Environment for Testing
Adapted from env.py for testing on single intersection scenarios
"""

import traci
import sys
from sumolib import checkBinary
import numpy as np


class SingleIntersectionEnv:
    def __init__(self, config_path, mode='binary'):
        """
        Initialize single-intersection environment for testing

        Args:
            config_path: Path to SUMO config file (e.g., test_scenario_1/simulation.sumocfg)
            mode: 'gui' for visualization, 'binary' for headless
        """
        if mode == 'gui':
            self.sumoBinary = checkBinary('sumo-gui')
        else:
            self.sumoBinary = checkBinary('sumo')

        self.sumoCmd = [
            self.sumoBinary,
            "-c",
            config_path,
            '--no-step-log',
            '-W',
        ]

        self.time = None
        self.decision_time = 5  # Same as training: 5 seconds per decision
        self.n_intersections = 1  # Single intersection
        self.n_phase = 8  # Total SUMO phases (for state encoding)

        # Action mapping: agent actions (0-3) → SUMO phases
        # Action 0: EW through (phase 0), Action 1: EW left (phase 1)
        # Action 2: NS through (phase 4), Action 3: NS left (phase 5)
        self.action_to_phase = {0: 0, 1: 1, 2: 4, 3: 5}

        # Track last direction for the single intersection
        self.last_direction = None

        # Pending transitions
        self.pending_transitions = None

    def reset(self):
        """Start new episode"""
        traci.start(self.sumoCmd)
        traci.simulationStep()
        self.time = 0

        # Reset direction tracking for new episode
        self.last_direction = None
        self.pending_transitions = None

        return self.get_state()

    def get_state(self):
        """
        Get state for single intersection
        Returns: numpy array of shape (40,) for single agent
        """
        traffic_lights = traci.trafficlight.getIDList()

        if len(traffic_lights) == 0:
            raise RuntimeError("No traffic lights found in simulation")

        # Use first (and only) traffic light
        intersection_ID = traffic_lights[0]

        observation = []
        for lane in traci.trafficlight.getControlledLanes(intersection_ID):
            observation.append(traci.lane.getLastStepVehicleNumber(lane))
            observation.append(traci.lane.getLastStepHaltingNumber(lane))

        # Phase encoding (one-hot)
        phase = [0 for _ in range(self.n_phase)]
        current_sumo_phase = traci.trafficlight.getPhase(intersection_ID)
        logic_index = current_sumo_phase // self.n_phase
        if 0 <= logic_index < self.n_phase:
            phase[logic_index] = 1

        observation = np.array(observation + phase)
        return observation

    def apply_action(self, action):
        """
        Apply single agent action with smart phase transitions

        Args:
            action: int (0-3) representing the agent's action
        """
        self.pending_transitions = None  # Clear previous transition

        traffic_lights = traci.trafficlight.getIDList()
        intersection_ID = traffic_lights[0]

        target_phase = self.action_to_phase[action]
        current_phase = traci.trafficlight.getPhase(intersection_ID)

        # Determine direction of agent action
        new_direction = 'EW' if action in [0, 1] else 'NS'

        # Initialize last_direction if this is first action
        if self.last_direction is None:
            self.last_direction = new_direction
            traci.trafficlight.setPhase(intersection_ID, target_phase)
            return

        # Check if direction changed
        if self.last_direction == new_direction:
            # Same direction: directly set target phase
            if current_phase != target_phase:
                traci.trafficlight.setPhase(intersection_ID, target_phase)
        else:
            # Direction change: need safety transition
            # Yellow (3s) + all-red (2s) = 5s fits decision_time
            if self.last_direction == 'EW':
                yellow_phase = 2  # EW yellow
                clearance_phase = 3  # All-red
            else:
                yellow_phase = 6  # NS yellow
                clearance_phase = 7  # All-red

            # Store transition for step() to execute
            self.pending_transitions = {
                'yellow': yellow_phase,
                'clearance': clearance_phase,
                'target': target_phase
            }

            # Update direction tracking
            self.last_direction = new_direction

    def step(self, action):
        """
        Execute one environment step

        Args:
            action: int (0-3) representing the agent's action

        Returns:
            state: numpy array (40,)
            reward: float
            done: bool
        """
        self.apply_action(action)

        # Handle pending transitions with proper timing
        if self.pending_transitions:
            traffic_lights = traci.trafficlight.getIDList()
            tl_id = traffic_lights[0]

            # Execute yellow phase (3 seconds)
            traci.trafficlight.setPhase(tl_id, self.pending_transitions['yellow'])
            for _ in range(3):
                traci.simulationStep()
                self.time += 1

            # Execute all-red clearance (2 seconds)
            traci.trafficlight.setPhase(tl_id, self.pending_transitions['clearance'])
            for _ in range(2):
                traci.simulationStep()
                self.time += 1

            # Set target phase (will be active for next step)
            traci.trafficlight.setPhase(tl_id, self.pending_transitions['target'])
        else:
            # No transitions: run normal simulation for decision_time
            for _ in range(self.decision_time):
                traci.simulationStep()
                self.time += 1

        state = self.get_state()
        reward = self.get_reward()
        done = self.get_done()
        return state, reward, done

    def get_reward(self):
        """Calculate reward (negative halting vehicles)"""
        traffic_lights = traci.trafficlight.getIDList()
        intersection_ID = traffic_lights[0]

        reward = 0.0
        for lane in traci.trafficlight.getControlledLanes(intersection_ID):
            reward += traci.lane.getLastStepHaltingNumber(lane)

        return -reward

    def get_done(self):
        """Check if episode is complete"""
        # Episode ends when either all vehicles are gone OR time limit reached
        return traci.simulation.getMinExpectedNumber() == 0 or self.time >= 3600

    def get_vehicle_stats(self):
        """Get vehicle statistics from current simulation"""
        try:
            stats = {
                'arrived': traci.simulation.getArrivedNumber(),
                'departed': traci.simulation.getDepartedNumber(),
                'running': len(traci.vehicle.getIDList()),
                'waiting': traci.simulation.getStartingTeleportNumber(),
            }
            return stats
        except:
            return None

    def close(self):
        """Close SUMO simulation"""
        try:
            traci.close()
        except:
            pass


if __name__ == "__main__":
    # Test the environment
    env = SingleIntersectionEnv('./scenario/3x3/test_scenario_1/simulation.sumocfg', mode='gui')
    state = env.reset()
    print(f"State shape: {state.shape}")
    print(f"State: {state}")

    done = False
    step_count = 0
    while not done and step_count < 10:
        action = np.random.randint(0, 4)
        state, reward, done = env.step(action)
        step_count += 1
        print(f"Step {step_count}: action={action}, reward={reward:.2f}, done={done}")

    env.close()
