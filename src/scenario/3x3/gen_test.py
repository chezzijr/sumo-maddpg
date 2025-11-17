#!/usr/bin/env python3
"""
SUMO Single Intersection Test Scenario Generator
Creates 3 test scenarios with asymmetric flows for evaluating trained RL models
"""

import os
import subprocess
import xml.etree.ElementTree as ET
from xml.dom import minidom


class TestScenarioGenerator:
    def __init__(self, scenario_number, output_dir=None):
        """
        Initialize Test Scenario Generator for single intersection

        Args:
            scenario_number: 1, 2, or 3 (different flow patterns)
            output_dir: Directory to save generated files (default: test_scenario_{number})
        """
        if scenario_number not in [1, 2, 3]:
            raise ValueError("scenario_number must be 1, 2, or 3")

        self.scenario_number = scenario_number
        self.output_dir = output_dir or f"test_scenario_{scenario_number}"

        # Single intersection setup
        self.block_length = 200
        self.num_lanes = 2

        # Vehicle distribution (same as training)
        self.vehicle_distribution = {
            'motorcycle': 0.75,
            'car': 0.20,
            'bus_truck': 0.05
        }

        # Medium difficulty (65% of max capacity)
        self.difficulty_multiplier = 0.65

        # Define flow patterns based on scenario number
        self._setup_flow_patterns()

        os.makedirs(self.output_dir, exist_ok=True)

    def _setup_flow_patterns(self):
        """Setup asymmetric flow patterns for each scenario"""

        if self.scenario_number == 1:
            # Scenario 1: Directional Dominance (Heavy N-S, Light E-W)
            # Total: ~1800 vph
            base_total = 1800
            self.scenario_name = "Directional Dominance (Heavy N-S)"
            self.flow_patterns_period1 = {
                'north': int(base_total * 0.35 * self.difficulty_multiplier),  # 409 vph
                'south': int(base_total * 0.35 * self.difficulty_multiplier),  # 409 vph
                'east': int(base_total * 0.15 * self.difficulty_multiplier),   # 176 vph
                'west': int(base_total * 0.15 * self.difficulty_multiplier),   # 176 vph
            }
            # Same pattern for both periods
            self.flow_patterns_period2 = self.flow_patterns_period1.copy()

        elif self.scenario_number == 2:
            # Scenario 2: Time-Varying Pattern (Morning vs Evening rush)
            # Period 1: Heavy West→East
            # Period 2: Heavy East→West
            base_total = 1800
            self.scenario_name = "Time-Varying (Morning/Evening Rush)"
            self.flow_patterns_period1 = {
                'west': int(base_total * 0.45 * self.difficulty_multiplier),   # 527 vph
                'east': int(base_total * 0.25 * self.difficulty_multiplier),   # 293 vph
                'north': int(base_total * 0.15 * self.difficulty_multiplier),  # 176 vph
                'south': int(base_total * 0.15 * self.difficulty_multiplier),  # 176 vph
            }
            self.flow_patterns_period2 = {
                'east': int(base_total * 0.45 * self.difficulty_multiplier),   # 527 vph (reversed)
                'west': int(base_total * 0.25 * self.difficulty_multiplier),   # 293 vph (reversed)
                'north': int(base_total * 0.15 * self.difficulty_multiplier),  # 176 vph
                'south': int(base_total * 0.15 * self.difficulty_multiplier),  # 176 vph
            }

        elif self.scenario_number == 3:
            # Scenario 3: Single Dominant Direction (80% from West)
            base_total = 1600
            self.scenario_name = "Single Dominant Direction (80% West)"
            self.flow_patterns_period1 = {
                'west': int(base_total * 0.80 * self.difficulty_multiplier),   # 832 vph
                'north': int(base_total * 0.08 * self.difficulty_multiplier),  # 83 vph
                'south': int(base_total * 0.07 * self.difficulty_multiplier),  # 73 vph
                'east': int(base_total * 0.05 * self.difficulty_multiplier),   # 52 vph
            }
            # Same pattern for both periods
            self.flow_patterns_period2 = self.flow_patterns_period1.copy()

        # Calculate totals for reporting
        self.total_flow_p1 = sum(self.flow_patterns_period1.values())
        self.total_flow_p2 = sum(self.flow_patterns_period2.values())

    def generate_nodes(self):
        """Generate nodes for single intersection with entry/exit nodes"""
        nodes_file = os.path.join(self.output_dir, "grid.nod.xml")

        root = ET.Element("nodes")

        # Central intersection node
        node = ET.SubElement(root, "node")
        node.set("id", "n0")
        node.set("x", "0")
        node.set("y", "0")
        node.set("type", "traffic_light")

        # Entry/exit nodes - North
        node = ET.SubElement(root, "node")
        node.set("id", "n_north")
        node.set("x", "0")
        node.set("y", str(self.block_length))
        node.set("type", "priority")

        # Entry/exit nodes - South
        node = ET.SubElement(root, "node")
        node.set("id", "n_south")
        node.set("x", "0")
        node.set("y", str(-self.block_length))
        node.set("type", "priority")

        # Entry/exit nodes - East
        node = ET.SubElement(root, "node")
        node.set("id", "n_east")
        node.set("x", str(self.block_length))
        node.set("y", "0")
        node.set("type", "priority")

        # Entry/exit nodes - West
        node = ET.SubElement(root, "node")
        node.set("id", "n_west")
        node.set("x", str(-self.block_length))
        node.set("y", "0")
        node.set("type", "priority")

        self._write_xml(root, nodes_file)
        print(f"✓ Generated nodes file: {nodes_file}")
        return nodes_file

    def generate_edges(self):
        """Generate edges connecting nodes"""
        edges_file = os.path.join(self.output_dir, "grid.edg.xml")

        root = ET.Element("edges")

        # North edges
        edge = ET.SubElement(root, "edge")
        edge.set("id", "e_north_in")
        edge.set("from", "n_north")
        edge.set("to", "n0")
        edge.set("numLanes", str(self.num_lanes))
        edge.set("speed", "13.89")

        edge = ET.SubElement(root, "edge")
        edge.set("id", "e_north_out")
        edge.set("from", "n0")
        edge.set("to", "n_north")
        edge.set("numLanes", str(self.num_lanes))
        edge.set("speed", "13.89")

        # South edges
        edge = ET.SubElement(root, "edge")
        edge.set("id", "e_south_in")
        edge.set("from", "n_south")
        edge.set("to", "n0")
        edge.set("numLanes", str(self.num_lanes))
        edge.set("speed", "13.89")

        edge = ET.SubElement(root, "edge")
        edge.set("id", "e_south_out")
        edge.set("from", "n0")
        edge.set("to", "n_south")
        edge.set("numLanes", str(self.num_lanes))
        edge.set("speed", "13.89")

        # East edges
        edge = ET.SubElement(root, "edge")
        edge.set("id", "e_east_in")
        edge.set("from", "n_east")
        edge.set("to", "n0")
        edge.set("numLanes", str(self.num_lanes))
        edge.set("speed", "13.89")

        edge = ET.SubElement(root, "edge")
        edge.set("id", "e_east_out")
        edge.set("from", "n0")
        edge.set("to", "n_east")
        edge.set("numLanes", str(self.num_lanes))
        edge.set("speed", "13.89")

        # West edges
        edge = ET.SubElement(root, "edge")
        edge.set("id", "e_west_in")
        edge.set("from", "n_west")
        edge.set("to", "n0")
        edge.set("numLanes", str(self.num_lanes))
        edge.set("speed", "13.89")

        edge = ET.SubElement(root, "edge")
        edge.set("id", "e_west_out")
        edge.set("from", "n0")
        edge.set("to", "n_west")
        edge.set("numLanes", str(self.num_lanes))
        edge.set("speed", "13.89")

        self._write_xml(root, edges_file)
        print(f"✓ Generated edges file: {edges_file}")
        return edges_file

    def generate_vehicle_types(self):
        """Define Vietnamese vehicle types (same as training)"""
        vtypes_file = os.path.join(self.output_dir, "vtypes.add.xml")

        root = ET.Element("additional")

        # Motorcycle
        vtype = ET.SubElement(root, "vType")
        vtype.set("id", "motorcycle")
        vtype.set("vClass", "motorcycle")
        vtype.set("length", "2.0")
        vtype.set("width", "0.8")
        vtype.set("maxSpeed", "16.67")
        vtype.set("accel", "2.5")
        vtype.set("decel", "4.5")
        vtype.set("color", "yellow")

        # Car
        vtype = ET.SubElement(root, "vType")
        vtype.set("id", "car")
        vtype.set("vClass", "passenger")
        vtype.set("length", "4.5")
        vtype.set("width", "1.8")
        vtype.set("maxSpeed", "19.44")
        vtype.set("accel", "2.0")
        vtype.set("decel", "4.0")
        vtype.set("color", "blue")

        # Bus/Truck
        vtype = ET.SubElement(root, "vType")
        vtype.set("id", "bus_truck")
        vtype.set("vClass", "bus")
        vtype.set("length", "10.0")
        vtype.set("width", "2.5")
        vtype.set("maxSpeed", "13.89")
        vtype.set("accel", "1.0")
        vtype.set("decel", "3.0")
        vtype.set("color", "red")

        self._write_xml(root, vtypes_file)
        print(f"✓ Generated vehicle types file: {vtypes_file}")
        return vtypes_file

    def generate_traffic_light_programs(self):
        """Generate 8-phase traffic light program for single intersection (same as training)"""
        tls_file = os.path.join(self.output_dir, "tls.add.xml")

        root = ET.Element("additional")

        tlLogic = ET.SubElement(root, "tlLogic")
        tlLogic.set("id", "n0")
        tlLogic.set("type", "static")
        tlLogic.set("programID", "custom")
        tlLogic.set("offset", "0")

        # 8-phase program (same structure as training)
        # State indices: 0-3=EW-approach1, 4-7=NS-approach1, 8-11=EW-approach2, 12-15=NS-approach2
        # Each approach: [right, through-lane1, through-lane2, left]

        # Phase 1: East-West through + right (30s)
        phase = ET.SubElement(tlLogic, "phase")
        phase.set("duration", "30")
        phase.set("state", "GGGrrrrrGGGrrrrr")

        # Phase 2: East-West protected left turn (10s)
        phase = ET.SubElement(tlLogic, "phase")
        phase.set("duration", "10")
        phase.set("state", "rrrGrrrrrrrGrrrr")

        # Phase 3: East-West yellow (4s)
        phase = ET.SubElement(tlLogic, "phase")
        phase.set("duration", "4")
        phase.set("state", "yyyyrrrryyyyrrrr")

        # Phase 4: All-red clearance (2s)
        phase = ET.SubElement(tlLogic, "phase")
        phase.set("duration", "2")
        phase.set("state", "rrrrrrrrrrrrrrrr")

        # Phase 5: North-South through + right (30s)
        phase = ET.SubElement(tlLogic, "phase")
        phase.set("duration", "30")
        phase.set("state", "rrrrGGGrrrrrGGGr")

        # Phase 6: North-South protected left turn (10s)
        phase = ET.SubElement(tlLogic, "phase")
        phase.set("duration", "10")
        phase.set("state", "rrrrrrrGrrrrrrrG")

        # Phase 7: North-South yellow (4s)
        phase = ET.SubElement(tlLogic, "phase")
        phase.set("duration", "4")
        phase.set("state", "rrrryyyyrrrryyyy")

        # Phase 8: All-red clearance (2s)
        phase = ET.SubElement(tlLogic, "phase")
        phase.set("duration", "2")
        phase.set("state", "rrrrrrrrrrrrrrrr")

        # Add WAUT
        waut = ET.SubElement(root, "WAUT")
        waut.set("id", "use_custom")
        waut.set("startProg", "custom")
        waut.set("refTime", "0")

        wautJunction = ET.SubElement(waut, "wautJunction")
        wautJunction.set("junctionID", "n0")
        wautJunction.set("procedureOnChange", "0")
        wautJunction.set("wautID", "use_custom")

        self._write_xml(root, tls_file)
        print(f"✓ Generated traffic light programs file: {tls_file}")
        print(f"  - 8-phase program (same as training)")
        return tls_file

    def generate_routes(self):
        """Generate routes with turning movements"""
        routes_file = os.path.join(self.output_dir, "routes.rou.xml")

        root = ET.Element("routes")

        # Include vehicle types
        include = ET.SubElement(root, "include")
        include.set("href", "vtypes.add.xml")

        flow_id = 0

        # Define all possible routes from each direction
        routes = {
            'north': {
                'straight': ['e_north_in', 'e_south_out'],      # North to South
                'left': ['e_north_in', 'e_east_out'],           # North to East
                'right': ['e_north_in', 'e_west_out'],          # North to West
            },
            'south': {
                'straight': ['e_south_in', 'e_north_out'],      # South to North
                'left': ['e_south_in', 'e_west_out'],           # South to West
                'right': ['e_south_in', 'e_east_out'],          # South to East
            },
            'east': {
                'straight': ['e_east_in', 'e_west_out'],        # East to West
                'left': ['e_east_in', 'e_south_out'],           # East to South
                'right': ['e_east_in', 'e_north_out'],          # East to North
            },
            'west': {
                'straight': ['e_west_in', 'e_east_out'],        # West to East
                'left': ['e_west_in', 'e_north_out'],           # West to North
                'right': ['e_west_in', 'e_south_out'],          # West to South
            }
        }

        # Generate flows for each direction
        for direction in ['north', 'south', 'east', 'west']:
            period1_vph = self.flow_patterns_period1[direction]
            period2_vph = self.flow_patterns_period2[direction]

            if period1_vph > 0 or period2_vph > 0:
                flow_id = self._add_flows(
                    root, flow_id, routes[direction],
                    period1_vph, period2_vph
                )

        self._write_xml(root, routes_file)
        print(f"✓ Generated routes file: {routes_file}")
        print(f"  - Total flows created: {flow_id}")
        print(f"  - Route distribution: 70% straight, 15% left, 15% right")
        return routes_file

    def _add_flows(self, root, flow_id, route_edges, period1_vph, period2_vph):
        """
        Add flows with route distribution for each vehicle type

        Args:
            root: XML root element
            flow_id: Starting flow ID
            route_edges: Dict with 'straight', 'left', 'right' edge lists
            period1_vph: Vehicles per hour for period 1 (0-1800s)
            period2_vph: Vehicles per hour for period 2 (1800-3600s)
        """
        # Calculate vehicle type distributions
        for period_num, period_vph in enumerate([period1_vph, period2_vph], 1):
            if period_vph == 0:
                continue

            motorcycle_vph = int(period_vph * self.vehicle_distribution['motorcycle'])
            car_vph = int(period_vph * self.vehicle_distribution['car'])
            bus_truck_vph = int(period_vph * self.vehicle_distribution['bus_truck'])

            # Time period
            begin = "0" if period_num == 1 else "1800"
            end = "1800" if period_num == 1 else "3600"

            # Route probabilities: 70% straight, 15% left, 15% right
            probs = {'straight': 0.7, 'left': 0.15, 'right': 0.15}

            # Add flows for each vehicle type
            for vtype, vph in [('motorcycle', motorcycle_vph), ('car', car_vph), ('bus_truck', bus_truck_vph)]:
                if vph > 0:
                    flow = ET.SubElement(root, "flow")
                    flow.set("id", f"flow_{flow_id}")
                    flow.set("type", vtype)
                    flow.set("begin", begin)
                    flow.set("end", end)
                    flow.set("vehsPerHour", str(vph))
                    flow.set("departLane", "best")
                    flow.set("departSpeed", "max")

                    routeDist = ET.SubElement(flow, "routeDistribution")

                    for route_type, prob in probs.items():
                        route = ET.SubElement(routeDist, "route")
                        route.set("edges", " ".join(route_edges[route_type]))
                        route.set("probability", str(prob))

                    flow_id += 1

        return flow_id

    def generate_sumo_config(self, net_file):
        """Generate SUMO configuration file"""
        config_file = os.path.join(self.output_dir, "simulation.sumocfg")

        root = ET.Element("configuration")

        # Input section
        input_section = ET.SubElement(root, "input")
        net = ET.SubElement(input_section, "net-file")
        net.set("value", os.path.basename(net_file))
        route = ET.SubElement(input_section, "route-files")
        route.set("value", "routes.rou.xml")
        additional = ET.SubElement(input_section, "additional-files")
        additional.set("value", "tls.add.xml")

        # Time section
        time_section = ET.SubElement(root, "time")
        begin = ET.SubElement(time_section, "begin")
        begin.set("value", "0")
        end = ET.SubElement(time_section, "end")
        end.set("value", "3600")

        # Processing section
        proc_section = ET.SubElement(root, "processing")
        time_to_teleport = ET.SubElement(proc_section, "time-to-teleport")
        time_to_teleport.set("value", "-1")

        # Output section
        output_section = ET.SubElement(root, "output")
        tripinfo = ET.SubElement(output_section, "tripinfo-output")
        tripinfo.set("value", "tripinfo.xml")

        # Report section
        report_section = ET.SubElement(root, "report")
        verbose = ET.SubElement(report_section, "verbose")
        verbose.set("value", "true")
        no_warnings = ET.SubElement(report_section, "no-warnings")
        no_warnings.set("value", "false")

        self._write_xml(root, config_file)
        print(f"✓ Generated SUMO config file: {config_file}")
        return config_file

    def build_network(self, nodes_file, edges_file):
        """Build SUMO network from nodes and edges"""
        net_file = os.path.join(self.output_dir, "grid.net.xml")

        cmd = [
            "netconvert",
            "--node-files", nodes_file,
            "--edge-files", edges_file,
            "--output-file", net_file,
            "--no-turnarounds", "true",
            "--junctions.join", "true",
            "--tls.guess", "true",
            "--tls.default-type", "static"
        ]

        print("⚙ Building network with netconvert...")
        try:
            subprocess.run(cmd, check=True, capture_output=True, text=True)
            print(f"✓ Generated network file: {net_file}")
        except subprocess.CalledProcessError as e:
            print(f"✗ Error building network:")
            print(e.stderr)
            raise

        return net_file

    def _write_xml(self, root, filename):
        """Write XML to file with pretty formatting"""
        xml_str = ET.tostring(root, encoding='unicode')
        dom = minidom.parseString(xml_str)
        with open(filename, 'w') as f:
            f.write(dom.toprettyxml(indent="  "))

    def generate(self):
        """Generate complete test scenario"""
        print("=" * 60)
        print(f"Test Scenario {self.scenario_number} Generator")
        print(f"Scenario: {self.scenario_name}")
        print("=" * 60)
        print(f"\nOutput directory: {self.output_dir}")
        print(f"Single intersection test scenario")
        print(f"Difficulty: MEDIUM (65% multiplier)")

        print(f"\nVehicle distribution:")
        print(f"  - Motorcycles: {self.vehicle_distribution['motorcycle']*100:.0f}%")
        print(f"  - Cars: {self.vehicle_distribution['car']*100:.0f}%")
        print(f"  - Buses/Trucks: {self.vehicle_distribution['bus_truck']*100:.0f}%")

        print(f"\nPeriod 1 (0-1800s) Flow Pattern:")
        for direction, flow in self.flow_patterns_period1.items():
            pct = (flow / self.total_flow_p1 * 100) if self.total_flow_p1 > 0 else 0
            print(f"  - {direction.capitalize()}: {flow} vph ({pct:.1f}%)")
        print(f"  - TOTAL: {self.total_flow_p1} vph")

        print(f"\nPeriod 2 (1800-3600s) Flow Pattern:")
        for direction, flow in self.flow_patterns_period2.items():
            pct = (flow / self.total_flow_p2 * 100) if self.total_flow_p2 > 0 else 0
            print(f"  - {direction.capitalize()}: {flow} vph ({pct:.1f}%)")
        print(f"  - TOTAL: {self.total_flow_p2} vph")

        print("\n" + "-" * 60)

        print("\n[1/7] Generating nodes...")
        nodes_file = self.generate_nodes()

        print("\n[2/7] Generating edges...")
        edges_file = self.generate_edges()

        print("\n[3/7] Building network...")
        net_file = self.build_network(nodes_file, edges_file)

        print("\n[4/7] Generating vehicle types...")
        vtypes_file = self.generate_vehicle_types()

        print("\n[5/7] Generating traffic light programs...")
        tls_file = self.generate_traffic_light_programs()

        print("\n[6/7] Generating routes with flows...")
        routes_file = self.generate_routes()

        print("\n[7/7] Generating SUMO configuration...")
        config_file = self.generate_sumo_config(net_file)

        print("\n" + "=" * 60)
        print("✓ Generation complete!")
        print("=" * 60)
        print(f"\nTest Scenario {self.scenario_number}: {self.scenario_name}")
        print(f"  - Single intersection with 4 entry/exit points")
        print(f"  - Asymmetric flow pattern for model testing")
        print(f"  - Same vehicle types as training scenario")
        print(f"  - 8-phase traffic light (same as training)")
        print(f"\nTo run the simulation:")
        print(f"  sumo-gui -c {config_file}")
        print(f"\nOr in command line mode:")
        print(f"  sumo -c {config_file}")
        print("=" * 60)

        return config_file


