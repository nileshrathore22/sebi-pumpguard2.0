UNIVERSE = [
    ("VEDL", "Vedanta Limited", "Metals and mining"),
    ("ONGC", "Oil and Natural Gas Corporation", "Oil and gas"),
    ("GROWW", "Billionbrains Garage Ventures", "Financial technology"),
    ("BHEL", "Bharat Heavy Electricals Limited", "Capital goods"),
    ("SUZLON", "Suzlon Energy Limited", "Renewable energy equipment"),
    ("TMPV", "Tata Motors Passenger Vehicles", "Automobiles"),
    ("SBIN", "State Bank of India", "Banking"),
    ("ITC", "ITC Limited", "FMCG and diversified"),
    ("ADANIPORTS", "Adani Ports and Special Economic Zone", "Ports and logistics"),
    ("BPCL", "Bharat Petroleum Corporation Limited", "Oil marketing"),
]

# These cases are transcribed from the report and remain unverified until an operator checks
# the order and the price-series reconciliation. They are not used as labels by the detector.
CASES = [
    {"case_id": "darshan-orna-2019", "symbol": "DARSHANORNA", "company": "Darshan Orna Limited",
     "window_start": "2019-01-07", "window_end": "2019-01-31", "order_reference": "QJA/GG/IVD/ID9/22235/2022-23 (19 Dec 2022)", "channel": "Bulk SMS", "evidence_status": "Order reference in supplied report; verify source data", "verified": False},
    {"case_id": "unison-metals-2021", "symbol": "UNISON", "company": "Unison Metals Limited",
     "window_start": "2021-12-06", "window_end": "2021-12-31", "order_reference": "WTM/AS/ISD/ISD-SEC-6/32028/2025-26 (5 Feb 2026)", "channel": "Telegram", "evidence_status": "Order reference in supplied report; verify source data", "verified": False},
    {"case_id": "sharpline-broadcast-2022", "symbol": "SHARPLINE", "company": "Sharpline Broadcast Limited",
     "window_start": "2022-04-12", "window_end": "2022-08-19", "order_reference": "WTM/AN/ISD/ISD-SEC-1/29733/2023-24 (1 Nov 2023)", "channel": "YouTube", "evidence_status": "Insufficient history noted in supplied report", "verified": False},
]
