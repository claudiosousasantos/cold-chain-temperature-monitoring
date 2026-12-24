# Cold Chain Temperature Monitoring

A Python script that checks temperature logger data from refrigerated shipments against each product's allowed range, and gives every shipment a verdict: PASS, REVIEW, or FAIL.

## How it works
1. **Simulate a logger feed:** 24 hours of readings every 5 minutes from three loggers, with deliberate problems: duplicate readings, sensor error codes (-127), missing readings, a logger that reports Fahrenheit, a brief warm-up, and a long warm-up
2. **Flatten and clean:** the nested JSON becomes one table, Unix timestamps become UTC datetimes, Fahrenheit is converted to Celsius, duplicates are removed, and impossible values (outside -50 to 50 °C) are treated as missing
3. **Put each shipment on a regular 5-minute grid,** so missing readings show up as gaps
4. **Compare with each product's specification:** vaccines 2 to 8 °C, frozen food -25 to -15 °C, fresh produce 0 to 4 °C
5. **Find excursions** (runs of readings outside the range), with their start time, duration, and how far beyond the limit they went
6. **Find monitoring gaps** (the longest one per shipment), **rapid warming events** (a rise of 2 °C or more in one interval), and the percentage of time in range
7. **Calculate mean kinetic temperature (MKT):** an average that gives more weight to warm readings, because heat damages products faster than cold helps them
8. **Give a verdict:** FAIL if an excursion went more than 5 °C beyond the limit or the total excursion time is over 60 minutes, REVIEW if there was any excursion or a gap longer than 30 minutes, otherwise PASS

## Example results (sample data)

857 readings received, 2 duplicates removed, 3 impossible values removed.

| Shipment | Product | Range | Mean | MKT | Min to max | In range | Excursion | Worst beyond limit | Longest gap | Verdict |
|----------|---------|-------|------|-----|------------|----------|-----------|--------------------|-------------|---------|
| SHP-F2 | Frozen food | -25 to -15 | -19.31 | -18.81 | -20.9 to -9.1 | 92.7% | 105 min | 5.9 °C | 0 min | **FAIL** |
| SHP-P3 | Fresh produce | 0 to 4 | 2.00 | 2.00 | 1.1 to 2.8 | 100% | 0 min | 0 °C | 5 min | **PASS** |
| SHP-V1 | Vaccines | 2 to 8 | 5.12 | 5.15 | 4.3 to 9.2 | 98.6% | 20 min | 1.2 °C | 45 min | **REVIEW** |

- **Excursions:** frozen food from 19:05 for 105 minutes (5.9 °C beyond the limit), and vaccines from 16:20 for 20 minutes (1.2 °C beyond)
- **Rapid warming:** vaccines at 22:40, a rise of 2.8 °C in one interval. It stayed within range, but it looks like a door being opened
- **Averages can hide a failed shipment.** The frozen food's mean (-19.3 °C) and MKT (-18.8 °C) are both inside the allowed range, yet it spent 105 minutes warmer than -15 °C and reached -9.1 °C
- **MKT demo:** temperatures of 2, 8, and 14 °C have a mean of 8.0 °C but an MKT of 9.37 °C

All times are UTC.

## How to run
```bash
python cold_chain_monitoring.py
```
The script generates its own data, so no input files are needed.

## What I learned
- Flattening nested JSON with `pd.json_normalize(record_path=..., meta=...)`
- Converting Unix timestamps to UTC datetimes, and converting units with `np.where`
- Removing sensor error codes and impossible values
- Putting irregular readings on a regular grid with `resample().mean()`, so gaps become visible
- Finding the start and end of each excursion with the padded `diff` trick
- Why an average isn't enough: duration and size of an excursion matter
- How mean kinetic temperature weights warm readings more heavily
- Turning thresholds into a simple rule-based verdict

## Limitations
- **Simulated data and illustrative thresholds.** The limits of 5 °C, 60 minutes, and 30 minutes are examples, not regulatory rules. Real limits come from product stability data and regulations, and this script isn't for compliance decisions.
- Missing readings are treated as unknown, not as out of range, so an excursion that falls inside a gap is shortened or invisible.
- Each shipment's grid ends at its logger's last reading, so a logger that stops early isn't seen as a gap.
- The plausibility limits (-50 to 50 °C) would discard readings from ultra-cold products.
- Readings that fall in the same 5-minute bin are averaged, which can smooth out a short spike.
- MKT assumes a typical activation energy and models chemical breakdown, not thawing.

## Dependencies
Requires NumPy and pandas:
```bash
pip install numpy pandas
```
