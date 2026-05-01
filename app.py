"""
Business Lead Generator — Flask Backend API
Crash-proof for Railway/Render. No Selenium. No Chrome.
"""

from flask import Flask, request, jsonify, Response
from flask_cors import CORS
import re, time, json, logging, requests, csv, io, random
from bs4 import BeautifulSoup
from datetime import datetime
from urllib.parse import quote_plus

logging.basicConfig(level=logging.INFO)
log = logging.getLogger(__name__)

app = Flask(__name__)
CORS(app)

# Config
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}

EMAIL_RE = r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}"
PHONE_RE = [
    r"\+?1?[\s-]?\(?[0-9]{3}\)?[\s-]?[0-9]{3}[\s-]?[0-9]{4}",
    r"\+?[0-9]{1,3}[\s-]?[0-9]{3}[\s-]?[0-9]{3}[\s-]?[0-9]{4}",
]

def fetch_html(url, timeout=12):
    try:
        r = requests.get(url, headers=HEADERS, timeout=timeout)
        if r.status_code == 200:
            return r.text
    except Exception as e:
        log.warning("Fetch error: %s", e)
    return ""

def extract_emails(text):
    emails = [e for e in re.findall(EMAIL_RE, text)
              if not e.endswith((".png", ".jpg", ".svg", ".webp"))]
    return list(dict.fromkeys(emails))

def extract_phones(text):
    phones = []
    for pat in PHONE_RE:
        found = re.findall(pat, text)
        for f in found:
            clean = re.sub(r"[^\d+]", "", f)
            if len(clean) >= 10:
                phones.append(f.strip())
    return list(dict.fromkeys(phones))

def extract_socials(text):
    socials = {}
    patterns = {
        "facebook": r"facebook\.com/[A-Za-z0-9_.%-]+",
        "instagram": r"instagram\.com/[A-Za-z0-9_.%-]+",
        "twitter": r"(?:twitter|x)\.com/[A-Za-z0-9_]+",
        "linkedin": r"linkedin\.com/(?:in|company)/[A-Za-z0-9_%-]+",
        "youtube": r"youtube\.com/(?:c/|channel/|@)[A-Za-z0-9_%-]+",
        "tiktok": r"tiktok\.com/@[A-Za-z0-9_.%-]+",
    }
    for platform, pat in patterns.items():
        found = re.findall(pat, text, re.IGNORECASE)
        if found:
            socials[platform] = "https://" + found[0]
    return socials

def scrape_google_maps(query, location, max_results=20):
    results = []
    search_query = quote_plus(f"{query} {location}")
    url = f"https://www.google.com/search?q={search_query}&tbm=lcl"
    html = fetch_html(url, timeout=15)

    if html:
        soup = BeautifulSoup(html, "html.parser")
        cards = soup.find_all("div", class_=re.compile(r"(VkpGBb|g|rlfl__tls)"))
        if not cards:
            cards = soup.find_all("div", attrs={"data-attrid": True})

        for card in cards[:max_results]:
            try:
                name_elem = card.find("div", class_=re.compile(r"(dbg0pd|OSrXXb)")) or card.find("h3")
                name = name_elem.get_text(strip=True) if name_elem else ""
                if not name or len(name) < 2:
                    continue

                addr_elem = card.find("span", class_=re.compile(r"(LrzXr|address)"))
                address = addr_elem.get_text(strip=True) if addr_elem else ""

                phone_elem = card.find("span", class_=re.compile(r"(phone|LrzXr)"))
                phone = phone_elem.get_text(strip=True) if phone_elem else ""

                web_elem = card.find("a", href=True)
                website = ""
                if web_elem:
                    href = web_elem["href"]
                    if href.startswith("http") and "google.com" not in href:
                        website = href

                rating_elem = card.find("span", class_=re.compile(r"rating"))
                rating = rating_elem.get_text(strip=True) if rating_elem else ""

                results.append({
                    "name": name,
                    "address": address,
                    "phone": phone,
                    "website": website,
                    "rating": rating,
                    "source": "Google Maps",
                    "emails": [],
                    "socials": {},
                    "contacts": []
                })
            except Exception:
                continue

    return results[:max_results]

