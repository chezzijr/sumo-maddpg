import pandas as pd
import xml.etree.ElementTree as et
import os


def get_metrics_from_summary(summary_path="./scenario/3x3/vietnamese_traffic_3x3/summary.xml"):
    """
    Get metrics from SUMO summary.xml (preferred - includes ALL vehicles)

    Returns:
        dict with keys: mean_travel_time, completion_rate, arrived, inserted, running
        Returns None if file doesn't exist
    """
    if not os.path.exists(summary_path):
        return None

    try:
        tree = et.parse(summary_path)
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
            'mean_travel_time': mean_travel_time,
            'mean_waiting_time': mean_waiting_time,
            'completion_rate': completion_rate,
            'arrived': arrived,
            'inserted': inserted,
            'running': running
        }
    except Exception as e:
        print(f"Error parsing summary.xml: {e}")
        return None


def get_average_travel_time_old():
    """
    OLD METHOD - Uses tripinfo.xml (BIASED - only completed vehicles)
    Kept for backward compatibility
    """
    xtree = et.parse("./scenario/3x3/vietnamese_traffic_3x3/tripinfo.xml")
    xroot = xtree.getroot()

    rows = []
    for node in xroot:
        travel_time = node.attrib.get("duration")
        rows.append({"travel_time": travel_time})

    columns = ["travel_time"]
    travel_time = pd.DataFrame(rows, columns=columns).astype("float64")
    return travel_time["travel_time"].mean()


def get_average_travel_time():
    """
    Get average travel time with completion rate penalty
    Uses summary.xml (preferred) or falls back to tripinfo.xml

    Returns:
        float: metric that penalizes low completion rates
    """
    # Try summary.xml first (unbiased, includes ALL vehicles)
    summary_metrics = get_metrics_from_summary()

    if summary_metrics:
        # Apply completion rate penalty to discourage gridlock
        # If completion = 100%: penalty_factor = 1.0 (no penalty)
        # If completion = 50%: penalty_factor = 1.5 (50% penalty)
        # If completion = 0%: penalty_factor = 2.0 (100% penalty)
        completion_rate = summary_metrics['completion_rate']
        penalty_factor = 2.0 - completion_rate

        base_metric = summary_metrics['mean_travel_time']
        penalized_metric = base_metric * penalty_factor

        # Print info for debugging
        print(f"  [Metrics] Travel time: {base_metric:.2f}s, "
              f"Completion: {completion_rate*100:.1f}%, "
              f"Penalty factor: {penalty_factor:.2f}x, "
              f"Final metric: {penalized_metric:.2f}")

        return penalized_metric
    else:
        # Fallback to old method (tripinfo.xml - biased)
        print("  [WARNING] summary.xml not found, using tripinfo.xml (biased)")
        return get_average_travel_time_old()
