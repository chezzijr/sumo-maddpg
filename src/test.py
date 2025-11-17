#!/usr/bin/env python3
"""
Test Script for Evaluating Trained RL Model on Single-Intersection Scenarios
Compares RL model performance against fixed-time baseline control
"""

import os
import sys
import argparse
import xml.etree.ElementTree as ET
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
from pathlib import Path
import torch
import traci

# Import custom modules
from test_env import SingleIntersectionEnv
from maddpg import MADDPG


class MetricsCollector:
    """Parses and analyzes SUMO output files"""

    @staticmethod
    def parse_summary(summary_path):
        """
        Parse summary.xml and extract metrics (PREFERRED - includes ALL vehicles)

        Args:
            summary_path: Path to summary.xml file

        Returns:
            dict with keys: avg_travel_time, avg_waiting_time, n_vehicles_completed,
                          n_vehicles_incomplete, completion_rate, inserted, arrived, running
            Returns None if file doesn't exist
        """
        if not os.path.exists(summary_path):
            return None

        try:
            tree = ET.parse(summary_path)
            root = tree.getroot()

            # Get the final timestep (last <step> element)
            steps = root.findall('step')
            if not steps:
                return None

            final_step = steps[-1]

            # Extract metrics
            inserted = int(final_step.get('inserted', 0))
            arrived = int(final_step.get('arrived', 0))
            running = int(final_step.get('running', 0))
            mean_travel_time = float(final_step.get('meanTravelTime', 0))
            mean_waiting_time = float(final_step.get('meanWaitingTime', 0))

            # Calculate completion rate
            completion_rate = arrived / inserted if inserted > 0 else 0.0

            return {
                'avg_travel_time': mean_travel_time,
                'avg_waiting_time': mean_waiting_time,
                'n_vehicles_completed': arrived,
                'n_vehicles_incomplete': running,
                'completion_rate': completion_rate,
                'inserted': inserted,
                'arrived': arrived,
                'running': running,
                'all_travel_times': [],  # Summary doesn't have per-vehicle data
                'all_waiting_times': []
            }
        except Exception as e:
            print(f"Error parsing {summary_path}: {e}")
            return None

    @staticmethod
    def parse_tripinfo(tripinfo_path, include_incomplete=True):
        """
        Parse tripinfo.xml and extract metrics (FALLBACK - only completed vehicles)

        Args:
            tripinfo_path: Path to tripinfo.xml file
            include_incomplete: If True, also count vehicles that didn't complete

        Returns:
            dict with keys: avg_travel_time, avg_waiting_time, n_vehicles_completed,
                          n_vehicles_incomplete, completion_rate, all_travel_times, all_waiting_times
        """
        if not os.path.exists(tripinfo_path):
            print(f"Warning: {tripinfo_path} not found")
            return None

        try:
            tree = ET.parse(tripinfo_path)
            root = tree.getroot()

            travel_times = []
            waiting_times = []
            n_completed = 0
            n_incomplete = 0

            # Count completed trips
            for tripinfo in root.findall('tripinfo'):
                duration = float(tripinfo.get('duration', 0))
                waiting_time = float(tripinfo.get('waitingTime', 0))

                travel_times.append(duration)
                waiting_times.append(waiting_time)
                n_completed += 1

            # Count incomplete trips (vehicles that loaded but didn't complete)
            if include_incomplete:
                # SUMO also tracks vehicles that didn't finish
                for vehicle in root.findall('tripinfo'):
                    # Already counted above
                    pass

                # Count vehicles that never completed (stuck in network)
                # These appear as 'vehicleinfo' without tripinfo
                # Note: actual count requires checking SUMO statistics
                # For now, we'll rely on external tracking

            if n_completed == 0:
                print(f"Warning: No completed trips in {tripinfo_path}")
                return {
                    'avg_travel_time': float('inf'),
                    'avg_waiting_time': float('inf'),
                    'n_vehicles_completed': 0,
                    'n_vehicles_incomplete': 0,
                    'completion_rate': 0.0,
                    'all_travel_times': [],
                    'all_waiting_times': []
                }

            return {
                'avg_travel_time': np.mean(travel_times),
                'avg_waiting_time': np.mean(waiting_times),
                'n_vehicles_completed': n_completed,
                'n_vehicles_incomplete': 0,  # Will be set externally
                'completion_rate': 1.0,  # Will be updated externally (biased!)
                'all_travel_times': travel_times,
                'all_waiting_times': waiting_times
            }
        except Exception as e:
            print(f"Error parsing {tripinfo_path}: {e}")
            return None

    @staticmethod
    def parse_metrics(output_dir, prefix=''):
        """
        Parse metrics from output directory, preferring summary.xml over tripinfo.xml

        Args:
            output_dir: Directory containing SUMO output files
            prefix: Optional filename prefix (e.g., 'baseline' for 'summary_baseline.xml')

        Returns:
            dict with metrics, or None if no files found
        """
        # Construct filenames with optional prefix
        if prefix:
            summary_filename = f'summary_{prefix}.xml'
            tripinfo_filename = f'tripinfo_{prefix}.xml'
        else:
            summary_filename = 'summary.xml'
            tripinfo_filename = 'tripinfo.xml'

        # Try summary.xml first (preferred - unbiased)
        summary_path = os.path.join(output_dir, summary_filename)
        metrics = MetricsCollector.parse_summary(summary_path)

        if metrics:
            print(f"  ✓ Using {summary_filename} (includes all {metrics['inserted']} vehicles)")
            return metrics

        # Fallback to tripinfo.xml (biased - only completed vehicles)
        tripinfo_path = os.path.join(output_dir, tripinfo_filename)
        metrics = MetricsCollector.parse_tripinfo(tripinfo_path)

        if metrics:
            print(f"  ⚠ Using {tripinfo_filename} (only {metrics['n_vehicles_completed']} completed vehicles - biased!)")
            return metrics

        print(f"  ✗ No metrics files found in {output_dir}")
        return None


