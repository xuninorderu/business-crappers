"""
LeadForge API v3 — Working Business Scraper
Uses DuckDuckGo + Bing + Yelp + YellowPages APIs via search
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

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Accept-Language": "en-US,en;q=0.9",
}

def fetch_html(url, timeout=12):
    try:
        r = requests.get(url, headers=HEADERS, timeout=timeout)
        if r.status_code == 200:
            return r.text
        log.warning(f"Status {r.status_code} for {url}")
    except Exception as e:
        log.warning(f"Fetch error: {e}")
    return ""

def extract_emails(text):
    pattern = r'[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}'
    emails = [e for e in re.findall(pattern, text)
              if not e.endswith((".png", ".jpg", ".svg", ".webp"))]
    return list(dict.fromkeys(emails))

def extract_phones(text):
    phones = []
    patterns = [
        r'\+?1?[-.\s]?\(?[0-9]{3}\)?[-.\s]?[0-9]{3}[-.\s]?[0-9]{4}',
        r'\(?[0-9]{3}\)?[-.\s]?[0-9]{3}[-.\s]?[0-9]{4}',
    ]
    for pat in patterns:
        for f in re.findall(pat, text):
            clean = re.sub(r"[^\d]", "", f)
            if len(clean) >= 10:
                phones.append(f.strip())
    return list(dict.fromkeys(phones))

def extract_socials(text):
    socials = {}
    patterns = {
        "facebook": r'facebook\.com/[A-Za-z0-9_.%-]+',
        "instagram": r'instagram\.com/[A-Za-z0-9_.%-]+',
        "twitter": r'(?:twitter|x)\.com/[A-Za-z0-9_]+',
        "linkedin": r'linkedin\.com/(?:in|company)/[A-Za-z0-9_%-]+',
        "youtube": r'youtube\.com/(?:c/|channel/|@)[A-Za-z0-9_%-]+',
        "tiktok": r'tiktok\.com/@[A-Za-z0-9_.%-]+',
    }
    for platform, pat in patterns.items():
        found = re.findall(pat, text, re.IGNORECASE)
        if found:
            socials[platform] = "https://" + found[0]
    return socials

def search_duckduckgo(query, max_results=10):
    """Search DuckDuckGo HTML for results."""
    results = []
    url = f"https://html.duckduckgo.com/html/?q={quote_plus(query)}"
    html = fetch_html(url, timeout=15)

    if html:
        soup = BeautifulSoup(html, "html.parser")
        for result in soup.find_all("a", class_="result__a", href=True):
            title = result.get_text(strip=True)
            href = result["href"]
            if title and href and not href.startswith("/"):
                results.append({"title": title, "url": href})
            if len(results) >= max_results:
                break
    return results

def search_bing(query, max_results=10):
    """Search Bing for results."""
    results = []
    url = f"https://www.bing.com/search?q={quote_plus(query)}"
    html = fetch_html(url, timeout=15)

    if html:
        soup = BeautifulSoup(html, "html.parser")
        for li in soup.find_all("li", class_="b_algo"):
            a = li.find("a", href=True)
            if a:
                title = a.get_text(strip=True)
                href = a["href"]
                if title and href.startswith("http"):
                    results.append({"title": title, "url": href})
                if len(results) >= max_results:
                    break
    return results

def scrape_yelp_business(url):
    """Scrape a single Yelp business page."""
    html = fetch_html(url, timeout=10)
    if not html:
        return None

    soup = BeautifulSoup(html, "html.parser")

    # Extract name
    name_elem = soup.find("h1")
    name = name_elem.get_text(strip=True) if name_elem else ""

    # Extract address
    address = ""
    addr_elem = soup.find("address") or soup.find("p", string=re.compile(r"\d+.*"))
    if addr_elem:
        address = addr_elem.get_text(strip=True)

    # Extract phone
    phone = ""
    phone_elem = soup.find("a", href=re.compile(r"tel:"))
    if phone_elem:
        phone = phone_elem.get_text(strip=True)

    # Extract website
    website = ""
    web_elem = soup.find("a", href=re.compile(r"http"), string=re.compile(r"Visit|Website|www"))
    if web_elem:
        website = web_elem["href"]

    if name:
        return {
            "name": name,
            "address": address,
            "phone": phone,
            "website": website,
            "source": "Yelp",
            "emails": [],
            "socials": {},
            "contacts": []
        }
    return None

def search_yelp(query, location, max_results=10):
    """Search Yelp and scrape business listings."""
    results = []
    search_url = f"https://www.yelp.com/search?find_desc={quote_plus(query)}&find_loc={quote_plus(location)}"
    html = fetch_html(search_url, timeout=15)

    if html:
        soup = BeautifulSoup(html, "html.parser")
        for a in soup.find_all("a", href=re.compile(r"/biz/")):
            href = a.get("href", "")
            if href.startswith("/biz/"):
                biz_url = "https://www.yelp.com" + href
                biz = scrape_yelp_business(biz_url)
                if biz:
                    results.append(biz)
                if len(results) >= max_results:
                    break
            time.sleep(random.uniform(0.3, 0.6))
    return results

def search_manta(query, location, max_results=10):
    """Search Manta business directory."""
    results = []
    url = f"https://www.manta.com/search?search={quote_plus(query)}&search_location={quote_plus(location)}"
    html = fetch_html(url, timeout=15)

    if html:
        soup = BeautifulSoup(html, "html.parser")
        for card in soup.find_all("div", class_=re.compile(r"result|listing|business")):
            try:
                name_elem = card.find("h2") or card.find("h3") or card.find("a", class_=re.compile(r"title|name"))
                name = name_elem.get_text(strip=True) if name_elem else ""
                if not name:
                    continue

                link_elem = card.find("a", href=True)
                biz_url = ""
                if link_elem:
                    href = link_elem["href"]
                    biz_url = href if href.startswith("http") else "https://www.manta.com" + href

                phone_elem = card.find(string=re.compile(r"\(?[0-9]{3}\)?[-.\s]?[0-9]{3}[-.\s]?[0-9]{4}"))
                phone = phone_elem.strip() if phone_elem else ""

                results.append({
                    "name": name,
                    "address": "",
                    "phone": phone,
                    "website": biz_url,
                    "source": "Manta",
                    "emails": [],
                    "socials": {},
                    "contacts": []
                })
                if len(results) >= max_results:
                    break
            except:
                continue
    return results

def deep_scrape_website(url):
    """Deep scrape website for contacts and team info."""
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
        except:
            pass

    if not combined:
        return data

    data["emails"] = extract_emails(combined)
    data["phones"] = extract_phones(combined)
    data["socials"] = extract_socials(combined)

    # Extract team/leadership
    patterns = [
        r'([A-Z][a-z]+\s[A-Z][a-z]+)\s*[-–—]\s*(CEO|Founder|Owner|President|Director|Manager|Partner)',
    ]
    for pat in patterns:
        for match in re.findall(pat, combined):
            name, role = match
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

    return data

def aggregate_leads(niche, location, max_results=20):
    """Aggregate leads from multiple sources."""
    all_results = []
    seen = set()

    # Source 1: Yelp
    log.info("Searching Yelp...")
    yelp = search_yelp(niche, location, max_results=max_results)
    for r in yelp:
        if r["name"] not in seen:
            seen.add(r["name"])
            all_results.append(r)

    # Source 2: Manta
    if len(all_results) < max_results:
        log.info("Searching Manta...")
        manta = search_manta(niche, location, max_results=max_results - len(all_results))
        for r in manta:
            if r["name"] not in seen:
                seen.add(r["name"])
                all_results.append(r)

    # Source 3: DuckDuckGo search for business directories
    if len(all_results) < max_results:
        log.info("Searching DuckDuckGo...")
        ddq = search_duckduckgo(f"{niche} {location} business phone email", max_results=10)
        for item in ddq:
            if item["title"] not in seen and len(all_results) < max_results:
                seen.add(item["title"])
                all_results.append({
                    "name": item["title"][:60],
                    "address": "",
                    "phone": "",
                    "website": item["url"],
                    "source": "Web Search",
                    "emails": [],
                    "socials": {},
                    "contacts": []
                })

    # Enrich with website scraping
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
        if i % 2 == 0:
            time.sleep(random.uniform(0.2, 0.5))

    return all_results[:max_results]

@app.route("/health", methods=["GET"])
def health():
    return jsonify({
        "status": "ok",
        "time": datetime.now().isoformat(),
        "version": "3.0-working"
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
        log.error(f"Scrape error: {e}")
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
