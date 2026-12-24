import calendar
import json
import os
from datetime import datetime, timedelta, timezone
import urllib.parse
import urllib.request

API_KEY = os.environ.get("SERPAPI_KEY")
if not API_KEY:
    raise ValueError("Missing SERPAPI_KEY environment variable")


def load_config():
    with open("config.json", "r", encoding="utf-8") as f:
        return json.load(f)


def generate_month_pairs(month_str, stay_nights, step_days):
    year, month = map(int, month_str.split("-"))
    _, num_days = calendar.monthrange(year, month)
    riyadh_tz = timezone(timedelta(hours=3))
    today = datetime.now(riyadh_tz).date()

    pairs = []
    for day in range(1, num_days + 1, max(1, int(step_days))):
        dep_date = datetime(year, month, day).date()
        if dep_date <= today:
            continue
        ret_date = dep_date + timedelta(days=int(stay_nights))
        pairs.append((dep_date.isoformat(), ret_date.isoformat()))
    return pairs


def fetch_lowest_fare(origin, dest, dep_date, ret_date, max_stops):
    # SerpApi stops: 0 = أي عدد، 1 = مباشر فقط، 2 = حتى توقف واحد
    stops_param = "1" if int(max_stops) == 0 else ("2" if int(max_stops) == 1 else "0")

    params = {
        "engine": "google_flights",
        "departure_id": origin,
        "arrival_id": dest,
        "outbound_date": dep_date,
        "return_date": ret_date,
        "currency": "SAR",
        "hl": "ar",
        "stops": stops_param,
        "adults": "1",
        "api_key": API_KEY,
    }
    url = "https://serpapi.com/search.json?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(url, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    flights = data.get("best_flights") or data.get("other_flights") or []
    if not flights:
        return None

    valid_flights = [f for f in flights if isinstance(f.get("price"), (int, float))]
    if not valid_flights:
        return None

    best = min(valid_flights, key=lambda f: f["price"])
    legs = best.get("flights") or [{}]
    carrier = legs[0].get("airline", "غير محدد")
    stops = max(0, len(legs) - 1)

    return {
        "outbound_date": dep_date,
        "return_date": ret_date,
        "price_sar": int(best["price"]),
        "carrier": carrier,
        "stops": stops,
    }


def main():
    cfg = load_config()
    origin = cfg["origin"]
    month_str = cfg["month"]
    stay_nights = cfg["stay_nights"]
    target_sar = cfg["target_sar"]
    max_stops = cfg["max_stops"]
    step_days = cfg.get("scan_step_days", 3)

    date_pairs = generate_month_pairs(month_str, stay_nights, step_days)
    riyadh_tz = timezone(timedelta(hours=3))
    now_str = datetime.now(riyadh_tz).strftime("%Y-%m-%d %I:%M %p بتوقيت الرياض")

    output = {
        "updated_at": now_str,
        "origin": origin,
        "month": month_str,
        "stay_nights": stay_nights,
        "target_sar": target_sar,
        "max_stops": max_stops,
        "currency": "SAR",
        "routes": {},
    }

    for dest_cfg in cfg["destinations"]:
        code = dest_cfg["code"]
        route_id = f"{origin}-{code}"
        days_map = {}
        best_overall = None

        for dep, ret in date_pairs:
            try:
                res = fetch_lowest_fare(origin, code, dep, ret, max_stops)
                if res:
                    days_map[dep] = res
                    if best_overall is None or res["price_sar"] < best_overall["price_sar"]:
                        best_overall = res
            except Exception as e:
                print(f"Error fetching {route_id} {dep}: {e}")

        output["routes"][route_id] = {
            "code": code,
            "label": dest_cfg["label"],
            "priority": dest_cfg.get("priority", 99),
            "best": best_overall,
            "days": days_map,
        }

    with open("fares.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)
    print(f"Updated fares.json for {month_str} successfully.")


if __name__ == "__main__":
    main()