def deep_scrape_website(url):
    if not url or not url.startswith("http"):
        return {"emails": [], "phones": [], "socials": {}, "contacts": [], "addresses": []}

    data = {"emails": [], "phones": [], "socials": {}, "contacts": [], "addresses": []}
    pages = ["", "/contact", "/about", "/team", "/about-us", "/contact-us"]
    combined = ""

    for page in pages:
        try:
            full = url.rstrip("/") + page
            html = fetch_html(full, timeout=8)
            if html:
                combined += html + " "
        except Exception:
            pass

    if not combined:
        return data

    data["emails"] = extract_emails(combined)
    data["phones"] = extract_phones(combined)
    data["socials"] = extract_socials(combined)

    # Extract team members
    team_patterns = [
        r"([A-Z][a-z]+\s[A-Z][a-z]+)\s*[-–—]\s*(CEO|Founder|Owner|President|Director|Manager|Partner)",
        r"(CEO|Founder|Owner|President|Director|Manager|Partner)[\s:]+([A-Z][a-z]+\s[A-Z][a-z]+)",
    ]
    for pat in team_patterns:
        matches = re.findall(pat, combined)
        for match in matches:
            if isinstance(match, tuple):
                if match[0][0].isupper():
                    name, role = match[0], match[1]
                else:
                    name, role = match[1], match[0]
            else:
                name, role = match, "Team Member"

            person_email = ""
            for email in data["emails"]:
                if name.split()[0].lower() in email.lower():
                    person_email = email
                    break

            contact = {
                "name": name.strip(),
                "role": role.strip(),
                "email": person_email,
                "phone": data["phones"][0] if data["phones"] else "",
                "linkedin": ""
            }
            if not any(c["name"] == contact["name"] for c in data["contacts"]):
                data["contacts"].append(contact)

    # Extract addresses
    addr_re = r"\d+\s+[A-Za-z0-9\s,]+(?:Avenue|Lane|Road|Boulevard|Drive|Street|Ave|Ln|Rd|Blvd|Dr|St)\.?\s*[A-Za-z]*,\s*[A-Za-z]+\s*\d{5}"
    found = re.findall(addr_re, combined)
    data["addresses"] = list(dict.fromkeys(found))[:3]

    return data

def aggregate_leads(niche, location, max_results=20):
    all_results = []
    seen = set()

    # Source 1: Google Maps
    maps = scrape_google_maps(niche, location, max_results=max_results)
    for r in maps:
        if r["name"] not in seen:
            seen.add(r["name"])
            all_results.append(r)

    # Deep scrape websites
    for i, biz in enumerate(all_results):
        if biz.get("website"):
            web_data = deep_scrape_website(biz["website"])
            if web_data["emails"]:
                biz["emails"] = web_data["emails"]
            if web_data["phones"]:
                biz["phone"] = biz["phone"] or web_data["phones"][0]
            if web_data["socials"]:
                biz["socials"].update(web_data["socials"])
            if web_data["contacts"]:
                biz["contacts"] = web_data["contacts"][:3]
            if web_data["addresses"] and not biz["address"]:
                biz["address"] = web_data["addresses"][0]
        if i % 3 == 0:
            time.sleep(random.uniform(0.3, 0.8))

    return all_results[:max_results]

@app.route("/health", methods=["GET"])
def health():
    return jsonify({
        "status": "ok",
        "time": datetime.now().isoformat(),
        "version": "2.1-stable"
    })

@app.route("/scrape", methods=["POST"])
def scrape():
    body = request.get_json() or {}
    niche = body.get("niche", "").strip()
    location = body.get("location", "").strip()
    max_results = int(body.get("max_results", 20))

    if not niche or not location:
        return jsonify({"error": "niche and location are required"}), 400

    max_results = min(max(max_results, 1), 100)

    try:
        results = aggregate_leads(niche, location, max_results=max_results)
        return jsonify({
            "query": f"{niche} {location}",
            "count": len(results),
            "results": results,
            "scraped_at": datetime.now().strftime("%d %b %Y, %H:%M")
        })
    except Exception as e:
        log.error("Scrape error: %s", e)
        return jsonify({"error": str(e)}), 500

@app.route("/export-csv", methods=["POST"])
def export_csv():
    body = request.get_json() or {}
    results = body.get("results", [])

    flat = []
    for r in results:
        base = {
            "name": r.get("name", ""),
            "address": r.get("address", ""),
            "phone": r.get("phone", ""),
            "website": r.get("website", ""),
            "email": ", ".join(r.get("emails", [])),
            "facebook": r.get("socials", {}).get("facebook", ""),
            "instagram": r.get("socials", {}).get("instagram", ""),
            "twitter": r.get("socials", {}).get("twitter", ""),
            "linkedin": r.get("socials", {}).get("linkedin", ""),
            "youtube": r.get("socials", {}).get("youtube", ""),
            "tiktok": r.get("socials", {}).get("tiktok", ""),
            "rating": r.get("rating", ""),
            "source": r.get("source", ""),
        }
        contacts = r.get("contacts", [])
        for i in range(3):
            base[f"contact_{i+1}_name"] = contacts[i].get("name", "") if i < len(contacts) else ""
            base[f"contact_{i+1}_role"] = contacts[i].get("role", "") if i < len(contacts) else ""
            base[f"contact_{i+1}_email"] = contacts[i].get("email", "") if i < len(contacts) else ""
        flat.append(base)

    if not flat:
        return jsonify({"error": "No results"}), 400

    fieldnames = list(flat[0].keys())
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=fieldnames, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(flat)

    return Response(
        buf.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=leads.csv"}
    )

if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=5000)
