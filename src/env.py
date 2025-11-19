import traci, sys
from sumolib import checkBinary
import numpy as np


class TrafficEnv:
    def __init__(self, mode='binary'):
        # If the mode is 'gui', it renders the scenario.
        if mode == 'gui':
            self.sumoBinary = checkBinary('sumo-gui')
        else:
            self.sumoBinary = checkBinary('sumo')
        self.sumoCmd = [
                self.sumoBinary, 
                "-c", 
                './scenario/3x3/vietnamese_traffic_3x3/simulation.sumocfg', 
                '--no-step-log', 
                '-W',
                ]

        self.time = None
        self.decision_time = 5  # Reduced for finer control
        self.n_intersections = 9
        self.n_phase = 8  # Total SUMO phases (for state encoding)

        # Action mapping: agent actions (0-3) → SUMO phases
        # Action 0: EW through (phase 0), Action 1: EW left (phase 1)
        # Action 2: NS through (phase 4), Action 3: NS left (phase 5)
        self.action_to_phase = {0: 0, 1: 1, 2: 4, 3: 5}

        # Track last direction for each intersection (for safety transitions)
        # 'EW' for actions 0-1, 'NS' for actions 2-3
        self.last_direction = {}

        # Pending transitions: {intersection_id: (yellow_phase, clearance_phase, target_phase)}
        self.pending_transitions = {}
        
        # print("Calculating max controlled lanes and state dimension...")
        # try:
        #     traci.start(self.sumoCmd)
        #     self.traffic_light_ids = traci.trafficlight.getIDList()
        #     if len(self.traffic_light_ids) != self.n_intersections:
        #          print(f"Warning: Expected {self.n_intersections} traffic lights, but found {len(self.traffic_light_ids)} in SUMO.")
        #          self.n_intersections = len(self.traffic_light_ids) # Cập nhật lại số lượng agents

        #     self.max_controlled_lanes = 0
        #     for tl_id in self.traffic_light_ids:
        #         lanes = traci.trafficlight.getControlledLanes(tl_id)
        #         self.max_controlled_lanes = max(self.max_controlled_lanes, len(lanes))

        #     # state_dim = (số làn tối đa * 2 giá trị mỗi làn) + số pha (one-hot)
        #     self.state_dim = (self.max_controlled_lanes * 2) + self.n_phase
        #     print(f"Max controlled lanes: {self.max_controlled_lanes}")
        #     print(f"Calculated state_dim: {self.state_dim}")
        #     traci.close()
        # except traci.TraCIException as e:
        #     print(f"Error initializing Traci for dimension calculation: {e}")
        #     print("Please ensure the SUMO configuration file path is correct and SUMO can start.")
        #     sys.exit(1)

    def reset(self):
        traci.start(self.sumoCmd)
        traci.simulationStep()
        self.time = 0

        # Reset direction tracking for new episode
        self.last_direction = {}
        self.pending_transitions = {}

        return self.get_state()

    def get_state(self):
        # state: N X D array, where N is the number of traffic lights and D is the dimension of each observation
        state = []
        for i, intersection_ID in enumerate(traci.trafficlight.getIDList()):
            observation = []
            for lane in traci.trafficlight.getControlledLanes(intersection_ID):
                observation.append(traci.lane.getLastStepVehicleNumber(lane))
                observation.append(traci.lane.getLastStepHaltingNumber(lane))

            phase = [0 for _ in range(self.n_phase)]
            current_sumo_phase = traci.trafficlight.getPhase(intersection_ID)
            logic_index = current_sumo_phase // self.n_phase # Ví dụ: 2 // 2 = 1
            if 0 <= logic_index < self.n_phase:
                phase[logic_index] = 1 # phase[1] = 1 -> [0, 1]
            observation = np.array(observation + phase)
            state.append(observation)

        state = np.array(state)
        return state

    def apply_action(self, actions):
        """
        Prepare actions with smart phase transitions.
        Actions 0-3 map to main phases (EW through, EW left, NS through, NS left).
        Records transitions that need yellow + all-red clearance when switching directions.
        """
        self.pending_transitions = {}  # Clear previous transitions

        for i, intersection_ID in enumerate(traci.trafficlight.getIDList()):
            agent_action = actions[i]
            target_phase = self.action_to_phase[agent_action]
            current_phase = traci.trafficlight.getPhase(intersection_ID)

            # Determine direction of agent action
            new_direction = 'EW' if agent_action in [0, 1] else 'NS'

            # Initialize last_direction if this is first action for this intersection
            if intersection_ID not in self.last_direction:
                self.last_direction[intersection_ID] = new_direction
                traci.trafficlight.setPhase(intersection_ID, target_phase)
                continue

            # Check if direction changed
            last_dir = self.last_direction[intersection_ID]

            if last_dir == new_direction:
                # Same direction: directly set target phase
                if current_phase != target_phase:
                    traci.trafficlight.setPhase(intersection_ID, target_phase)
            else:
                # Direction change: need safety transition
                # Yellow (3s) + all-red (2s) = 5s fits decision_time
                if last_dir == 'EW':
                    yellow_phase = 2  # EW yellow
                    clearance_phase = 3  # All-red
                else:
                    yellow_phase = 6  # NS yellow
                    clearance_phase = 7  # All-red

                # Store transition for step() to execute
                self.pending_transitions[intersection_ID] = {
                    'yellow': yellow_phase,
                    'clearance': clearance_phase,
                    'target': target_phase
                }

                # Update direction tracking
                self.last_direction[intersection_ID] = new_direction

    def step(self, actions):
        self.apply_action(actions)

        # Handle pending transitions with proper timing
        if self.pending_transitions:
            # Execute yellow phase (3 seconds)
            for tl_id, transition in self.pending_transitions.items():
                traci.trafficlight.setPhase(tl_id, transition['yellow'])

            for _ in range(3):
                traci.simulationStep()
                self.time += 1

            # Execute all-red clearance (2 seconds)
            for tl_id, transition in self.pending_transitions.items():
                traci.trafficlight.setPhase(tl_id, transition['clearance'])

            for _ in range(2):
                traci.simulationStep()
                self.time += 1

            # Set target phase (will be active for next step)
            for tl_id, transition in self.pending_transitions.items():
                traci.trafficlight.setPhase(tl_id, transition['target'])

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
        # Get simulation-wide metrics
        arrived = traci.simulation.getArrivedNumber()
        loaded = traci.simulation.getLoadedNumber()
        inserted = traci.simulation.getDepartedNumber()
        waiting_to_enter = loaded - inserted  # Critical: vehicles blocked from entering

        reward = [0.0 for _ in range(self.n_intersections)]

        for i, intersection_ID in enumerate(traci.trafficlight.getIDList()):
            # Local: penalize halting vehicles at this intersection
            halting = sum(traci.lane.getLastStepHaltingNumber(lane)
                         for lane in traci.trafficlight.getControlledLanes(intersection_ID))

            # Global (shared): reward completed trips
            throughput_bonus = arrived / self.n_intersections

            # Global (shared): penalize vehicles that can't enter network
            insertion_penalty = waiting_to_enter / self.n_intersections

            # Combined: balance long-term (throughput) vs short-term (halting)
            reward[i] = throughput_bonus - 0.1 * halting - 0.5 * insertion_penalty

        return np.array(reward)

    def get_done(self):
        # Episode ends when either all vehicles are gone OR time limit reached (3600 seconds)
        return traci.simulation.getMinExpectedNumber() == 0 or self.time >= 3600

    def close(self):
        traci.close()


if __name__ == "__main__":
    env = TrafficEnv()
    state = env.reset()