def main():
    """Generate all 3 test scenarios"""
    print("\n" + "=" * 70)
    print(" SUMO Test Scenario Generator for RL Model Evaluation")
    print("=" * 70)
    print("\nGenerating 3 test scenarios with asymmetric flows...\n")

    scenarios = []

    # Generate Scenario 1: Directional Dominance
    print("\n" + "#" * 70)
    print("# SCENARIO 1: Directional Dominance (Heavy N-S, Light E-W)")
    print("#" * 70)
    gen1 = TestScenarioGenerator(scenario_number=1)
    config1 = gen1.generate()
    scenarios.append((1, gen1.scenario_name, config1))

    # Generate Scenario 2: Time-Varying Pattern
    print("\n" + "#" * 70)
    print("# SCENARIO 2: Time-Varying Pattern (Morning/Evening Rush)")
    print("#" * 70)
    gen2 = TestScenarioGenerator(scenario_number=2)
    config2 = gen2.generate()
    scenarios.append((2, gen2.scenario_name, config2))

    # Generate Scenario 3: Single Dominant Direction
    print("\n" + "#" * 70)
    print("# SCENARIO 3: Single Dominant Direction (80% from West)")
    print("#" * 70)
    gen3 = TestScenarioGenerator(scenario_number=3)
    config3 = gen3.generate()
    scenarios.append((3, gen3.scenario_name, config3))

    # Summary
    print("\n\n" + "=" * 70)
    print(" ALL TEST SCENARIOS GENERATED SUCCESSFULLY!")
    print("=" * 70)
    print("\nScenario Summary:")
    for num, name, config in scenarios:
        print(f"\n  Scenario {num}: {name}")
        print(f"  └─ Config: {config}")

    print("\n" + "=" * 70)
    print(" How to Use These Test Scenarios")
    print("=" * 70)
    print("""
1. Visualize scenarios:
   sumo-gui -c test_scenario_1/simulation.sumocfg
   sumo-gui -c test_scenario_2/simulation.sumocfg
   sumo-gui -c test_scenario_3/simulation.sumocfg

2. Test your trained RL model:
   - Load your trained model
   - Run each scenario with your model controlling traffic lights
   - Compare performance metrics across all 3 scenarios

3. Performance metrics to track:
   - Average waiting time
   - Queue lengths
   - Throughput (vehicles completed)
   - Total delay
   - Emissions (if enabled)

4. Expected model behavior:
   - Scenario 1: Should allocate more green time to N-S direction
   - Scenario 2: Should adapt to changing traffic patterns over time
   - Scenario 3: Should heavily prioritize West entry point

5. Baseline comparison:
   - Run scenarios with fixed-time control (current setup)
   - Compare your RL model's performance against baseline
   - Model should outperform fixed-time in all 3 scenarios
""")
    print("=" * 70)


if __name__ == "__main__":
    main()