class BaselineTester:
    """Runs baseline fixed-time control tests"""

    def __init__(self, scenario_path):
        """
        Args:
            scenario_path: Path to scenario directory containing simulation.sumocfg
        """
        self.scenario_path = scenario_path
        self.config_path = os.path.join(scenario_path, 'simulation.sumocfg')

    def run(self, output_dir=None):
        """
        Run baseline simulation with fixed-time control

        Args:
            output_dir: Directory to save tripinfo.xml (default: scenario_path)

        Returns:
            dict: Metrics from MetricsCollector
        """
        print(f"\n  Running baseline (fixed-time control)...")

        if output_dir is None:
            output_dir = self.scenario_path

        # Ensure output directory exists
        os.makedirs(output_dir, exist_ok=True)

        # Use absolute paths for output files to avoid SUMO path issues
        tripinfo_path = os.path.abspath(os.path.join(output_dir, 'tripinfo_baseline.xml'))
        summary_path = os.path.abspath(os.path.join(output_dir, 'summary_baseline.xml'))

        # Remove old files if they exist
        if os.path.exists(tripinfo_path):
            os.remove(tripinfo_path)
        if os.path.exists(summary_path):
            os.remove(summary_path)

        # Run SUMO with fixed-time control (no TraCI intervention)
        import subprocess
        from sumolib import checkBinary

        sumo_binary = checkBinary('sumo')  # Headless mode
        sumo_cmd = [
            sumo_binary,
            '-c', self.config_path,
            '--tripinfo-output', tripinfo_path,
            '--summary-output', summary_path,  # Add summary output
            '--no-step-log',
            '-W'
        ]

        try:
            subprocess.run(sumo_cmd, check=True, capture_output=True, timeout=600)
            print(f"  ✓ Baseline simulation completed")
        except subprocess.TimeoutExpired:
            print(f"  ✗ Baseline simulation timed out")
            return None
        except subprocess.CalledProcessError as e:
            print(f"  ✗ Baseline simulation failed: {e}")
            return None

        # Parse metrics (prefers summary.xml if available)
        metrics = MetricsCollector.parse_metrics(output_dir, prefix='baseline')
        return metrics


