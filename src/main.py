import os
import sys
import argparse
import time
import numpy as np
import matplotlib.pyplot as plt
import torch

from env import TrafficEnv
from maddpg import MADDPG
from utils import get_average_travel_time


parser = argparse.ArgumentParser()
parser.add_argument("-R", "--render", action="store_true",
                    help= "whether render while training or not")
args = parser.parse_args()

if __name__ == "__main__":

    # Before the start, should check SUMO_HOME is in your environment variables
    if 'SUMO_HOME' in os.environ:
        tools = os.path.join(os.environ['SUMO_HOME'], 'tools')
        sys.path.append(tools)
    else:
        sys.exit("please declare environment variable 'SUMO_HOME'")

    # configuration
    state_dim = 40
    action_dim = 4  # Main phase control: EW through, EW left, NS through, NS left
    n_agents = 9
    n_episode = 100

    # Device configuration: automatically use GPU if available, otherwise CPU
    device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
    print(f"Using device: {device}")
    if device.type == 'cuda':
        print(f"GPU: {torch.cuda.get_device_name(0)}")
        print(f"GPU Memory: {torch.cuda.get_device_properties(0).total_memory / 1e9:.2f} GB")

    # Create an Environment and RL Agent
    # Note: Default batch_size=64. For GPUs with <6GB VRAM (e.g., RTX 3050),
    # you may want to pass batch_size=32 or batch_size=16 to MADDPG constructor
    env = TrafficEnv("gui") if args.render else TrafficEnv()
    agent = MADDPG(n_agents, state_dim, action_dim, device=device)

    # Train your RL agent
    performance_list = []
    training_started = False  # Track when training begins

    for episode in range(n_episode):

        state = env.reset()
        reward_epi = []
        actions = [None for _ in range(n_agents)]
        action_probs = [None for _ in range(n_agents)]
        done = False

        # Episode tracking
        step_count = 0
        episode_start_time = time.time()
        log_interval = 10  # Log every 10 steps

        # Action distribution tracking
        actual_behavior_probs = []  # Stores action probs from select_action (with epsilon-greedy)
        learned_policy_probs = []   # Stores pure policy probs without exploration

        while not done:
            step_count += 1
            # select action according to a given state
            step_actual_probs = []
            step_policy_probs = []
            for i in range(n_agents):
                action, action_prob = agent.select_action(state[i, :], i)
                actions[i] = action
                action_probs[i] = action_prob

                # Track actual behavior (with epsilon-greedy)
                step_actual_probs.append(action_prob)

                # Track learned policy (pure network output, no exploration)
                policy_prob = agent.get_policy_distribution(state[i, :], i)
                step_policy_probs.append(policy_prob)

            # Accumulate distributions for this step (averaged across agents)
            actual_behavior_probs.append(np.mean(step_actual_probs, axis=0))
            learned_policy_probs.append(np.mean(step_policy_probs, axis=0))

            # apply action and get next state and reward
            before_state = state
            state, reward, done = env.step(actions)

            # make a transition and save to replay memory
            transition = [before_state, action_probs, state, reward, done]
            agent.push(transition)

            # train an agent
            if agent.train_start():
                if not training_started:
                    print("\n[Training started - replay buffer ready!]\n")
                    training_started = True
                for i in range(n_agents):
                    agent.train_model(i)
                agent.update_eps()

            # Periodic step logging
            # if step_count % log_interval == 0:
            #     status = "Training" if agent.train_start() else "Exploring"
            #     print(f"[Ep {episode+1}, Step {step_count}] {status}... (eps={agent.eps:.3f})")

            if done:
                break

        env.close()
        average_traveling_time = get_average_travel_time()
        performance_list.append(average_traveling_time)

        # Episode summary
        episode_duration = time.time() - episode_start_time
        print(f"[Episode {episode+1} Complete] Steps: {step_count} | "
              f"Avg Travel Time: {average_traveling_time:.2f} | "
              f"Epsilon: {agent.eps:.3f} | Duration: {episode_duration:.1f}s")

        # Action distribution summary
        if len(actual_behavior_probs) > 0:
            # Compute average distributions across all steps
            avg_actual_dist = np.mean(actual_behavior_probs, axis=0)
            avg_policy_dist = np.mean(learned_policy_probs, axis=0)

            # Compute entropy: H = -Σ(p * log(p))
            # Add small epsilon to avoid log(0)
            eps_entropy = 1e-10
            actual_entropy = -np.sum(avg_actual_dist * np.log(avg_actual_dist + eps_entropy))
            policy_entropy = -np.sum(avg_policy_dist * np.log(avg_policy_dist + eps_entropy))

            print(f"[Action Distribution Summary]")
            print(f"  Actual Behavior (with exploration, eps={agent.eps:.3f}): "
                  f"[{', '.join([f'{p:.3f}' for p in avg_actual_dist])}] | Entropy: {actual_entropy:.3f}")
            print(f"  Learned Policy (pure network):                "
                  f"[{', '.join([f'{p:.3f}' for p in avg_policy_dist])}] | Entropy: {policy_entropy:.3f}")

        # Periodic checkpoint saving
        checkpoint_interval = 10
        if (episode + 1) % checkpoint_interval == 0:
            checkpoint_path = f"results/3x3/checkpoint_ep{episode+1}.th"
            agent.save_model(checkpoint_path)
            print(f"[Checkpoint saved: {checkpoint_path}]\n")

    # Save the model
    agent.save_model("results/3x3/trained_model.th")

    # Plot the performance
    plt.style.use('ggplot')
    plt.figure(figsize=(10.8, 7.2), dpi=120)
    plt.plot(performance_list)
    plt.xlabel('# of Episodes')
    plt.ylabel('Average Traveling Time')
    plt.title('Performance of MADDPG for controlling traffic lights')
    plt.savefig('./results/3x3/performance.png')
