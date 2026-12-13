import pandas as pd

def update_occupancy(occupancy):

    df = pd.DataFrame({
        "occupancy": [occupancy]
    })

    df.to_csv(
        "data/analytics/occupancy.csv",
        index=False
    )


def update_queue(
    queue_size,
    avg_wait
):

    df = pd.DataFrame({
        "queue_size": [queue_size],
        "avg_wait": [avg_wait]
    })

    df.to_csv(
        "data/analytics/queue.csv",
        index=False
    )