class ModelTester:
    """Runs RL model tests"""

    def __init__(self, model_path, scenario_path, device=None):
        """
        Args:
            model_path: Path to trained model file (.th)
            scenario_path: Path to scenario directory
            device: torch device (default: auto-detect)
        """
        self.model_path = model_path
        self.scenario_path = scenario_path
        self.config_path = os.path.join(scenario_path, 'simulation.sumocfg')

        # Setup device
        if device is None:
            self.device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
        else:
            self.device = device

        print(f"  Using device: {self.device}")

        # Load model
        self.load_model()

    def load_model(self):
        """Load trained MADDPG model"""
        print(f"  Loading model from {self.model_path}...")

        # Model parameters (must match training)
        state_dim = 40
        action_dim = 4
        n_agents = 9  # Original training used 9 agents

        # Create MADDPG agent
        self.agent = MADDPG(
            n_agents=n_agents,
            obs_dim=state_dim,
            action_dim=action_dim,
            device=self.device
        )

        # Load trained weights
        try:
            self.agent.load_model(self.model_path)
            self.agent.eval()  # Set to evaluation mode (no training)
            print(f"  ✓ Model loaded successfully")
        except Exception as e:
            print(f"  ✗ Error loading model: {e}")
            raise

    def run(self, output_dir=None):
        """
        Run RL model on test scenario

        Args:
            output_dir: Directory to save tripinfo.xml (default: scenario_path)

        Returns:
            dict: Metrics from MetricsCollector
        """
        print(f"\n  Running RL model...")

        if output_dir is None:
            output_dir = self.scenario_path

        # Ensure output directory exists
        os.makedirs(output_dir, exist_ok=True)

        # Use absolute paths for output files to avoid SUMO path issues
        tripinfo_path = os.path.abspath(os.path.join(output_dir, 'tripinfo_model.xml'))
        summary_path = os.path.abspath(os.path.join(output_dir, 'summary_model.xml'))

        # Remove old files if they exist
        if os.path.exists(tripinfo_path):
            os.remove(tripinfo_path)
        if os.path.exists(summary_path):
            os.remove(summary_path)

        # Modify SUMO config to output both tripinfo and summary
        temp_config = self._create_temp_config(tripinfo_path, summary_path)

        try:
            # Create environment
            env = SingleIntersectionEnv(temp_config, mode='binary')

            # Run episode with model control
            state = env.reset()
            done = False
            step_count = 0
            action_history = []

            while not done:
                # Get action from model
                # Use ensemble of all 9 agents to get balanced policy
                with torch.no_grad():
                    state_tensor = torch.FloatTensor(state).unsqueeze(0).to(self.device)

                    # Average action probabilities from all 9 agents
                    ensemble_probs = torch.zeros(1, 4).to(self.device)
                    for agent_idx in range(9):
                        agent_probs = self.agent.actors[agent_idx](state_tensor)
                        ensemble_probs += agent_probs
                    ensemble_probs /= 9  # Average

                    action = torch.argmax(ensemble_probs, dim=-1).item()

                action_history.append(action)

                # Execute action
                state, reward, done = env.step(action)
                step_count += 1

                # Safety timeout
                if step_count > 720:  # 720 steps * 5s = 3600s
                    print(f"  ⚠ Model run reached step limit")
                    break

            # Get final simulation time and vehicle statistics before closing
            final_sim_time = env.time
            vehicle_stats = env.get_vehicle_stats()

            env.close()
            print(f"  ✓ Model simulation completed ({step_count} steps, {final_sim_time}s sim time)")

            if vehicle_stats:
                n_total = vehicle_stats['arrived'] + vehicle_stats['running']
                completion_rate = (vehicle_stats['arrived'] / n_total * 100) if n_total > 0 else 0
                print(f"  Vehicles: {vehicle_stats['arrived']} completed, {vehicle_stats['running']} incomplete")
                print(f"  Completion rate: {completion_rate:.1f}%")

            # Print action distribution for debugging
            if len(action_history) > 0:
                action_counts = {i: action_history.count(i) for i in range(4)}
                print(f"  Debug - Action distribution:")
                print(f"    Action 0 (EW through): {action_counts.get(0, 0)} times ({action_counts.get(0, 0)/len(action_history)*100:.1f}%)")
                print(f"    Action 1 (EW left):    {action_counts.get(1, 0)} times ({action_counts.get(1, 0)/len(action_history)*100:.1f}%)")
                print(f"    Action 2 (NS through): {action_counts.get(2, 0)} times ({action_counts.get(2, 0)/len(action_history)*100:.1f}%)")
                print(f"    Action 3 (NS left):    {action_counts.get(3, 0)} times ({action_counts.get(3, 0)/len(action_history)*100:.1f}%)")

            # Check if simulation ended early
            if final_sim_time < 3600:
                print(f"  ⚠ WARNING: Simulation ended early at {final_sim_time}s (expected 3600s)")
                print(f"     This suggests vehicles couldn't enter/complete trips")

            # Clean up temp config
            if os.path.exists(temp_config):
                os.remove(temp_config)

        except Exception as e:
            print(f"  ✗ Model simulation failed: {e}")
            # Make sure to close TraCI
            try:
                traci.close()
            except:
                pass
            return None

        # Parse metrics (prefers summary.xml if available)
        metrics = MetricsCollector.parse_metrics(output_dir, prefix='model')
        return metrics

    def _create_temp_config(self, tripinfo_output_path, summary_output_path):
        """
        Create temporary SUMO config with output files specified

        Args:
            tripinfo_output_path: Path where tripinfo.xml should be saved
            summary_output_path: Path where summary.xml should be saved

        Returns:
            str: Path to temporary config file
        """
        temp_config_path = os.path.join(self.scenario_path, 'temp_simulation.sumocfg')

        # Parse original config
        tree = ET.parse(self.config_path)
        root = tree.getroot()

        # Find or create output section
        output_section = root.find('output')
        if output_section is None:
            output_section = ET.SubElement(root, 'output')

        # Add/update tripinfo-output
        tripinfo_elem = output_section.find('tripinfo-output')
        if tripinfo_elem is None:
            tripinfo_elem = ET.SubElement(output_section, 'tripinfo-output')
        tripinfo_elem.set('value', tripinfo_output_path)

        # Add/update summary-output
        summary_elem = output_section.find('summary-output')
        if summary_elem is None:
            summary_elem = ET.SubElement(output_section, 'summary-output')
        summary_elem.set('value', summary_output_path)

        # Write temp config
        tree.write(temp_config_path)
        return temp_config_path


