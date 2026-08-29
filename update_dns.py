import requests
import os
import ipaddress
from dotenv import load_dotenv
from telegram_notifier import send_telegram_message

# Load .env filea
load_dotenv()

# 🔐 Cloudflare API Token from .env file
API_TOKEN = os.getenv("CLOUDFLARE_API_TOKEN")

# 🛠 Configuration
# A records are auto-discovered per zone by matching this comment/tag instead of
# a hard-coded subdomain list. On Cloudflare, set the record's "Comment" field to
# this value for every A record that should track this machine's public IP.
DDNS_TAG = os.getenv("DDNS_TAG", "ddns-auto")
IP_FILE = 'last_ip.txt'

# Headers for Cloudflare API
HEADERS = {
    'Authorization': f'Bearer {API_TOKEN}',
    'Content-Type': 'application/json',
}

def get_public_ip():
    try:
        response = requests.get("https://api.ipify.org?format=json", timeout=10)
        response.raise_for_status()
        data = response.json()
        ip = data["ip"].strip()

        ipaddress.ip_address(ip)
        return ip

    except Exception as e:
        error_msg = f"❌ Failed to get public IP: {e}"
        print(error_msg)
        # send_telegram_message(error_msg)
        return None

def read_saved_ip():
    if os.path.exists(IP_FILE):
        with open(IP_FILE, 'r') as f:
            return f.read().strip()
    return None

def save_current_ip(ip):
    with open(IP_FILE, 'w') as f:
        f.write(ip)

def get_all_zones():
    zones = []
    page = 1
    per_page = 50

    while True:
        response = requests.get(
            f'https://api.cloudflare.com/client/v4/zones?page={page}&per_page={per_page}',
            headers=HEADERS
        )
        result = response.json()
        if not result['success']:
            raise Exception(f"Failed to fetch zones: {result}")
        zones.extend(result['result'])

        if page * per_page >= result['result_info']['total_count']:
            break
        page += 1

    return zones

def get_tagged_records(zone_id):
    """Return all A records in the zone whose comment matches DDNS_TAG."""
    records = []
    page = 1
    per_page = 100

    while True:
        response = requests.get(
            f'https://api.cloudflare.com/client/v4/zones/{zone_id}/dns_records'
            f'?type=A&comment.exact={DDNS_TAG}&page={page}&per_page={per_page}',
            headers=HEADERS
        )
        result = response.json()
        if not result['success']:
            raise Exception(f"Failed to fetch DNS records: {result}")
        records.extend(result['result'])

        if page * per_page >= result['result_info']['total_count']:
            break
        page += 1

    return records

def update_record(zone_id, record, ip):
    full_record_name = record['name']

    if record['content'] == ip:
        print(f"✔ No update needed for {full_record_name}, IP unchanged.")
        return None

    data = {
        "type": "A",
        "name": full_record_name,
        "content": ip,
        "ttl": record.get('ttl', 1),
        "proxied": record.get('proxied', False),
        "comment": DDNS_TAG,
    }

    url = f"https://api.cloudflare.com/client/v4/zones/{zone_id}/dns_records/{record['id']}"
    response = requests.put(url, headers=HEADERS, json=data)

    if response.ok:
        print(f"🔄 Updated record for {full_record_name} → {ip}")
        return f"🔄 Updated: {full_record_name} → {ip}"
    else:
        print(f"❌ Error updating {full_record_name}: {response.json()}")
        return f"FAILED: {full_record_name} → {ip}\nError: {response.text}"

def main():
    current_ip = get_public_ip()
    if not current_ip:
        return
    
    saved_ip = read_saved_ip()

    if current_ip == saved_ip:
        print(f"✔ IP unchanged ({current_ip}), skipping updates.")
        return

    print(f"🌐 IP changed to {current_ip}, updating Cloudflare records...")

    try:
        zones = get_all_zones()
    except Exception as e:
        error_msg = f"❌ Error fetching zones: {e}"
        print(error_msg)
        send_telegram_message(error_msg)

    changed_records = []

    for zone in zones:
        domain = zone['name']
        zone_id = zone['id']
        try:
            records = get_tagged_records(zone_id)
            for record in records:
                result = update_record(zone_id, record, current_ip)
                if result:
                    changed_records.append(result)
        except Exception as e:
            print(f"❌ Error processing {domain}: {e}")
            changed_records.append(f"FAILED: {domain}\nError: {e}")

    save_current_ip(current_ip)

    if changed_records:
        message = (
            f"🌐 Cloudflare DDNS updated\n"
            f"Old IP: {saved_ip}\n"
            f"New IP: {current_ip}\n\n"
            f"Changed records:\n- " + "\n- ".join(changed_records)
        )
        send_telegram_message(message)
    else:
        print("✔ No DNS records were changed.")

if __name__ == "__main__":
    main()