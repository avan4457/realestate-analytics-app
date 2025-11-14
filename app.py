from flask import Flask, request, jsonify, render_template
import requests
import pandas as pd
from datetime import datetime
import os
import math
import logging

# --- Setup logging ---
os.makedirs("logs", exist_ok=True)
logging.basicConfig(filename='logs/app.log', level=logging.INFO,
                    format='%(asctime)s %(levelname)s: %(message)s')

# --- Flask app ---
app = Flask(__name__, static_folder="static", template_folder="templates")

# --- Helper functions ---
def clean_data(obj):
	"""Recursively clean dict/list, convert NaN/NA to None and unwrap numpy/pandas scalars."""
	if isinstance(obj, dict):
		return {k: clean_data(v) for k, v in obj.items()}
	if isinstance(obj, list):
		return [clean_data(i) for i in obj]
	try:
		# use pandas isna which handles numpy, pandas and python NaN/None/NaT
		if pd.isna(obj):
			return None
	except Exception:
		pass
	# unwrap scalar-like objects (numpy/pandas scalars expose .item())
	if hasattr(obj, "item") and not isinstance(obj, (str, bytes, bytearray)):
		try:
			return clean_data(obj.item())
		except Exception:
			pass
	return obj

# new helper to make objects JSON serialisable (replace NaN, unwrap scalars)
def make_json_safe(obj):
	"""Recursively replace NaN/NaT with None and unwrap numpy/pandas scalars into Python primitives."""
	if isinstance(obj, dict):
		return {k: make_json_safe(v) for k, v in obj.items()}
	if isinstance(obj, list):
		return [make_json_safe(i) for i in obj]
	try:
		if pd.isna(obj):
			return None
	except Exception:
		pass
	# unwrap scalar-like objects
	if hasattr(obj, "item") and not isinstance(obj, (str, bytes, bytearray)):
		try:
			return make_json_safe(obj.item())
		except Exception:
			pass
	# keep native simple types
	if isinstance(obj, (str, bool, type(None))):
		return obj
	# convert numeric numpy scalars that survived to native python
	try:
		if float(obj) == obj and not isinstance(obj, str):
			# float/int conversion may raise for non-numeric; use cautiously
			if float(obj).is_integer():
				return int(obj)
			return float(obj)
	except Exception:
		pass
	# fallback: return as-is (should be safe now)
	return obj

def to_float(x):
    """Safely parse numeric values from strings."""
    try:
        if x is None: return None
        s = str(x).replace(",", "").strip()
        s = "".join(ch for ch in s if (ch.isdigit() or ch in ".-"))
        return float(s) if s else None
    except:
        return None

