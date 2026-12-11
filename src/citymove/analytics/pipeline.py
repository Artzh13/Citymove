"""Зведення та обчислення інтервалів руху."""
import pandas as pd

from .frames import NetworkFrames


def add_hour(df: pd.DataFrame, col: str = "start_min") -> pd.DataFrame:
    """Додає колонку 'hour' (година доби 0..23) з урахуванням рейсів після опівночі."""
    if df.empty or col not in df.columns:
        return df.assign(hour=pd.Series(dtype=int))
    return df.assign(hour=(df[col] // 60) % 24)


def trips_by_route_hour(frames: NetworkFrames) -> pd.DataFrame:
    """Зведена таблиця (pivot_table) кількості рейсів за зрізом (transport, route) x hour."""
    if frames.trips.empty:
        return pd.DataFrame()
    return (
        frames.trips.pipe(add_hour)
        .pivot_table(
            index=["transport", "route"],
            columns="hour",
            values="trip_id",
            aggfunc="count",
            fill_value=0,
            observed=False,
        )
    )


def trips_by_weekday_hour(frames: NetworkFrames) -> pd.DataFrame:
    """Зведена таблиця (pivot_table) кількості рейсів за зрізом weekday x hour."""
    if frames.trips.empty or frames.calendar.empty:
        return pd.DataFrame()
    merged = frames.trips.merge(frames.calendar, on="service_id")
    if merged.empty:
        return pd.DataFrame()
    return (
        merged.pipe(add_hour)
        .pivot_table(
            index="weekday",
            columns="hour",
            values="trip_id",
            aggfunc="count",
            fill_value=0,
            observed=False,
        )
    )


def headways(frames: NetworkFrames, service_ids: set[str] | None = None, max_gap: int = 120) -> list[int]:
    """Розраховує інтервали руху (хв) між сусідніми рейсами одного маршруту через pandas groupby + diff."""
    if frames.trips.empty or frames.stop_times.empty:
        return []

    first_stops = frames.stop_times[frames.stop_times["seq"] == 0][["trip_id", "stop_id"]]
    merged = frames.trips.merge(first_stops, on="trip_id")

    if service_ids is not None:
        merged = merged[merged["service_id"].isin(service_ids)]

    if merged.empty:
        return []

    sorted_df = merged.sort_values(["route_id", "stop_id", "start_min"])
    diffs = sorted_df.groupby(["route_id", "stop_id"])["start_min"].diff()

    valid_gaps = diffs[(diffs > 0) & (diffs <= max_gap)].dropna().astype(int).tolist()
    return valid_gaps
