"""Determine a scheduled issue in Beijing time. A late job cannot claim the next slot."""
import os
from datetime import datetime
from common import CST

def slot(now, schedule=""):
    now = now.astimezone(CST)
    m = now.hour * 60 + now.minute
    expected = "am" if 440 <= m < 960 else "pm" if 1190 <= m < 1440 else ""
    if schedule:
        minute, hour = map(int, schedule.split()[:2])
        planned = ((hour+8)%24)*60+minute
        if m < planned or (planned < 960) != (expected == "am"):
            return ""
    return now.strftime("%Y-%m-%d-")+expected if expected else ""

if __name__ == "__main__":
    print(slot(datetime.now(CST), os.getenv("CRON_EXPR", "")))