def analyse_properties(results):
    """Compute stats and structure analysis for front-end."""
    rows = []
    for r in results:
        price = to_float(r.get("price"))
        addr = r.get("address", {})
        attrs = r.get("attributes", {}) or {}
        lat = r.get("coordinates", {}).get("latitude")
        lon = r.get("coordinates", {}).get("longitude")
        bedrooms = to_float(attrs.get("bedrooms"))
        bathrooms = to_float(attrs.get("bathrooms"))
        land_size = to_float(attrs.get("land_size"))
        listing_date = r.get("listing_date")
        rows.append({
            "area_name": r.get("area_name") or f"{addr.get('street','')}, {addr.get('sal','')}",
            "suburb": addr.get("sal"),
            "street": addr.get("street"),
            "price": price,
            "bedrooms": bedrooms,
            "bathrooms": bathrooms,
            "land_size": land_size,
            "lat": lat,
            "lon": lon,
            "listing_date": listing_date,
            "property_type": r.get("property_type")
        })

    df = pd.DataFrame(rows)
    if df.empty or df['price'].dropna().empty:
        return {"error": "No valid property price data."}

    overall_avg = round(df['price'].mean(), 2)
    overall_median = round(df['price'].median(), 2)
    min_price = int(df['price'].min())
    max_price = int(df['price'].max())
    count = int(df.shape[0])
    avg_by_suburb = df.groupby('suburb')['price'].mean().round(2).to_dict()
    bed_counts = df.groupby('bedrooms').size().to_dict()
    bins = [0, 500000, 800000, 1000000, 1250000, 1500000, 2000000, 99999999]
    labels = ["<500k","500k-800k","800k-1M","1M-1.25M","1.25M-1.5M","1.5M-2M",">2M"]
    df['price_bucket'] = pd.cut(df['price'], bins=bins, labels=labels)
    bucket_counts = df['price_bucket'].value_counts().reindex(labels, fill_value=0).to_dict()
    top = df.sort_values('price', ascending=False).head(1).to_dict(orient='records')
    bottom = df.sort_values('price', ascending=True).head(1).to_dict(orient='records')

    # Insight text
    suburb_sorted = sorted(avg_by_suburb.items(), key=lambda x: x[1], reverse=True)
    insight = ""
    if len(suburb_sorted) == 1:
        s, v = suburb_sorted[0]
        insight = f"{s} average listing price is ${v:,.0f}."
    elif len(suburb_sorted) >= 2:
        high_s, high_v = suburb_sorted[0]
        low_s, low_v = suburb_sorted[-1]
        insight = f"{high_s} has the highest average (${high_v:,.0f}) and {low_s} the lowest (${low_v:,.0f}). Overall average across {count} listings is ${overall_avg:,.0f}."

    geo = df[['area_name','lat','lon','price','bedrooms']].dropna(subset=['lat','lon']).to_dict(orient='records')

    return {
        "count": count,
        "overall_avg": overall_avg,
        "overall_median": overall_median,
        "min_price": min_price,
        "max_price": max_price,
        "avg_by_suburb": avg_by_suburb,
        "bedroom_distribution": {str(int(k)) if pd.notnull(k) else "Unknown": int(v) for k,v in bed_counts.items()},
        "price_buckets": bucket_counts,
        "top_property": top[0] if top else None,
        "bottom_property": bottom[0] if bottom else None,
        "insight": insight,
        "geo": geo,
        "raw_count": len(results)
    }

# --- Routes ---
@app.route('/')
def index():
    return render_template('index.html')

@app.route('/api/properties', methods=['GET'])
def get_properties():
	suburb = request.args.get('suburb', '').strip()
	if not suburb:
		return jsonify({"error": "Suburb query parameter required"}), 400

	url = "https://www.microburbs.com.au/report_generator/api/suburb/properties"
	headers = {
		"Authorization": request.headers.get("Authorization", "Bearer test"),
		"Content-Type": "application/json"
	}
	params = {"suburb": suburb}

	try:
		resp = requests.get(url, params=params, headers=headers, timeout=8)
		resp.raise_for_status()
		data = resp.json()
	except Exception as e:
		logging.error(f"Failed to fetch Microburbs API for '{suburb}': {e}")

	# results = clean_data(data.get("results") if isinstance(data, dict) 
	raw_results = data.get("results") if isinstance(data, dict) else []
	results = clean_data(raw_results)
	analysis = analyse_properties(results)

	# ensure JSON-safe output (convert NaN/numpy scalars to None/primitives)
	safe_results = make_json_safe(results)
	safe_analysis = make_json_safe(analysis)
	return jsonify({"results": safe_results, "analysis": safe_analysis})

@app.route('/api/insight', methods=['POST'])
def insight_route():
	payload = request.get_json(force=True, silent=True) or {}
	# results = clean_data(payload.get("results") or payload.get("properties")
	raw_results = payload.get("results") or payload.get("properties")
	results = clean_data(raw_results)
	analysis = analyse_properties(results)
	# make safe
	safe_analysis = make_json_safe(analysis)
	return jsonify({"analysis": safe_analysis})

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5001)
