import json
import numpy as np
import pandas as pd


# ---------- 1. Simulate the logger feed ----------
def make_feed():
    rs = np.random.RandomState(21)
    start = int(pd.Timestamp("2024-02-01 06:00:00", tz="UTC").timestamp())
    steps = 288                                   # 24 hours, one reading every 5 minutes
    k = np.arange(steps)
    times = start + k * 300

    # Vaccines (2 to 8 C): small brief excursion, a door-open style jump, a monitoring gap
    v1 = 5.0 + 0.4 * np.sin(2 * np.pi * k / 36) + rs.normal(0, 0.15, steps)
    bump = np.concatenate([np.linspace(0, 4.2, 6), np.linspace(4.2, 0, 6)])
    v1[120:132] += bump
    v1[200:202] += 2.5

    # Frozen food (-25 to -15 C): a long, serious warm-up. This logger reports Fahrenheit.
    f2 = -20.0 + 0.3 * np.sin(2 * np.pi * k / 48) + rs.normal(0, 0.3, steps)
    big_bump = np.concatenate([np.linspace(0, 11, 18), np.linspace(11, 0, 18)])
    f2[150:186] += big_bump
    f2_f = f2 * 9 / 5 + 32

    # Fresh produce (0 to 4 C): stays in range
    p3 = 2.0 + 0.3 * np.sin(2 * np.pi * k / 30) + rs.normal(0, 0.2, steps)

    def readings(temps, drop=(), errors=(), dupes=()):
        out = []
        for i in range(steps):
            if i in drop:
                continue
            value = -127.0 if i in errors else round(float(temps[i]), 2)
            out.append({"t": int(times[i]), "temp": value})
            if i in dupes:
                out.append({"t": int(times[i]), "temp": value})
        return out

    feed = {"loggers": [
        {"logger_id": "L-01", "shipment_id": "SHP-V1", "unit": "C",
         "readings": readings(v1, drop=set(range(60, 69)), errors={30, 31}, dupes={100, 101})},
        {"logger_id": "L-02", "shipment_id": "SHP-F2", "unit": "F",
         "readings": readings(f2_f)},
        {"logger_id": "L-03", "shipment_id": "SHP-P3", "unit": "C",
         "readings": readings(p3, errors={200})},
    ]}
    return json.dumps(feed)


feed = json.loads(make_feed())

# ---------- 2. Flatten, convert, clean ----------
df = pd.json_normalize(feed["loggers"], record_path="readings", meta=["logger_id", "shipment_id", "unit"])
received = len(df)

df["time"] = pd.to_datetime(df["t"], unit="s", utc=True)
df["temp_c"] = np.where(df["unit"] == "F", (df["temp"] - 32) * 5 / 9, df["temp"])

df = df.drop_duplicates(subset=["logger_id", "time"])
duplicates = received - len(df)

plausible = df["temp_c"].between(-50, 50)
invalid = (~plausible).sum()
df.loc[~plausible, "temp_c"] = np.nan
df = df.sort_values(["shipment_id", "time"])

print(f"Readings received: {received} | duplicates removed: {duplicates} | impossible values removed: {invalid}")

# ---------- 3. Regular 5-minute grid per shipment ----------
INTERVAL = 5
grid = {}
for sid, g in df.groupby("shipment_id"):
    grid[sid] = g.set_index("time")["temp_c"].resample(f"{INTERVAL}min").mean()

# ---------- 4. Product specifications ----------
spec = pd.DataFrame([
    {"shipment_id": "SHP-V1", "product": "Vaccines", "low": 2.0, "high": 8.0},
    {"shipment_id": "SHP-F2", "product": "Frozen food", "low": -25.0, "high": -15.0},
    {"shipment_id": "SHP-P3", "product": "Fresh produce", "low": 0.0, "high": 4.0},
]).set_index("shipment_id")


# ---------- 5. Tools ----------
def find_runs(mask):
    padded = np.concatenate(([0], mask.astype(int), [0]))
    changes = np.diff(padded)
    starts = np.where(changes == 1)[0]
    ends = np.where(changes == -1)[0]
    return starts, ends


def mean_kinetic_temperature(temps_c):
    delta_h_over_r = 10000.0                      # kelvin (activation energy / gas constant)
    temps_k = temps_c + 273.15
    average = np.mean(np.exp(-delta_h_over_r / temps_k))
    return delta_h_over_r / (-np.log(average)) - 273.15


# ---------- 6. Analyze every shipment ----------
summary = []
excursions = []
events = []

for sid, series in grid.items():
    low = spec.loc[sid, "low"]
    high = spec.loc[sid, "high"]

    temps = series.values
    has_data = ~np.isnan(temps)

    out_of_range = (temps < low) | (temps > high)
    deviation = np.maximum(temps - high, low - temps)

    starts, ends = find_runs(out_of_range)
    excursion_minutes = 0
    worst_beyond = 0.0

    for s0, e0 in zip(starts, ends):
        minutes = (e0 - s0) * INTERVAL
        peak = np.nanmax(deviation[s0:e0])
        excursions.append({"shipment": sid, "start": series.index[s0].strftime("%H:%M"),
                           "minutes": minutes, "peak_beyond_limit_C": round(peak, 1)})
        excursion_minutes += minutes
        worst_beyond = max(worst_beyond, peak)

    gap_starts, gap_ends = find_runs(~has_data)
    gap_lengths = (gap_ends - gap_starts) * INTERVAL
    longest_gap = gap_lengths.max() if len(gap_lengths) > 0 else 0

    rises = np.diff(temps)
    rapid = np.where(rises >= 2.0)[0]
    for r in rapid:
        events.append({"shipment": sid, "time": series.index[r + 1].strftime("%H:%M"),
                       "rise_C": round(rises[r], 1)})

    valid_temps = temps[has_data]
    in_range_pct = ((valid_temps >= low) & (valid_temps <= high)).mean() * 100

    if worst_beyond > 5 or excursion_minutes > 60:
        verdict = "FAIL"
    elif excursion_minutes > 0 or longest_gap > 30:
        verdict = "REVIEW"
    else:
        verdict = "PASS"

    summary.append({
        "shipment": sid, "product": spec.loc[sid, "product"], "range_C": f"{low:g} to {high:g}",
        "mean_C": round(valid_temps.mean(), 2), "MKT_C": round(mean_kinetic_temperature(valid_temps), 2),
        "min_C": round(valid_temps.min(), 1), "max_C": round(valid_temps.max(), 1),
        "in_range_%": round(in_range_pct, 1), "excursion_min": excursion_minutes,
        "worst_beyond_C": round(worst_beyond, 1), "longest_gap_min": longest_gap, "verdict": verdict,
    })

print("\nSHIPMENT SUMMARY")
print(pd.DataFrame(summary).to_string(index=False))

print("\nTEMPERATURE EXCURSIONS")
print(pd.DataFrame(excursions).to_string(index=False))

print("\nRAPID WARMING EVENTS (rise of 2 C or more in one interval)")
print(pd.DataFrame(events).to_string(index=False))

demo = np.array([2.0, 8.0, 14.0])
print(f"\nMKT demo: temperatures {demo.tolist()} -> mean {demo.mean():.1f}, MKT {mean_kinetic_temperature(demo):.2f}")