class ResultsComparator:
    """Compares and visualizes test results"""

    def __init__(self, output_dir='test_results'):
        """
        Args:
            output_dir: Directory to save results
        """
        self.output_dir = output_dir
        os.makedirs(output_dir, exist_ok=True)

        self.results = []

    def add_result(self, scenario_name, baseline_metrics, model_metrics):
        """
        Add comparison result for a scenario

        Args:
            scenario_name: Name of the scenario
            baseline_metrics: Metrics dict from baseline run
            model_metrics: Metrics dict from model run
        """
        self.results.append({
            'scenario': scenario_name,
            'baseline': baseline_metrics,
            'model': model_metrics
        })

    def print_summary(self):
        """Print comparison summary to console"""
        print("\n" + "=" * 80)
        print(" TEST RESULTS SUMMARY")
        print("=" * 80)

        for result in self.results:
            scenario = result['scenario']
            baseline = result['baseline']
            model = result['model']

            print(f"\n{scenario}")
            print("-" * 80)

            if baseline is None or model is None:
                print("  ✗ Test failed - incomplete data")
                continue

            # Travel time comparison
            baseline_tt = baseline['avg_travel_time']
            model_tt = model['avg_travel_time']
            tt_improvement = ((baseline_tt - model_tt) / baseline_tt * 100) if baseline_tt > 0 else 0

            # Waiting time comparison
            baseline_wt = baseline['avg_waiting_time']
            model_wt = model['avg_waiting_time']
            wt_improvement = ((baseline_wt - model_wt) / baseline_wt * 100) if baseline_wt > 0 else 0

            # Completion rate
            baseline_cr = baseline.get('completion_rate', 1.0) * 100
            model_cr = model.get('completion_rate', 1.0) * 100

            print(f"\n  Baseline (Fixed-Time):")
            print(f"    - Avg Travel Time:    {baseline_tt:.2f} seconds")
            print(f"    - Avg Waiting Time:   {baseline_wt:.2f} seconds")
            print(f"    - Vehicles Completed: {baseline['n_vehicles_completed']}")
            print(f"    - Vehicles Incomplete: {baseline.get('n_vehicles_incomplete', 0)}")
            print(f"    - Completion Rate:    {baseline_cr:.1f}%")

            print(f"\n  RL Model:")
            print(f"    - Avg Travel Time:    {model_tt:.2f} seconds")
            print(f"    - Avg Waiting Time:   {model_wt:.2f} seconds")
            print(f"    - Vehicles Completed: {model['n_vehicles_completed']}")
            print(f"    - Vehicles Incomplete: {model.get('n_vehicles_incomplete', 0)}")
            print(f"    - Completion Rate:    {model_cr:.1f}%")

            print(f"\n  Improvement:")
            print(f"    - Travel Time:  {tt_improvement:+.2f}% ", end="")
            print(f"({'✓ Better' if tt_improvement > 0 else '✗ Worse'})")
            print(f"    - Waiting Time: {wt_improvement:+.2f}% ", end="")
            print(f"({'✓ Better' if wt_improvement > 0 else '✗ Worse'})")
            print(f"    - Completion:   {(model_cr - baseline_cr):+.1f}% points ", end="")
            print(f"({'✓ Better' if model_cr >= baseline_cr else '✗ Worse'})")

        print("\n" + "=" * 80)

    def save_csv(self):
        """Save detailed results to CSV files"""
        summary_data = []

        for result in self.results:
            scenario = result['scenario']
            baseline = result['baseline']
            model = result['model']

            if baseline is None or model is None:
                continue

            baseline_tt = baseline['avg_travel_time']
            model_tt = model['avg_travel_time']
            tt_improvement = ((baseline_tt - model_tt) / baseline_tt * 100) if baseline_tt > 0 else 0

            baseline_wt = baseline['avg_waiting_time']
            model_wt = model['avg_waiting_time']
            wt_improvement = ((baseline_wt - model_wt) / baseline_wt * 100) if baseline_wt > 0 else 0

            baseline_cr = baseline.get('completion_rate', 1.0) * 100
            model_cr = model.get('completion_rate', 1.0) * 100

            summary_data.append({
                'Scenario': scenario,
                'Baseline_Avg_Travel_Time': baseline_tt,
                'Model_Avg_Travel_Time': model_tt,
                'Travel_Time_Improvement_%': tt_improvement,
                'Baseline_Avg_Waiting_Time': baseline_wt,
                'Model_Avg_Waiting_Time': model_wt,
                'Waiting_Time_Improvement_%': wt_improvement,
                'Baseline_Vehicles_Completed': baseline['n_vehicles_completed'],
                'Model_Vehicles_Completed': model['n_vehicles_completed'],
                'Baseline_Vehicles_Incomplete': baseline.get('n_vehicles_incomplete', 0),
                'Model_Vehicles_Incomplete': model.get('n_vehicles_incomplete', 0),
                'Baseline_Completion_Rate_%': baseline_cr,
                'Model_Completion_Rate_%': model_cr
            })

        # Save summary
        summary_df = pd.DataFrame(summary_data)
        summary_path = os.path.join(self.output_dir, 'summary_comparison.csv')
        summary_df.to_csv(summary_path, index=False)
        print(f"\n✓ Saved summary to {summary_path}")

    def plot_results(self):
        """Generate comparison plots"""
        if len(self.results) == 0:
            print("No results to plot")
            return

        scenarios = []
        baseline_tt = []
        model_tt = []
        baseline_wt = []
        model_wt = []

        for result in self.results:
            if result['baseline'] is None or result['model'] is None:
                continue

            scenarios.append(result['scenario'])
            baseline_tt.append(result['baseline']['avg_travel_time'])
            model_tt.append(result['model']['avg_travel_time'])
            baseline_wt.append(result['baseline']['avg_waiting_time'])
            model_wt.append(result['model']['avg_waiting_time'])

        # Plot 1: Travel Time Comparison
        fig, ax = plt.subplots(figsize=(10, 6))
        x = np.arange(len(scenarios))
        width = 0.35

        ax.bar(x - width/2, baseline_tt, width, label='Baseline (Fixed-Time)', color='#FF6B6B')
        ax.bar(x + width/2, model_tt, width, label='RL Model', color='#4ECDC4')

        ax.set_xlabel('Scenario', fontsize=12)
        ax.set_ylabel('Average Travel Time (seconds)', fontsize=12)
        ax.set_title('Travel Time Comparison', fontsize=14, fontweight='bold')
        ax.set_xticks(x)
        ax.set_xticklabels(scenarios, rotation=15, ha='right')
        ax.legend()
        ax.grid(axis='y', alpha=0.3)

        plt.tight_layout()
        travel_time_path = os.path.join(self.output_dir, 'comparison_travel_time.png')
        plt.savefig(travel_time_path, dpi=150)
        print(f"✓ Saved travel time plot to {travel_time_path}")
        plt.close()

        # Plot 2: Waiting Time Comparison
        fig, ax = plt.subplots(figsize=(10, 6))

        ax.bar(x - width/2, baseline_wt, width, label='Baseline (Fixed-Time)', color='#FF6B6B')
        ax.bar(x + width/2, model_wt, width, label='RL Model', color='#4ECDC4')

        ax.set_xlabel('Scenario', fontsize=12)
        ax.set_ylabel('Average Waiting Time (seconds)', fontsize=12)
        ax.set_title('Waiting Time Comparison', fontsize=14, fontweight='bold')
        ax.set_xticks(x)
        ax.set_xticklabels(scenarios, rotation=15, ha='right')
        ax.legend()
        ax.grid(axis='y', alpha=0.3)

        plt.tight_layout()
        waiting_time_path = os.path.join(self.output_dir, 'comparison_waiting_time.png')
        plt.savefig(waiting_time_path, dpi=150)
        print(f"✓ Saved waiting time plot to {waiting_time_path}")
        plt.close()

        # Plot 3: Improvement Percentages
        improvements_tt = []
        improvements_wt = []

        for i in range(len(scenarios)):
            tt_imp = ((baseline_tt[i] - model_tt[i]) / baseline_tt[i] * 100) if baseline_tt[i] > 0 else 0
            wt_imp = ((baseline_wt[i] - model_wt[i]) / baseline_wt[i] * 100) if baseline_wt[i] > 0 else 0
            improvements_tt.append(tt_imp)
            improvements_wt.append(wt_imp)

        fig, ax = plt.subplots(figsize=(10, 6))

        ax.bar(x - width/2, improvements_tt, width, label='Travel Time', color='#95E1D3')
        ax.bar(x + width/2, improvements_wt, width, label='Waiting Time', color='#F38181')

        ax.axhline(y=0, color='black', linestyle='-', linewidth=0.5)
        ax.set_xlabel('Scenario', fontsize=12)
        ax.set_ylabel('Improvement (%)', fontsize=12)
        ax.set_title('RL Model Performance Improvement over Baseline', fontsize=14, fontweight='bold')
        ax.set_xticks(x)
        ax.set_xticklabels(scenarios, rotation=15, ha='right')
        ax.legend()
        ax.grid(axis='y', alpha=0.3)

        plt.tight_layout()
        improvement_path = os.path.join(self.output_dir, 'improvement_percentages.png')
        plt.savefig(improvement_path, dpi=150)
        print(f"✓ Saved improvement plot to {improvement_path}")
        plt.close()


def main():
    parser = argparse.ArgumentParser(description='Test trained RL model on single-intersection scenarios')
    parser.add_argument('--model', type=str, default='results/3x3/trained_model.th',
                        help='Path to trained model file')
    parser.add_argument('--scenario', type=int, choices=[1, 2, 3], default=None,
                        help='Test specific scenario only (1, 2, or 3)')
    parser.add_argument('--output', type=str, default='test_results',
                        help='Output directory for results')

    args = parser.parse_args()

    print("\n" + "=" * 80)
    print(" RL MODEL TESTING ON SINGLE-INTERSECTION SCENARIOS")
    print("=" * 80)

    # Check if model exists
    if not os.path.exists(args.model):
        print(f"\n✗ Error: Model file not found: {args.model}")
        sys.exit(1)

    # Determine which scenarios to test
    if args.scenario is not None:
        scenarios = [args.scenario]
    else:
        scenarios = [1, 2, 3]

    # Initialize comparator
    comparator = ResultsComparator(output_dir=args.output)

    # Test each scenario
    for scenario_num in scenarios:
        scenario_name = f"Scenario {scenario_num}"
        scenario_path = f"scenario/3x3/test_scenario_{scenario_num}"

        # Scenario descriptions
        descriptions = {
            1: "Directional Dominance (Heavy N-S)",
            2: "Time-Varying (Morning/Evening Rush)",
            3: "Single Dominant Direction (80% West)"
        }

        print(f"\n" + "=" * 80)
        print(f" {scenario_name}: {descriptions[scenario_num]}")
        print("=" * 80)

        if not os.path.exists(scenario_path):
            print(f"✗ Scenario directory not found: {scenario_path}")
            continue

        # Run baseline
        baseline_tester = BaselineTester(scenario_path)
        baseline_metrics = baseline_tester.run(output_dir=args.output)

        # Run model
        model_tester = ModelTester(args.model, scenario_path)
        model_metrics = model_tester.run(output_dir=args.output)

        # Add to comparator
        comparator.add_result(f"{scenario_name}\n{descriptions[scenario_num]}", baseline_metrics, model_metrics)

    # Generate outputs
    comparator.print_summary()
    comparator.save_csv()
    comparator.plot_results()

    print(f"\n✓ All results saved to {args.output}/")
    print("=" * 80 + "\n")


if __name__ == "__main__":
    main()
